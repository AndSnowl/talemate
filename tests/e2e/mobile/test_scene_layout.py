"""The story column on a phone: pinned input, one tool row, compact header."""

import re

from playwright.sync_api import expect

from e2e.seed import (
    inject_frontend_message,
    open_scene,
    seed_scene_without_world,
)

TITLE = "e2e-scene-layout"
# the e2e app has no AI client: make the page count as ready so the scene
# menu's toggles are enabled
_READY_JS = """
() => {
    let c = document.querySelector('.scene-message-input-root').__vueParentComponent;
    while (c && !('ready' in (c.data || {}))) c = c.parent;
    c.ctx.configurationRequired = () => false;
    c.proxy.ready = true;
}
"""
TIMEOUT_MS = 30_000
ACTIVE = re.compile(r"v-navigation-drawer--active")
LONG = (
    "The wind carries the smell of rain across the empty marketplace while "
    "the lanterns sway and the last merchants pack their crates for the night. "
) * 2


def _scene(app, page, messages=0):
    open_scene(page, seed_scene_without_world(app.root, project=TITLE))
    clients = page.get_by_test_id("drawer-clients")
    close = clients.get_by_test_id("drawer-close")
    if close.count():
        expect(clients).to_have_class(ACTIVE, timeout=TIMEOUT_MS)
        close.click()
        expect(clients).not_to_have_class(ACTIVE, timeout=10_000)
    for n in range(messages):
        _narrate(page, 9000 + n, f"Message {n}. {LONG}")
    if messages:
        page.get_by_text(f"Message {messages - 1}.").first.wait_for(
            state="visible", timeout=TIMEOUT_MS
        )


def _narrate(page, msg_id, text):
    inject_frontend_message(
        page, {"type": "narrator", "id": msg_id, "message": text}
    )


def _box(locator):
    box = locator.bounding_box()
    assert box is not None
    return box


def test_input_visible_without_scrolling(app, phone_page):
    _scene(app, phone_page, messages=40)
    box = _box(phone_page.locator(".scene-message-input-root"))
    nav = _box(phone_page.get_by_test_id("bottom-nav"))
    assert box["y"] >= 0
    assert box["y"] + box["height"] <= nav["y"] + 1, (box, nav)


def test_message_list_scrolls(app, phone_page):
    _scene(app, phone_page, messages=40)
    scroller = phone_page.locator(".scene-scroller")
    assert scroller.evaluate("e => e.scrollHeight > e.clientHeight")
    scroller.evaluate("e => { e.scrollTop = 0 }")
    first = phone_page.get_by_text("Message 0.").first
    expect(first).to_be_visible()
    box = _box(first)
    assert box["y"] >= _box(scroller)["y"]
    # the input is still in view while the top of the story is shown
    assert _box(phone_page.locator(".scene-message-input-root"))["y"] < 915


def test_new_message_scrolls_to_bottom(app, phone_page):
    _scene(app, phone_page, messages=40)
    # the app scrolls to the input when a character speaks (or the system does)
    inject_frontend_message(
        phone_page,
        {
            "type": "character",
            "id": 9500,
            "name": "Hero",
            "message": "Hero: The newest line arrives. " + LONG,
            "color": "#fff",
        },
    )
    newest = phone_page.get_by_text("The newest line arrives.").first
    expect(newest).to_be_visible(timeout=10_000)
    scroller = phone_page.locator(".scene-scroller")
    phone_page.wait_for_function(
        "() => { const e = document.querySelector('.scene-scroller');"
        " return e.scrollHeight - e.clientHeight - e.scrollTop < 24 }",
        timeout=10_000,
    )
    box = _box(newest)
    controls = _box(phone_page.locator(".scene-controls"))
    assert box["y"] >= _box(scroller)["y"]
    assert box["y"] + box["height"] <= controls["y"] + 1


def test_tools_one_row(app, phone_page):
    _scene(app, phone_page)
    buttons = phone_page.locator(".hotbuttons-section .v-btn.hotkey")
    count = buttons.count()
    assert count >= 8
    tops = {round(_box(buttons.nth(i))["y"]) for i in range(count)}
    assert len(tops) == 1, tops
    for i in range(count):
        assert (buttons.nth(i).get_attribute("aria-label") or "").strip(), i
    controls = _box(phone_page.locator(".hotbuttons-section"))
    assert controls["height"] <= 72, controls


def test_quick_settings_in_one_menu(app, phone_page):
    _scene(app, phone_page)
    chip = phone_page.get_by_test_id("scene-quick-menu")
    expect(chip).to_be_visible()
    assert _box(chip)["height"] >= 40
    # the toggles are not chips of their own on a phone
    expect(phone_page.locator(".scene-quick-settings .v-chip", has_text="Auto Save")).to_have_count(0)
    phone_page.evaluate(_READY_JS)
    chip.click()
    menu = phone_page.get_by_test_id("scene-quick-menu-list")
    expect(menu).to_be_visible()
    progress = menu.get_by_role("menuitemcheckbox", name="Auto Progress")
    expect(progress).to_be_visible()
    expect(progress).to_be_enabled(timeout=TIMEOUT_MS)
    # waits for the menu's opening animation to settle before measuring
    progress.click(trial=True)
    assert _box(progress)["height"] >= 44
    before = progress.get_attribute("aria-checked")
    progress.click()
    # a toggle flips in place and the menu stays open for the next one
    expect(progress).not_to_have_attribute("aria-checked", before)
    expect(menu).to_be_visible()
    expect(menu.get_by_role("menuitemcheckbox", name="Auto Save")).to_be_visible()


def test_quick_settings_one_line(app, phone_page):
    _scene(app, phone_page)
    row = phone_page.locator(".scene-quick-settings")
    expect(phone_page.get_by_test_id("scene-quick-menu")).to_be_visible()
    # one row of 40 px chips however many notices it holds; the rest scroll
    assert _box(row)["height"] <= 56, _box(row)


def test_header_compact(app, phone_page):
    _scene(app, phone_page)
    header = phone_page.locator("section.scene-header")
    expect(header).to_be_visible()
    assert _box(header)["height"] <= 56
    anchor = phone_page.locator(".scene-header-anchor")
    assert _box(anchor)["height"] <= 56
    # the title row opens the rest and closes it again
    phone_page.locator("h1.scene-header__title").click()
    expect(phone_page.locator(".scene-header__actions--slot_a")).to_be_visible()
    phone_page.locator("h1.scene-header__title").click()
    expect(phone_page.locator(".scene-header__actions--slot_a")).to_be_hidden()


def test_text_uses_width(app, phone_page):
    _scene(app, phone_page, messages=1)
    text = phone_page.get_by_text("Message 0.").first
    assert _box(text)["width"] >= 360, _box(text)


def test_playthrough_controls_render(app, phone_page):
    _scene(app, phone_page, messages=6)
    # entering playthrough needs a saved scene on the backend; instead check
    # the rules that carry it: the controls stay sticky at the foot
    phone_page.evaluate(
        "document.querySelector('.scene-controls').closest('.v-col')"
        ".classList.add('playthrough-active')"
    )
    controls = phone_page.locator(".scene-controls")
    assert controls.evaluate("e => getComputedStyle(e).position") == "sticky"
    box = _box(controls)
    nav = _box(phone_page.get_by_test_id("bottom-nav"))
    assert box["y"] + box["height"] <= nav["y"] + 1


def test_message_actions_button_does_not_cover_text(app, phone_page):
    # on touch the delete "x" is replaced by the "⋮" menu button (Task 6)
    _scene(app, phone_page, messages=1)
    close = phone_page.get_by_test_id("message-actions").first
    text = phone_page.get_by_text("Message 0.").first
    expect(close).to_be_visible()
    c, t = _box(close), _box(text)
    separate = (
        c["x"] >= t["x"] + t["width"] - 1
        or c["x"] + c["width"] <= t["x"] + 1
        or c["y"] >= t["y"] + t["height"] - 1
        or c["y"] + c["height"] <= t["y"] + 1
    )
    assert separate, (c, t)


def test_backdrop_column_leaves_room_for_bottom_nav(app, phone_page):
    _scene(app, phone_page)
    phone_page.evaluate(
        "document.querySelector('.scene-column').closest('.v-col')"
        ".classList.add('scene-backdrop-active')"
    )
    column = _box(phone_page.locator(".scene-column"))
    scroller = _box(phone_page.locator(".scene-scroller"))
    assert column["height"] <= scroller["height"] - 16 + 1, (column, scroller)
