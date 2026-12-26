"""The persistent session (docs/superpowers/specs/2026-12-25-persistent-session-design.md).

The backend keeps the loaded scene when a tab's socket drops: a reload
comes back to it, another tab (a second browser context, so its own
client id: "another device") takes it over, a tab waking from sleep
doesn't take it back (and reconnects at once; a silent socket is
replaced), typed text outlives the page, and "Close scene" really ends it.
"""

import re
from contextlib import contextmanager

from playwright.sync_api import expect

from e2e.seed import (
    SOCKET_HOOK_JS,
    close_scene,
    dismiss_onboarding,
    open_scene,
    scene_title,
    send_backend,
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
    return scene_title(page, TITLE)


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
# page count as ready.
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


# Review focus (port to 0.40): what a page shows after a reload, which
# attaches with a resync, against what it showed after the load itself.


def _panels(page):
    """The text of the panels a scene load fills: the scene header, the
    story, and the world state panel in the left drawer."""
    _expect_scene(page)
    # the resync's history and world state arrive after the title
    page.get_by_text("We cross at dawn.").first.wait_for(
        state="visible", timeout=TIMEOUT_MS
    )
    page.wait_for_timeout(1_000)
    return {
        "header": page.locator("section.scene-header").first.inner_text(),
        "story": page.locator(".scene-scroller").first.inner_text(),
        "world": page.locator(
            ".v-navigation-drawer", has_text="WORLD"
        ).first.inner_text(),
    }


def test_reload_shows_the_panels_a_load_shows(app, page):
    open_scene(page, _seed(app))
    loaded = _panels(page)

    page.reload()
    dismiss_onboarding(page)

    assert _panels(page) == loaded


def _seed_long(app):
    # a replay is offered from more than 15 narrator/character messages
    return seed_scene_without_world(
        app.root,
        project=TITLE,
        messages=[{"text": f"Line {n} of the crossing."} for n in range(1, 19)],
    )


def _line(page, n):
    return page.get_by_text(f"Line {n} of the crossing.", exact=True)


def _advance(page):
    return page.get_by_role("button", name="Advance")


# the app's playthrough state (PlaythroughMixin on TalemateApp)
_PLAYTHROUGH_JS = """
() => {
    let c = document.querySelector('.playthrough-tools').__vueParentComponent;
    while (c && !('playthroughRevealCount' in (c.data || {}))) c = c.parent;
    return {
        active: c.proxy.playthroughActive,
        reveal: c.proxy.playthroughRevealCount,
        replaying: c.proxy.playthroughReplaysInFlight > 0,
    };
}
"""


def _wait_for_replay(page):
    """The mode shows at once, but the cursor is placed when the replay of
    the whole history is in: stepping before that is undone by it."""
    _advance(page).wait_for(state="visible", timeout=TIMEOUT_MS)
    page.wait_for_function(
        f"() => {{ const s = ({_PLAYTHROUGH_JS})(); return s.active && !s.replaying; }}",
        timeout=TIMEOUT_MS,
    )


def test_reload_keeps_playthrough(app, page):
    open_scene(page, _seed_long(app))
    _line(page, 18).wait_for(state="visible", timeout=TIMEOUT_MS)

    # the e2e app has no AI client: the chip is disabled until the page
    # counts as ready (a replay itself needs no model)
    _message_box(page)
    page.evaluate(_READY_JS)
    replay = page.locator(".v-chip", has_text="Replay").first
    expect(replay).not_to_have_class(re.compile("v-chip--disabled"), timeout=TIMEOUT_MS)
    replay.click()
    _wait_for_replay(page)
    expect(_line(page, 2)).to_be_hidden(timeout=TIMEOUT_MS)
    _advance(page).click()
    _advance(page).click()
    expect(_line(page, 3)).to_be_visible(timeout=TIMEOUT_MS)
    expect(_line(page, 4)).to_be_hidden()
    # the position is written shortly after the cursor moves
    page.wait_for_timeout(500)

    page.reload()
    dismiss_onboarding(page)

    # back in the playthrough, on the message it was on - not the scene view
    _wait_for_replay(page)
    assert page.evaluate(_PLAYTHROUGH_JS)["reveal"] == 3
    expect(_line(page, 3)).to_be_visible(timeout=TIMEOUT_MS)
    expect(_line(page, 4)).to_be_hidden()
    expect(_line(page, 18)).to_be_hidden()


# The app's watchers run in the real page: a busy agent locks the scene
# input (TalemateApp's `agentStatus` watcher sets `busy`), its going idle
# unlocks it. A second `watch:` key once replaced that whole block.
_AGENT_STATUS_JS = """
(status) => {
    const socket = (window.__e2eSockets || []).filter(
        (s) => s.readyState === WebSocket.OPEN && s.protocol !== "vite-hmr"
    ).pop();
    socket.dispatchEvent(new MessageEvent("message", {data: JSON.stringify({
        type: "agent_status", name: "conversation", status: status,
        client: null, data: {}, meta: {},
    })}));
}
"""


def test_input_locks_while_an_agent_is_busy(app, page):
    open_scene(page, _seed(app))
    box = _message_box(page)
    page.evaluate(_READY_JS)
    expect(box).to_be_enabled(timeout=TIMEOUT_MS)

    page.evaluate(_AGENT_STATUS_JS, "busy")
    expect(box).to_be_disabled(timeout=5_000)

    page.evaluate(_AGENT_STATUS_JS, "idle")
    expect(box).to_be_enabled(timeout=5_000)


# An image the backend saves into the scene (a generation saves through
# asset_attachment_context) reaches the World Editor's asset grid: live while
# the tab is attached, and through the resync for a tab that was away.


def _png_data_url(color):
    import base64
    import io

    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (4, 6), color).save(buffer, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()


def _add_scene_card(page, name, color):
    # assets are keyed by their bytes: a different colour, a different asset
    send_backend(
        page,
        {
            "type": "scene_assets",
            "action": "add",
            "content": _png_data_url(color),
            "vis_type": "SCENE_CARD",
            "name": name,
        },
    )


def _open_scene_cards(page):
    page.get_by_role("tab", name="World Editor").click()
    page.get_by_role("tab", name="Visuals").click()
    page.get_by_role("tab", name="Scene Card").click()
    page.get_by_text("Manage scene cards").wait_for(state="visible", timeout=TIMEOUT_MS)


def _card(page, name):
    """The grid's card for asset `name`, once its image is loaded."""
    card = page.locator(".asset-card", has_text=name)
    expect(card).to_be_visible(timeout=TIMEOUT_MS)
    expect(card.locator("img")).to_have_attribute(
        "src", re.compile("^data:image/"), timeout=TIMEOUT_MS
    )
    return card


def test_a_saved_image_reaches_the_world_editor_live_and_after_being_away(
    app, page, browser
):
    open_scene(page, _seed(app))
    _open_scene_cards(page)

    _add_scene_card(page, "live-card", (200, 40, 40))
    _card(page, "live-card")

    with _second_device(browser, app) as p2:
        _expect_scene(p2)
        _notice(page).wait_for(state="visible", timeout=TIMEOUT_MS)
        # saved while this tab is not attached
        _add_scene_card(p2, "away-card", (40, 40, 200))
        # (its library is saved before the next status goes out)
        p2.wait_for_timeout(2_000)

    page.get_by_role("button", name="Use here").click()
    _notice(page).wait_for(state="hidden", timeout=TIMEOUT_MS)
    # taking the scene back shows it (the story view), and the e2e app with
    # no AI client opens its onboarding again
    _expect_scene(page)
    dismiss_onboarding(page)
    _open_scene_cards(page)

    _card(page, "live-card")
    _card(page, "away-card")


# A reconnect (the socket dropped, the page stayed) with no director chat
# open still refetches the director's chat list, so it is current.
_RECORD_SENDS_JS = """
() => {
    const send = WebSocket.prototype.send;
    window.__e2eSent = [];
    WebSocket.prototype.send = function (data) {
        window.__e2eSent.push({socket: window.__e2eSockets.indexOf(this), data});
        return send.call(this, data);
    };
}
"""

# the director console's chat component(s), from the app's vnode tree
_FIND_CHATS = """
(() => {
    const found = [];
    const walk = (vnode) => {
        if (!vnode) return;
        const c = vnode.component;
        if (c) {
            if (c.type?.name === 'DirectorConsoleChats') found.push(c.proxy);
            walk(c.subTree);
        }
        if (vnode.suspense) walk(vnode.suspense.activeBranch);
        if (Array.isArray(vnode.children)) vnode.children.forEach(walk);
    };
    walk(document.querySelector('#app').__vue_app__._instance.subTree);
    return found;
})()
"""

_CHATS_JS = f"""
() => {_FIND_CHATS}.map((p) => ({{active: p.activeChatId, chats: p.chats.map((x) => x.id)}}))
"""


def _chats(page):
    (chats,) = page.evaluate(_CHATS_JS)
    return chats


def test_reconnect_without_an_open_chat_refetches_the_chat_list(app, page):
    open_scene(page, _seed(app))
    # the load makes the scene's first director chat and opens it
    page.wait_for_function(f"() => ({_CHATS_JS})()[0]?.active", timeout=TIMEOUT_MS)
    chat_id = _chats(page)["active"]
    # no chat open, and a list that is out of date
    page.evaluate(
        f"() => {{ const [p] = {_FIND_CHATS}; p.activeChatId = null; p.chats = []; }}"
    )
    page.evaluate(_RECORD_SENDS_JS)
    sockets_before = page.evaluate("() => window.__e2eSockets.length")
    before = _socket_count(page)

    page.evaluate(f"() => {_SOCKETS}.forEach((s) => s.close())")
    page.wait_for_function(
        f"() => {_SOCKETS}.every((s) => s.readyState === WebSocket.CLOSED)"
    )
    page.evaluate("() => document.dispatchEvent(new Event('visibilitychange'))")
    _wait_for_new_open_socket(page, before, timeout=TIMEOUT_MS)
    _expect_scene(page)

    # the list is asked for on the new socket ...
    page.wait_for_function(
        f"""() => window.__e2eSent.some((m) => m.socket >= {sockets_before}
            && JSON.parse(m.data).type === 'director'
            && JSON.parse(m.data).action === 'chat_list')""",
        timeout=TIMEOUT_MS,
    )
    # ... and its answer is shown: the chat is listed and open again
    page.wait_for_function(
        f"() => ({_CHATS_JS})()[0]?.active === {chat_id!r}", timeout=TIMEOUT_MS
    )
    assert chat_id in _chats(page)["chats"]
