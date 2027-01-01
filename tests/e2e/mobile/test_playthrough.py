"""The playthrough toolbar fits a phone: scrubber on its own row, Exit in reach."""

import re

from playwright.sync_api import expect

from e2e.seed import open_scene, seed_scene_without_world

TITLE = "e2e-mobile-playthrough"
TIMEOUT_MS = 30_000
ACTIVE = re.compile(r"v-navigation-drawer--active")

# the e2e app has no AI client: make the page count as ready so the Replay
# chip is enabled (a replay itself needs no model)
_READY_JS = """
() => {
    let c = document.querySelector('.scene-message-input-root').__vueParentComponent;
    while (c && !('ready' in (c.data || {}))) c = c.parent;
    c.ctx.configurationRequired = () => false;
    c.proxy.ready = true;
}
"""


def _playthrough(app, page):
    # a replay is offered from more than 15 narrator/character messages
    open_scene(
        page,
        seed_scene_without_world(
            app.root,
            project=TITLE,
            messages=[{"text": f"Line {n} of the crossing."} for n in range(1, 19)],
        ),
    )
    clients = page.get_by_test_id("drawer-clients")
    close = clients.get_by_test_id("drawer-close")
    if close.count():
        expect(clients).to_have_class(ACTIVE, timeout=TIMEOUT_MS)
        close.click()
        expect(clients).not_to_have_class(ACTIVE, timeout=10_000)
    page.locator(".scene-message-input-root textarea").first.wait_for(
        state="visible", timeout=TIMEOUT_MS
    )
    page.evaluate(_READY_JS)
    # on a phone Replay is in the scene menu
    page.get_by_test_id("scene-quick-menu").click()
    replay = page.get_by_test_id("scene-quick-menu-list").get_by_role("menuitem", name="Replay")
    expect(replay).not_to_have_class(re.compile("v-list-item--disabled"), timeout=TIMEOUT_MS)
    replay.click()
    tools = page.locator(".playthrough-tools")
    tools.wait_for(state="visible", timeout=TIMEOUT_MS)
    return tools


def _box(locator):
    box = locator.bounding_box()
    assert box is not None
    return box


def test_scrubber_has_width(app, phone_page):
    tools = _playthrough(app, phone_page)
    assert _box(tools.locator(".scrubber"))["width"] >= 300


def test_exit_visible(app, phone_page):
    tools = _playthrough(app, phone_page)
    exit_btn = tools.get_by_role("button", name="Exit")
    expect(exit_btn).to_be_visible()
    box = _box(exit_btn)
    vp = phone_page.viewport_size
    assert box["x"] >= 0 and box["x"] + box["width"] <= vp["width"], box
    assert box["y"] >= 0 and box["y"] + box["height"] <= vp["height"], box
    assert box["height"] >= 40 and box["width"] >= 40, box


def test_fork_restart_in_menu(app, phone_page):
    tools = _playthrough(app, phone_page)
    # not on the toolbar itself
    expect(tools.get_by_role("button", name="Restart")).to_have_count(0)
    tools.get_by_test_id("playthrough-overflow").click()
    menu = phone_page.locator(".v-overlay--active .v-list")
    expect(menu.get_by_text("Fork from here")).to_be_visible()
    expect(menu.get_by_text("Restart")).to_be_visible()


def test_buttons_touch_sized(app, phone_page):
    tools = _playthrough(app, phone_page)
    for btn in tools.locator(".v-btn").all():
        if btn.is_visible():
            box = _box(btn)
            assert box["height"] >= 40 and box["width"] >= 40, box


def test_toolbar_no_overflow(app, phone_page):
    tools = _playthrough(app, phone_page)
    assert tools.evaluate("e => e.scrollWidth <= e.clientWidth")
    assert phone_page.evaluate(
        "document.documentElement.scrollWidth <= document.documentElement.clientWidth"
    )


def test_bottom_nav_director_disabled_during_playthrough(app, phone_page):
    _playthrough(app, phone_page)
    director = phone_page.get_by_test_id("bottom-nav-director")
    expect(director).to_be_disabled()
    # the rest of the bar still works
    expect(phone_page.get_by_test_id("bottom-nav-settings")).to_be_enabled()
