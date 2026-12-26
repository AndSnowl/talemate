"""Phone drawers: closed by default, one at a time, closable, close on a pick."""

import re

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import expect

from e2e.seed import (
    dismiss_onboarding,
    inject_frontend_message,
    open_scene,
    seed_scene_without_world,
)

TITLE = "e2e-drawers"
TIMEOUT_MS = 30_000
ACTIVE = re.compile(r"v-navigation-drawer--active")
DRAWERS = ("drawer-scene", "drawer-clients", "drawer-director", "drawer-help", "drawer-debug")


def _scene(app, page, **kwargs):
    open_scene(page, seed_scene_without_world(app.root, project=TITLE, **kwargs))


def _active(page):
    return [t for t in DRAWERS if ACTIVE.search(page.get_by_test_id(t).get_attribute("class") or "")]


def _close_clients_if_open(page):
    """An unconfigured app opens the Clients drawer once; close it first."""
    clients = page.get_by_test_id("drawer-clients")
    expect(clients).to_have_class(ACTIVE, timeout=TIMEOUT_MS)
    clients.get_by_test_id("drawer-close").click()
    expect(clients).not_to_have_class(ACTIVE, timeout=10_000)


def _open_characters(page):
    """Open World Editor > Characters. A scene load can still switch to the
    story tab after we get here, so retry until the tab sticks."""
    main = page.locator("main.v-main")
    tab = main.get_by_role("tab", name="Characters")
    for _ in range(10):
        page.get_by_test_id("bottom-nav-world-editor").click()
        try:
            expect(main).to_have_attribute("data-tab", "world", timeout=3_000)
            tab.click(timeout=3_000)
            expect(tab).to_have_attribute("aria-selected", "true", timeout=3_000)
            return
        except (AssertionError, PlaywrightError):
            continue
    raise AssertionError("could not open World Editor > Characters")


def _open_more_tool(page, key):
    page.get_by_test_id("bottom-nav-more").click()
    page.get_by_test_id("more-sheet").wait_for(state="visible", timeout=10_000)
    page.get_by_test_id(f"more-tool-{key}").click()
    expect(page.get_by_test_id("more-sheet")).to_be_hidden()


def test_no_drawer_open_after_scene_load(app, phone_page):
    page = phone_page
    _close_clients_if_open(page)
    _scene(app, page)
    page.wait_for_timeout(1000)
    assert _active(page) == []


def test_drawers_are_exclusive(app, phone_page):
    page = phone_page
    _close_clients_if_open(page)
    _scene(app, page)
    page.get_by_test_id("bottom-nav-director").click()
    expect(page.get_by_test_id("drawer-director")).to_have_class(ACTIVE, timeout=10_000)
    _open_more_tool(page, "clients")
    expect(page.get_by_test_id("drawer-clients")).to_have_class(ACTIVE, timeout=10_000)
    expect(page.get_by_test_id("drawer-director")).not_to_have_class(ACTIVE, timeout=10_000)
    assert _active(page) == ["drawer-clients"]


def test_drawer_close_button(app, phone_page):
    page = phone_page
    _close_clients_if_open(page)
    _scene(app, page)
    for key, target in (
        ("clients", "drawer-clients"),
        ("help", "drawer-help"),
        ("debug", "drawer-debug"),
    ):
        _open_more_tool(page, key)
        drawer = page.get_by_test_id(target)
        expect(drawer).to_have_class(ACTIVE, timeout=10_000)
        drawer.get_by_test_id("drawer-close").click()
        expect(drawer).not_to_have_class(ACTIVE, timeout=10_000)
    page.get_by_test_id("bottom-nav-director").click()
    drawer = page.get_by_test_id("drawer-director")
    expect(drawer).to_have_class(ACTIVE, timeout=10_000)
    drawer.get_by_test_id("drawer-close").click()
    expect(drawer).not_to_have_class(ACTIVE, timeout=10_000)
    # the close button is a real tap target
    page.get_by_test_id("drawer-toggle-left").click()
    left = page.get_by_test_id("drawer-scene")
    expect(left).to_have_class(ACTIVE, timeout=10_000)
    box = left.get_by_test_id("drawer-close").bounding_box()
    assert box["width"] >= 40 and box["height"] >= 40
    assert left.bounding_box()["width"] <= 412 * 0.9 + 1


def test_settings_pick_closes_menu(app, phone_page):
    page = phone_page
    _close_clients_if_open(page)
    page.get_by_test_id("bottom-nav-settings").click()
    left = page.get_by_test_id("drawer-scene")
    expect(left).not_to_have_class(ACTIVE)
    page.get_by_test_id("drawer-toggle-left").click()
    expect(left).to_have_class(ACTIVE, timeout=10_000)
    left.get_by_text("Sound", exact=True).click()
    expect(left).not_to_have_class(ACTIVE, timeout=10_000)
    expect(page.locator("main.v-main").get_by_text("Playback volume for generated speech")).to_be_visible(
        timeout=10_000
    )


def test_world_editor_pick_closes_drawer(app, phone_page):
    page = phone_page
    _close_clients_if_open(page)
    _scene(
        app,
        page,
        characters=[{"name": "Elara", "description": "A ranger.", "active": True}],
    )
    left = page.get_by_test_id("drawer-scene")
    # a scene load can still switch to the story tab after we are on the
    # world tab (then the pick lands on the story list): retry only then; a
    # drawer that stays open on the world tab is a failure
    main = page.locator("main.v-main")
    for _ in range(10):
        _open_characters(page)
        page.get_by_test_id("drawer-toggle-left").click()
        expect(left).to_have_class(ACTIVE, timeout=10_000)
        left.get_by_text("Elara").locator("visible=true").first.click()
        try:
            expect(left).not_to_have_class(ACTIVE, timeout=3_000)
            break
        except AssertionError:
            if main.get_attribute("data-tab") == "world":
                raise
            left.get_by_test_id("drawer-close").click()
            expect(left).not_to_have_class(ACTIVE, timeout=10_000)
    else:
        raise AssertionError("the pick never reached the World Editor")
    expect(
        page.locator("main.v-main .v-card-title", has_text="Elara").first
    ).to_be_visible(timeout=10_000)


def test_empty_state_opens_list(app, phone_page):
    page = phone_page
    _close_clients_if_open(page)
    _scene(app, page)
    _open_characters(page)
    button = page.get_by_test_id("open-list")
    expect(button).to_be_visible(timeout=TIMEOUT_MS)
    expect(page.locator("main.v-main")).not_to_contain_text("on the left")
    button.click()
    expect(page.get_by_test_id("drawer-scene")).to_have_class(ACTIVE, timeout=10_000)


def test_unconfigured_drawer_opens_once(phone_page):
    page = phone_page
    clients = page.get_by_test_id("drawer-clients")
    expect(clients).to_have_class(ACTIVE, timeout=TIMEOUT_MS)
    clients.get_by_test_id("drawer-close").click()
    expect(clients).not_to_have_class(ACTIVE, timeout=10_000)
    for name in ("e2e-a", "e2e-b"):
        inject_frontend_message(
            page, {"type": "client_status", "name": name, "status": "error"}
        )
    page.wait_for_timeout(1000)
    expect(clients).not_to_have_class(ACTIVE)


def test_taken_over_card_fits(app, phone_page, browser):
    page = phone_page
    _scene(app, page)
    context = browser.new_context(viewport={"width": 412, "height": 915})
    try:
        p2 = context.new_page()
        p2.goto(app.frontend_url)
        dismiss_onboarding(p2)
        card = page.locator(".v-overlay--active .v-card", has_text="Open on another device")
        expect(card).to_be_visible(timeout=TIMEOUT_MS)
        assert round(card.bounding_box()["width"]) <= 379
        expect(card).to_contain_text(
            "This session is open on another device. Use it here instead?"
        )
        button = card.get_by_role("button", name="Use here")
        assert button.bounding_box()["width"] >= card.bounding_box()["width"] * 0.8
    finally:
        context.close()


def test_pinned_params_drawer_replaces_clients(app, phone_page):
    page = phone_page
    _close_clients_if_open(page)
    inject_frontend_message(
        page,
        {
            "type": "app_config",
            "data": {
                "clients": {"e2e-client": {"name": "e2e-client", "type": "openai"}},
                "presets": {"inference_param_panel": {"client": "e2e-client"}},
            },
        },
    )
    _open_more_tool(page, "clients")
    clients = page.get_by_test_id("drawer-clients")
    params = page.get_by_test_id("drawer-params")
    expect(clients).to_have_class(ACTIVE, timeout=10_000)
    expect(params).not_to_have_class(ACTIVE)
    clients.get_by_test_id("open-pinned-params").click()
    expect(params).to_have_class(ACTIVE, timeout=10_000)
    expect(clients).not_to_have_class(ACTIVE, timeout=10_000)
    assert params.bounding_box()["width"] <= 412
    params.get_by_test_id("drawer-close").click()
    expect(params).not_to_have_class(ACTIVE, timeout=10_000)
    expect(clients).to_have_class(ACTIVE, timeout=10_000)
