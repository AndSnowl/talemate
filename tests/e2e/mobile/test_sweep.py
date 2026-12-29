"""Whole-app sweep: every screen at phone sizes and desktop has no sideways
overflow; a landscape phone can still reach the story; desktop is unchanged.

Screenshots go to ``.test-artifacts/mobile-sweep/`` for a human look.
"""

import re
from contextlib import contextmanager
from pathlib import Path

import pytest
from playwright.sync_api import expect

from e2e.mobile.squeeze import squeezed
from e2e.mobile.test_playthrough import _playthrough
from e2e.seed import (
    SOCKET_HOOK_JS,
    close_scene,
    dismiss_onboarding,
    open_scene,
    seed_scene_without_world,
)

TITLE = "e2e-sweep"
TIMEOUT_MS = 30_000
ACTIVE = re.compile(r"v-navigation-drawer--active")
SHOTS = Path(__file__).resolve().parents[3] / ".test-artifacts" / "mobile-sweep"

PHONES = {
    "390x844": (390, 844),
    "412x915": (412, 915),
    "844x390": (844, 390),
}
SCREENS = [
    "story",
    "world-editor",
    "director",
    "settings",
    "more-sheet",
    "tab-package_manager",
    "tab-templates",
    "tab-prompts",
    "tab-home",
    "tool-clients",
    "tool-help",
    "tool-debug",
    "tool-visual-library",
]


@contextmanager
def _context(browser, app, width, height, phone):
    options = {"viewport": {"width": width, "height": height}}
    if phone:
        options.update(is_mobile=True, has_touch=True, device_scale_factor=2)
    context = browser.new_context(**options)
    context.add_init_script(SOCKET_HOOK_JS)
    page = context.new_page()
    try:
        page.goto(app.frontend_url)
        dismiss_onboarding(page)
        yield page
        try:
            close_scene(page, timeout_ms=5_000)
        except Exception:
            pass
    finally:
        context.close()


def _scene(app, page, **kwargs):
    open_scene(page, seed_scene_without_world(app.root, project=TITLE, **kwargs))
    _close_clients(page)


def _close_clients(page):
    """An unconfigured app opens the Clients drawer once; close it."""
    clients = page.get_by_test_id("drawer-clients")
    close = clients.get_by_test_id("drawer-close")
    if close.count():
        expect(clients).to_have_class(ACTIVE, timeout=TIMEOUT_MS)
        close.click()
        expect(clients).not_to_have_class(ACTIVE, timeout=10_000)


def _close_overlays(page):
    """Back to a plain screen: close the sheet and the drawers."""
    dialog = page.locator(".v-dialog.v-overlay--active")
    if dialog.count():
        page.keyboard.press("Escape")
        expect(dialog).to_have_count(0)
    for _ in range(3):
        sheet = page.get_by_test_id("more-sheet")
        if sheet.is_visible():
            page.keyboard.press("Escape")
            expect(sheet).to_be_hidden()
    for testid in ("drawer-director", "drawer-help", "drawer-debug", "drawer-clients"):
        drawer = page.get_by_test_id(testid)
        if ACTIVE.search(drawer.get_attribute("class") or ""):
            drawer.get_by_test_id("drawer-close").click()
            expect(drawer).not_to_have_class(ACTIVE, timeout=10_000)


def _open_phone_screen(page, screen):
    _close_overlays(page)
    nav = page.get_by_test_id
    if screen in ("story", "world-editor", "settings"):
        nav(f"bottom-nav-{screen}").click()
        tab = {"story": "main", "world-editor": "world", "settings": "settings"}[screen]
        expect(page.locator("main.v-main")).to_have_attribute(
            "data-tab", tab, timeout=TIMEOUT_MS
        )
    elif screen == "director":
        nav("bottom-nav-director").click()
        expect(nav("drawer-director")).to_have_class(ACTIVE, timeout=10_000)
    else:
        nav("bottom-nav-more").click()
        expect(nav("more-sheet")).to_be_visible(timeout=10_000)
        if screen == "more-sheet":
            return
        kind, _, value = screen.partition("-")
        nav(f"more-{kind}-{value}").click()
        expect(nav("more-sheet")).to_be_hidden()
        if kind == "tab":
            expect(page.locator("main.v-main")).to_have_attribute(
                "data-tab", value, timeout=TIMEOUT_MS
            )
        elif value == "visual-library":
            expect(page.locator(".v-dialog.v-overlay--active")).to_be_visible(
                timeout=10_000
            )
        else:
            expect(nav(f"drawer-{value}")).to_have_class(ACTIVE, timeout=10_000)
    # the tab window and drawers finish sliding
    page.evaluate(
        "() => new Promise((r) => setTimeout(r, 600))"
    )


def _screenshot(page, name):
    SHOTS.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(SHOTS / f"{name}.png"))


def _overflow(page):
    return page.evaluate(
        "() => ({scroll: document.scrollingElement.scrollWidth, w: innerWidth})"
    )


@pytest.mark.parametrize("screen", SCREENS)
@pytest.mark.parametrize("viewport", list(PHONES))
def test_no_horizontal_overflow(app, browser, viewport, screen):
    width, height = PHONES[viewport]
    with _context(browser, app, width, height, phone=True) as page:
        _scene(app, page)
        _open_phone_screen(page, screen)
        _screenshot(page, f"{viewport}-{screen}")
        res = _overflow(page)
        assert res["scroll"] <= res["w"], res


PORTRAIT = [name for name, (w, h) in PHONES.items() if w < h]


@pytest.mark.parametrize("screen", SCREENS)
@pytest.mark.parametrize("viewport", PORTRAIT)
def test_no_squeezed_text(app, browser, viewport, screen):
    """No label is squeezed into a column a few pixels wide (fixed grid
    columns that never stack, say), which overflow alone doesn't catch."""
    width, height = PHONES[viewport]
    with _context(browser, app, width, height, phone=True) as page:
        _scene(app, page)
        _open_phone_screen(page, screen)
        assert squeezed(page) == []


def test_no_horizontal_overflow_desktop(app, browser):
    with _context(browser, app, 1400, 1000, phone=False) as page:
        _scene(app, page)
        tabs = page.locator("header.v-app-bar .v-tab")
        count = tabs.count()
        assert count >= 4, count
        for index in range(count):
            tab = tabs.nth(index)
            label = (tab.inner_text() or f"tab{index}").strip().lower()
            tab.click()
            page.wait_for_timeout(600)
            _screenshot(page, f"1400x1000-{index}-{re.sub(r'[^a-z0-9]+', '-', label)}")
            res = _overflow(page)
            assert res["scroll"] <= res["w"], (label, res)


def test_landscape_scene_reachable(app, browser):
    with _context(browser, app, 844, 390, phone=True) as page:
        _scene(app, page, messages=[{"text": f"Line {n} of the crossing."} for n in range(1, 19)])
        nav = page.get_by_test_id("bottom-nav")
        expect(nav).to_be_visible()
        nav_box = nav.bounding_box()
        assert nav_box["y"] + nav_box["height"] <= 390 + 1, nav_box
        box = page.locator(".scene-message-input-root")
        expect(box).to_be_visible()
        input_box = box.bounding_box()
        assert 0 <= input_box["y"] and input_box["y"] + input_box["height"] <= nav_box["y"] + 1
        scroller = page.locator(".scene-scroller").bounding_box()
        assert scroller["height"] >= 100, scroller
        _screenshot(page, "844x390-story")


def test_landscape_playthrough_reachable(app, browser):
    with _context(browser, app, 412, 915, phone=True) as page:
        tools = _playthrough(app, page)
        page.set_viewport_size({"width": 844, "height": 390})
        expect(tools).to_be_visible()
        tools_box = tools.bounding_box()
        assert tools_box["y"] >= 0 and tools_box["y"] + tools_box["height"] <= 390, tools_box
        nav_box = page.get_by_test_id("bottom-nav").bounding_box()
        scroller = page.locator(".scene-scroller").bounding_box()
        assert scroller["height"] >= 100, scroller
        # the toolbar is pinned above the bottom bar; the story is above it
        assert tools_box["y"] + tools_box["height"] <= nav_box["y"] + 1, (tools_box, nav_box)
        visible = tools_box["y"] - max(scroller["y"], 0)
        assert visible >= 100, (visible, tools_box, scroller, nav_box)
        _screenshot(page, "844x390-playthrough")


def test_desktop_layout_unchanged(app, browser):
    with _context(browser, app, 1400, 1000, phone=False) as page:
        _scene(app, page)
        expect(page.get_by_test_id("bottom-nav")).to_have_count(0)
        expect(page.locator("header.v-app-bar .v-tab").first).to_be_visible()
        # the left drawer is a permanent 300 px column beside the story
        left = page.get_by_test_id("drawer-scene")
        expect(left).to_have_class(ACTIVE)
        box = left.bounding_box()
        assert round(box["x"]) == 0 and round(box["width"]) == 300, box
        # no drawer close button, no system bar changes: the bar is shown
        expect(left.get_by_test_id("drawer-close")).to_have_count(0)
        expect(page.locator(".v-system-bar")).to_have_count(1)
        _screenshot(page, "1400x1000-story")
