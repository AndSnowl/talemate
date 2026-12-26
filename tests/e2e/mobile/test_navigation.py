"""Phone navigation: bottom bar, More sheet, trimmed app bar and system bar."""

import re

import pytest
from playwright.sync_api import expect

from e2e.seed import (
    SOCKET_HOOK_JS,
    dismiss_onboarding,
    open_scene,
    seed_scene_without_world,
)

TITLE = "e2e-nav"
TIMEOUT_MS = 30_000
ACTIVE = re.compile(r"v-navigation-drawer--active")
ORDER = ["story", "world-editor", "director", "settings", "more"]


def _scene(app, page):
    open_scene(page, seed_scene_without_world(app.root, project=TITLE))


def _tab(page):
    """The app's current tab value (data-tab on the main area)."""
    return page.locator("main.v-main").get_attribute("data-tab")


def _expect_tab(page, value):
    expect(page.locator("main.v-main")).to_have_attribute(
        "data-tab", value, timeout=TIMEOUT_MS
    )


def _drawer_open(page, testid):
    """A temporary drawer stays in the DOM, off screen, while closed."""
    return expect(page.get_by_test_id(testid))


def _open_more(page):
    page.get_by_test_id("bottom-nav-more").click()
    page.get_by_test_id("more-sheet").wait_for(state="visible", timeout=10_000)


def test_bottom_nav_items_in_order(phone_page):
    page = phone_page
    nav = page.get_by_test_id("bottom-nav")
    nav.wait_for(state="visible", timeout=TIMEOUT_MS)
    xs = []
    for key in ORDER:
        box = page.get_by_test_id(f"bottom-nav-{key}").bounding_box()
        assert box is not None, key
        xs.append(box["x"])
    assert xs == sorted(xs)
    assert len(set(xs)) == 5
    nav_box = nav.bounding_box()
    assert nav_box["y"] + nav_box["height"] == pytest.approx(915, abs=1)


def test_bottom_nav_without_scene(phone_page):
    page = phone_page
    page.get_by_test_id("bottom-nav").wait_for(state="visible", timeout=TIMEOUT_MS)
    for key in ("story", "world-editor", "director"):
        expect(page.get_by_test_id(f"bottom-nav-{key}")).to_be_disabled()
    page.get_by_test_id("bottom-nav-settings").click()
    _expect_tab(page, "settings")
    page.get_by_test_id("bottom-nav-more").click()
    expect(page.get_by_test_id("more-sheet")).to_be_visible()


def test_switch_screens_with_a_scene(app, phone_page):
    page = phone_page
    _scene(app, page)
    page.get_by_test_id("bottom-nav-world-editor").click()
    _expect_tab(page, "world")
    page.get_by_test_id("bottom-nav-story").click()
    _expect_tab(page, "main")
    page.locator("h1.scene-header__title", has_text=TITLE).wait_for(
        state="visible", timeout=TIMEOUT_MS
    )
    page.get_by_test_id("bottom-nav-director").click()
    _drawer_open(page, "drawer-director").to_have_class(ACTIVE, timeout=10_000)


def test_more_reaches_every_tool(app, phone_page):
    page = phone_page
    _scene(app, page)

    for value in ("package_manager", "templates", "prompts", "home"):
        _open_more(page)
        page.get_by_test_id(f"more-tab-{value}").click()
        _expect_tab(page, value)
        expect(page.get_by_test_id("more-sheet")).to_be_hidden()

    # each tool toggles its drawer, as its app-bar control does (the clients
    # drawer may start open; Task 3 owns the drawers' default)
    for key, target in (
        ("clients", "drawer-clients"),
        ("help", "drawer-help"),
        ("debug", "drawer-debug"),
    ):
        drawer = page.get_by_test_id(target)
        was_open = bool(ACTIVE.search(drawer.get_attribute("class")))
        for expected in (not was_open, was_open):
            _open_more(page)
            page.get_by_test_id(f"more-tool-{key}").click()
            expect(page.get_by_test_id("more-sheet")).to_be_hidden()
            if expected:
                expect(drawer).to_have_class(ACTIVE, timeout=10_000)
            else:
                expect(drawer).not_to_have_class(ACTIVE, timeout=10_000)

    _open_more(page)
    page.get_by_test_id("more-tool-visual-library").click()
    # (the dialog's own phone layout is a later task: its title may be squeezed to 0 px)
    dialog = page.locator(".v-dialog.v-overlay--active")
    expect(dialog).to_be_visible(timeout=10_000)
    expect(dialog).to_contain_text("Visual Library")
    page.keyboard.press("Escape")

    _open_more(page)
    theme = page.get_by_test_id("more-tool-theme")
    if theme.count():
        theme.click()
        page.get_by_text("Theme settings").wait_for(state="visible", timeout=10_000)


def test_app_bar_fits(app, phone_page):
    page = phone_page
    _scene(app, page)
    over = page.evaluate(
        """() => [...document.querySelectorAll('header.v-app-bar *')]
            .filter(e => { const r = e.getBoundingClientRect();
                return r.width > 0 && r.right > innerWidth + 0.5; })
            .map(e => e.className)"""
    )
    assert over == []
    # tabs and right-hand icons live in the bottom bar and the sheet
    assert page.locator("header.v-app-bar .v-tab").count() == 0
    expect(page.locator("header.v-app-bar .v-app-bar-nav-icon").first).to_be_visible()


def test_system_bar_fits(app, phone_page):
    page = phone_page
    _scene(app, page)
    result = page.evaluate(
        """() => {
            const bar = document.querySelector('.v-system-bar');
            const box = bar.getBoundingClientRect();
            const out = [...bar.querySelectorAll('*')].filter(e => {
                const r = e.getBoundingClientRect();
                return r.width > 0 && (r.right > innerWidth + 0.5 || r.bottom > box.bottom + 0.5 || r.top < box.top - 0.5);
            }).map(e => e.className);
            return {height: box.height, out};
        }"""
    )
    assert result["height"] <= 24.5
    assert result["out"] == []


def test_system_bar_hidden_in_landscape(phone_page):
    page = phone_page
    page.get_by_test_id("bottom-nav").wait_for(state="visible", timeout=TIMEOUT_MS)
    page.set_viewport_size({"width": 844, "height": 390})
    expect(page.locator(".v-system-bar")).to_have_count(0)
    page.get_by_test_id("bottom-nav-settings").wait_for(state="visible")


def test_desktop_has_no_bottom_nav(app, browser):
    context = browser.new_context(viewport={"width": 1024, "height": 768})
    context.add_init_script(SOCKET_HOOK_JS)
    try:
        page = context.new_page()
        page.goto(app.frontend_url)
        dismiss_onboarding(page)
        expect(page.locator("header.v-app-bar .v-tab").first).to_be_visible()
        expect(page.get_by_test_id("bottom-nav")).to_have_count(0)
    finally:
        context.close()


def test_main_area_leaves_room_for_bottom_nav(phone_page):
    """Vuetify's layout offsets v-main by the bar: --v-layout-bottom and padding."""
    page = phone_page
    nav = page.get_by_test_id("bottom-nav")
    nav.wait_for(state="visible", timeout=TIMEOUT_MS)
    height = nav.bounding_box()["height"]
    padding = page.evaluate(
        "parseFloat(getComputedStyle(document.querySelector('main.v-main')).paddingBottom)"
    )
    var = page.evaluate(
        "getComputedStyle(document.querySelector('main.v-main')).getPropertyValue('--v-layout-bottom')"
    )
    assert padding == pytest.approx(height, abs=1)
    assert var.strip() == f"{height:g}px"


def test_audio_queue_reachable_in_landscape(phone_page):
    """The system bar is hidden under 500 px of height; the queue controls stay."""
    page = phone_page
    page.get_by_test_id("bottom-nav").wait_for(state="visible", timeout=TIMEOUT_MS)
    page.set_viewport_size({"width": 844, "height": 390})
    expect(page.locator(".v-system-bar")).to_have_count(0)
    mute = page.locator(".audio-queue button").first
    expect(mute).to_be_visible()
    box = mute.bounding_box()
    assert 0 <= box["x"] and box["x"] + box["width"] <= 844
    assert 0 <= box["y"] and box["y"] + box["height"] <= 390
    # back in portrait the queue returns to the system bar
    page.set_viewport_size({"width": 412, "height": 915})
    expect(page.locator(".v-system-bar .audio-queue")).to_have_count(1)
