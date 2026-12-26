"""The persistent session (docs/superpowers/specs/2026-12-25-persistent-session-design.md).

The backend keeps the loaded scene when a tab's socket drops: a reload
comes back to it, another tab (a second browser context, so its own
client id: "another device") takes it over, a tab waking from sleep
doesn't take it back (and reconnects at once; a silent socket is
replaced), typed text outlives the page, and "Close scene" really ends it.
"""

from contextlib import contextmanager

from playwright.sync_api import expect

from e2e.seed import (
    SOCKET_HOOK_JS,
    close_scene,
    dismiss_onboarding,
    open_scene,
    seed_scene_without_world,
)

TIMEOUT_MS = 30_000
TITLE = "e2e-session"
NARRATION = "The lantern flickers."


def _seed(app):
    return seed_scene_without_world(
        app.root,
        project=TITLE,
        messages=[
            {"text": NARRATION},
            {"character": "Ilsa", "text": "We cross at dawn."},
        ],
    )


def _scene_tab(page):
    return page.locator("header.v-app-bar .v-tab", has_text=TITLE)


def _expect_scene(page):
    _scene_tab(page).wait_for(state="visible", timeout=TIMEOUT_MS)
    page.get_by_text(NARRATION).first.wait_for(state="visible", timeout=TIMEOUT_MS)


def _notice(page):
    return page.get_by_text("Open on another device")


@contextmanager
def _second_device(browser, app):
    """A page in its own browser context (another device) on the app."""
    context = browser.new_context()
    context.add_init_script(SOCKET_HOOK_JS)
    try:
        p2 = context.new_page()
        p2.goto(app.frontend_url)
        dismiss_onboarding(p2)
        yield p2
    finally:
        context.close()


def test_reloaded_page_returns_to_the_scene(app, page):
    open_scene(page, _seed(app))

    page.reload()
    dismiss_onboarding(page)

    _expect_scene(page)


def test_another_tab_takes_over_and_use_here_takes_back(app, page, browser):
    open_scene(page, _seed(app))

    with _second_device(browser, app) as p2:
        _expect_scene(p2)
        _notice(page).wait_for(state="visible", timeout=TIMEOUT_MS)

        page.get_by_role("button", name="Use here").click()

        _expect_scene(page)
        _notice(page).wait_for(state="hidden", timeout=TIMEOUT_MS)
        _notice(p2).wait_for(state="visible", timeout=TIMEOUT_MS)


def test_waking_tab_does_not_steal(app, page, browser):
    open_scene(page, _seed(app))

    # Put the tab to sleep: no network, and its socket gone (it keeps retrying).
    page.context.set_offline(True)
    page.evaluate(
        "() => window.__e2eSockets.filter((s) => s.protocol !== 'vite-hmr')"
        ".forEach((s) => s.close())"
    )

    with _second_device(browser, app) as p2:
        try:
            _expect_scene(p2)

            page.context.set_offline(False)

            # its `resume` is refused: the scene stays with p2
            _notice(page).wait_for(state="visible", timeout=10_000)
            _expect_scene(p2)
            assert not _notice(p2).is_visible()
        finally:
            # p2 owns the scene; the page fixture's teardown can't close it
            close_scene(p2)


# the app's sockets (not vite's HMR socket), as a JS expression
_SOCKETS = "(window.__e2eSockets || []).filter((s) => s.protocol !== 'vite-hmr')"


def _socket_count(page):
    return page.evaluate(f"() => {_SOCKETS}.length")


def _wait_for_new_open_socket(page, before, timeout):
    page.wait_for_function(
        f"() => {_SOCKETS}.length > {before}"
        f" && {_SOCKETS}.some((s) => s.readyState === WebSocket.OPEN)",
        timeout=timeout,
    )


def test_waking_page_reconnects_at_once(app, page):
    open_scene(page, _seed(app))
    before = _socket_count(page)

    # the phone slept: its socket is gone, and the retry is 3 s away
    page.evaluate(f"() => {_SOCKETS}.forEach((s) => s.close())")
    page.wait_for_function(
        f"() => {_SOCKETS}.every((s) => s.readyState === WebSocket.CLOSED)"
    )
    page.evaluate("() => document.dispatchEvent(new Event('visibilitychange'))")

    # a new socket opens well before the retry would have
    _wait_for_new_open_socket(page, before, timeout=1_500)
    _expect_scene(page)
    assert not _notice(page).is_visible()


def test_silent_socket_is_replaced(app, page):
    open_scene(page, _seed(app))
    before = _socket_count(page)

    # a socket that still says OPEN but hears nothing (half-open after a
    # sleep): its messages never reach the app
    page.evaluate(f"() => {_SOCKETS}.forEach((s) => {{ s.onmessage = null; }})")

    # the watchdog gives up on it (20 s of silence: it allows for a large
    # frame on a slow link) and connects again
    _wait_for_new_open_socket(page, before, timeout=35_000)
    open_sockets = page.evaluate(
        f"() => {_SOCKETS}.filter((s) => s.readyState === WebSocket.OPEN).length"
    )
    assert open_sockets == 1
    _expect_scene(page)
    assert not _notice(page).is_visible()


# The e2e app has no AI client, so the message box stays disabled; make the
# page count as ready (as tests/e2e/worlds/test_scene_languages.py does).
_READY_JS = """
() => {
    let c = document.querySelector('.scene-message-input-root').__vueParentComponent;
    while (c && !('ready' in (c.data || {}))) c = c.parent;
    c.ctx.configurationRequired = () => false;
    c.proxy.ready = true;
}
"""


def _message_box(page):
    box = page.locator(".scene-message-input-root textarea").first
    box.wait_for(state="visible", timeout=TIMEOUT_MS)
    return box


def test_typed_text_survives_the_page_being_killed(app, page):
    open_scene(page, _seed(app))
    box = _message_box(page)
    page.evaluate(_READY_JS)
    expect(box).to_be_enabled(timeout=TIMEOUT_MS)

    draft = "Ilsa looks at the river and"
    box.fill(draft)
    # the draft is saved shortly after typing stops
    page.wait_for_timeout(1_000)

    page.reload()
    dismiss_onboarding(page)
    _expect_scene(page)

    expect(_message_box(page)).to_have_value(draft, timeout=TIMEOUT_MS)


def test_close_scene_returns_to_start(app, page):
    open_scene(page, _seed(app))

    page.locator("button:has(i.mdi-content-save)").first.click()
    close = page.locator(".v-menu .v-list-item", has_text="Close scene")
    close.wait_for(state="visible", timeout=TIMEOUT_MS)
    # it asks first only when there are unsaved changes
    unsaved = page.get_by_text("Unsaved changes").is_visible()
    close.click()
    if unsaved:
        page.get_by_role("button", name="Yes").click()

    _scene_tab(page).wait_for(state="hidden", timeout=TIMEOUT_MS)

    page.reload()
    dismiss_onboarding(page)

    # the page is back up (its socket attached) and still has no scene
    page.wait_for_function(
        "() => (window.__e2eSockets || []).some("
        "(s) => s.readyState === WebSocket.OPEN && s.protocol !== 'vite-hmr')",
        timeout=TIMEOUT_MS,
    )
    page.wait_for_timeout(2_000)
    assert not _scene_tab(page).is_visible()
