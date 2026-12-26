"""The persistent session (docs/superpowers/specs/2026-12-25-persistent-session-design.md).

The backend keeps the loaded scene when a tab's socket drops: a reload
comes back to it, another tab (a second browser context, so its own
sessionStorage: "another device") takes it over, a tab waking from sleep
doesn't take it back, and "Close scene" really ends it.
"""

from contextlib import contextmanager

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
    """A page in its own browser context (its own sessionStorage) on the app."""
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
