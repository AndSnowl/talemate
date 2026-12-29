"""World Editor pages, Mods, Templates and the scene library fit a phone."""

import re

import pytest
from playwright.sync_api import expect

from e2e.mobile.squeeze import squeezed
from e2e.seed import (
    SOCKET_HOOK_JS,
    close_scene,
    dismiss_onboarding,
    inject_frontend_message,
    open_scene,
    seed_scene_without_world,
)

TITLE = "e2e-world-editor"
TIMEOUT_MS = 30_000
ACTIVE = re.compile(r"v-navigation-drawer--active")

# elements of `sel` that stick out past the viewport (scrollers excluded)
OVERFLOW_JS = """
(sel) => {
  const root = document.querySelector(sel);
  const w = window.innerWidth;
  const bad = [];
  for (const el of root.querySelectorAll('*')) {
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height) continue;
    if (el.closest('.v-navigation-drawer, .v-overlay')) continue;
    const cs = getComputedStyle(el);
    if (cs.visibility === 'hidden' || cs.display === 'none') continue;
    let scrolled = false;
    for (let p = el.parentElement; p && p !== root; p = p.parentElement) {
      const ox = getComputedStyle(p).overflowX;
      if (ox === 'auto' || ox === 'scroll' || ox === 'hidden') { scrolled = true; break; }
    }
    if (scrolled) continue;
    if (r.right > w + 1) bad.push(el.tagName + '.' + el.className + ' ' + Math.round(r.right));
  }
  return {bad: bad.slice(0, 8), scroll: document.documentElement.scrollWidth, w};
}
"""


def _scene(app, page):
    open_scene(
        page,
        seed_scene_without_world(
            app.root,
            project=TITLE,
            characters=[{"name": "Elara", "description": "A ranger.", "active": True}],
        ),
    )
    clients = page.get_by_test_id("drawer-clients")
    close = clients.get_by_test_id("drawer-close")
    if close.count():
        expect(clients).to_have_class(ACTIVE, timeout=TIMEOUT_MS)
        close.click()
        expect(clients).not_to_have_class(ACTIVE, timeout=10_000)


def _open_world(page, tab_name):
    """World Editor > tab."""
    main = page.locator("main.v-main")
    tab = main.get_by_role("tab", name=tab_name, exact=True)
    page.get_by_test_id("bottom-nav-world-editor").click()
    expect(main).to_have_attribute("data-tab", "world", timeout=TIMEOUT_MS)
    tab.click()
    expect(tab).to_have_attribute("aria-selected", "true", timeout=TIMEOUT_MS)
    return main


def _pick_character(page):
    left = page.get_by_test_id("drawer-scene")
    main = _open_world(page, "Characters")
    page.get_by_test_id("drawer-toggle-left").click()
    expect(left).to_have_class(ACTIVE, timeout=10_000)
    left.get_by_text("Elara").locator("visible=true").first.click()
    expect(left).not_to_have_class(ACTIVE, timeout=10_000)
    expect(main.locator(".cover-image[aria-label]")).to_be_visible(timeout=TIMEOUT_MS)
    return main


def _more_tab(page, value):
    """More > tab."""
    main = page.locator("main.v-main")
    page.get_by_test_id("bottom-nav-more").click()
    page.get_by_test_id("more-sheet").wait_for(state="visible", timeout=10_000)
    page.get_by_test_id(f"more-tab-{value}").click()
    expect(page.get_by_test_id("more-sheet")).to_be_hidden()
    expect(main).to_have_attribute("data-tab", value, timeout=TIMEOUT_MS)


def test_character_page_fits(app, phone_page):
    page = phone_page
    _scene(app, page)
    main = _pick_character(page)
    page.wait_for_timeout(500)
    res = page.evaluate(OVERFLOW_JS, "main.v-main")
    assert res["bad"] == [], res
    assert res["scroll"] <= res["w"], res
    # the name is fully visible (not clipped by the card)
    name = main.locator(".v-card-title", has_text="Elara").first
    box = name.bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= 412 + 1, box
    # the first tab's content starts near the top, not ~1000 px down
    tab = main.get_by_role("tab", name="Description")
    expect(tab).to_be_visible()
    assert tab.bounding_box()["y"] < 460, tab.bounding_box()  # 40 px buttons
    # the thumbnail is small and the actions are in a menu
    assert main.locator("[data-testid=character-phone-header] .cover-image").bounding_box()["width"] <= 100
    page.get_by_test_id("character-actions").click()
    for label in ("Generate Image", "Suggest Changes", "Delete"):
        expect(
            page.locator(".v-overlay--active .v-list-item").filter(
                has_text=re.compile(rf"^{label}$")
            )
        ).to_be_visible()


def test_character_delete_still_confirms(app, phone_page):
    page = phone_page
    _scene(app, page)
    main = _pick_character(page)
    page.get_by_test_id("character-actions").click()
    page.locator(".v-overlay--active .v-list-item", has_text="Delete").click()
    expect(main.get_by_text("Confirm Deletion")).to_be_visible()


def test_visuals_tabs_horizontal(app, phone_page):
    page = phone_page
    _scene(app, page)
    main = _pick_character(page)
    main.get_by_role("tab", name="Visuals").click()
    page.wait_for_timeout(1000)  # let the tab window finish sliding
    for label in ("Cover", "Portrait"):
        tab = main.get_by_role("tab", name=label, exact=True)
        expect(tab).to_be_visible(timeout=10_000)
        box = tab.bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= 412, (label, box)
        clipped = tab.evaluate(
            "(t) => [...t.querySelectorAll('.v-btn__content')].some(c => c.scrollWidth > c.clientWidth + 1)"
        )
        assert not clipped, label
    # horizontal: the tabs share a row
    a = main.get_by_role("tab", name="Cover", exact=True).bounding_box()
    b = main.get_by_role("tab", name="Portrait", exact=True).bounding_box()
    assert abs(a["y"] - b["y"]) < 5, (a, b)


def test_pins_list_usable(app, phone_page):
    page = phone_page
    _scene(app, page)
    main = _open_world(page, "Pins")
    page.wait_for_timeout(1000)  # let the tab window finish sliding
    empty = main.get_by_text("No pins defined.").locator("xpath=ancestor::*[contains(@class,'v-card')][1]")
    expect(empty).to_be_visible(timeout=10_000)
    assert empty.bounding_box()["width"] >= 360, empty.bounding_box()


def test_world_editor_toolbar_fits(app, phone_page):
    page = phone_page
    _scene(app, page)
    main = _open_world(page, "Pins")
    page.wait_for_timeout(1000)
    toolbar = main.locator(".we-toolbar").locator("visible=true").first
    res = toolbar.evaluate(
        "(t) => [...t.querySelectorAll('*')].filter(e => { const r = e.getBoundingClientRect();"
        " return r.width && r.right > window.innerWidth + 1 }).map(e => e.tagName + '.' + e.className.toString().slice(0, 60))"
    )
    assert res == [], res


def test_mods_install_reachable(app, phone_page):
    page = phone_page
    _scene(app, page)
    _more_tab(page, "package_manager")
    main = page.locator("main.v-main")
    # the e2e app has no registry: hand the page a package list
    inject_frontend_message(
        page,
        {
            "type": "package_manager",
            "action": "package_list",
            "data": [
                {
                    "name": "Dynamic Storyline With A Long Name",
                    "author": "Talemate",
                    "description": "Adds a dynamic storyline.",
                    "installable": True,
                    "registry": "package/talemate/DynamicStoryline",
                    "status": "not_installed",
                    "configured": False,
                    "errors": [],
                    "package_properties": {},
                }
            ],
        },
    )
    button = main.get_by_role("button", name=re.compile("^(Install|Uninstall)")).first
    expect(button).to_be_visible(timeout=TIMEOUT_MS)
    button.scroll_into_view_if_needed()
    box = button.bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= 412, box
    assert box["width"] >= 300, box  # full width
    assert box["height"] >= 40, box


def test_templates_header_stacks(app, phone_page):
    page = phone_page
    _scene(app, page)
    _more_tab(page, "templates")
    res = page.evaluate(OVERFLOW_JS, "main.v-main")
    assert res["bad"] == [], res


def test_scene_list_delete_confirms(app, phone_page):
    page = phone_page
    _scene(app, phone_page)
    _more_tab(page, "home")
    main = page.locator("main.v-main")
    library = main.get_by_text("Scene Library").locator("visible=true").first
    expect(library).to_be_visible(timeout=TIMEOUT_MS)
    delete = main.get_by_role("button", name=re.compile("Delete scene project"))
    if not delete.count():
        delete = main.locator("button:has(.mdi-folder-remove-outline)")
    first = delete.locator("visible=true").first
    expect(first).to_be_visible(timeout=TIMEOUT_MS)
    box = first.bounding_box()
    assert box["width"] >= 40 and box["height"] >= 40, box
    first.tap()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_be_visible(timeout=10_000)
    expect(dialog).to_contain_text("permanently delete")
    # nothing was deleted: the project's scene file is still on disk
    assert (app.root / "scenes" / TITLE).exists()


# While a scene is loading (until its scene.loaded is in) the bottom nav must
# not offer World Editor: the load's end resets that editor, which would undo a
# tab picked meanwhile (and the load opens the story). Counts the frames in
# which the button is enabled before then.
_WATCH_NAV_JS = """
() => {
    window.__e2eLoading = false;
    window.__e2eLoaded = false;
    window.__e2eEarly = 0;
    for (const s of window.__e2eSockets.filter((s) => s.protocol !== 'vite-hmr')) {
        s.addEventListener('message', (e) => {
            const d = JSON.parse(e.data);
            if (d.type === 'system' && d.id === 'scene.loading') {
                window.__e2eLoading = true;
            }
            if (d.type === 'system' && d.id === 'scene.loaded') {
                window.__e2eLoaded = true; // the app's own handling ran first
            }
        });
    }
    const watch = () => {
        const b = document.querySelector('[data-testid=bottom-nav-world-editor]');
        if (b && !b.disabled && window.__e2eLoading && !window.__e2eLoaded) window.__e2eEarly += 1;
        requestAnimationFrame(watch);
    };
    watch();
}
"""


def test_world_editor_is_not_offered_while_the_scene_loads(app, phone_page):
    page = phone_page
    path = seed_scene_without_world(app.root, project=TITLE)
    page.evaluate(_WATCH_NAV_JS)
    page.evaluate(
        "(p) => window.__e2eSockets.filter((s) => s.protocol !== 'vite-hmr').pop()"
        ".send(JSON.stringify({type: 'load_scene', file_path: p}))",
        str(path),
    )
    # (a scene left over from an earlier test can enable the nav before this
    # load starts: only the load's own span counts)
    page.wait_for_function("() => window.__e2eLoaded", timeout=TIMEOUT_MS)
    nav = page.get_by_test_id("bottom-nav-world-editor")
    expect(nav).to_be_enabled(timeout=TIMEOUT_MS)
    assert page.evaluate("() => window.__e2eEarly") == 0


def test_character_menu_keeps_the_hints(app, phone_page):
    page = phone_page
    _scene(app, page)
    _pick_character(page)
    page.get_by_test_id("character-actions").click()
    hint = page.get_by_test_id("make-player-hint")
    expect(hint).to_be_visible(timeout=10_000)
    expect(hint).to_contain_text("Mark Elara as the player character")
    expect(page.locator(".v-overlay--active .v-list")).to_contain_text(
        "Share this character with other scenes"
    )


def test_load_ends_on_story_after_a_reconnect_during_it(app, phone_page):
    page = phone_page
    main = page.locator("main.v-main")
    expect(main).to_have_attribute("data-tab", "home", timeout=TIMEOUT_MS)
    # the socket drops and the page reconnects in resume mode
    before = page.evaluate("() => window.__e2eSockets.length")
    page.evaluate(
        "() => window.__e2eSockets.filter((s) => s.protocol !== 'vite-hmr')"
        ".forEach((s) => s.close())"
    )
    page.evaluate("() => document.dispatchEvent(new Event('visibilitychange'))")
    page.wait_for_function(
        f"() => window.__e2eSockets.length > {before}"
        " && window.__e2eSockets.some((s) => s.readyState === WebSocket.OPEN"
        " && s.protocol !== 'vite-hmr')",
        timeout=TIMEOUT_MS,
    )
    # a load is under way; the reconnect gets its history (a resync, which a
    # resumed tab does not show), then the load's own end arrives
    for message in (
        {"type": "system", "id": "scene.loading", "status": "loading"},
        {"type": "system", "id": "scene.history_ready", "data": {"hidden": True, "resync": True}},
    ):
        inject_frontend_message(page, message)
    expect(main).to_have_attribute("data-tab", "home")
    inject_frontend_message(
        page,
        {
            "type": "system",
            "id": "scene.loaded",
            "status": "success",
            "data": {"hidden": True, "environment": "scene"},
        },
    )
    expect(main).to_have_attribute("data-tab", "main", timeout=10_000)


def test_character_menu_suggests_with_instructions(app, phone_page):
    page = phone_page
    _scene(app, page)
    _pick_character(page)
    # the item is disabled until the app has a client: mark it ready
    page.evaluate(
        """() => {
            let c = document.querySelector('main.v-main').__vueParentComponent;
            while (c && !('ready' in (c.proxy.$data || {}))) c = c.parent;
            c.proxy.ready = true;
        }"""
    )
    page.get_by_test_id("character-actions").click()
    item = page.get_by_test_id("suggest-changes-with-instructions")
    expect(item).to_be_visible(timeout=10_000)
    page.wait_for_timeout(600)  # the menu finishes opening
    assert item.bounding_box()["height"] >= 40
    item.click()
    expect(
        page.locator(".v-overlay--active .v-card", has_text="Suggest Changes")
    ).to_be_visible(timeout=10_000)
    expect(page.locator(".v-overlay--active textarea").first).to_be_visible()


# the character page's card: its content wider than the card (clipped, or
# scrolled sideways by a focused tab), and the tabs column past the card
CHARACTER_CARD_JS = """
() => {
  const col = document.querySelector('main.v-main .character-main-col');
  const row = col.closest('.v-row');
  const card = row.closest('.v-card');
  return {
    cardScroll: card.scrollWidth,
    cardWidth: card.clientWidth,
    cardScrollLeft: card.scrollLeft,
    colRight: Math.round(col.getBoundingClientRect().right),
    cardRight: Math.round(card.getBoundingClientRect().right),
  };
}
"""


# a visual agent with image create and edit backends up, so the Visuals pages
# render their Generate cards
VISUAL_AGENT_READY = {
    "type": "agent_status",
    "name": "visual",
    "status": "idle",
    "message": "",
    "client": None,
    "meta": {
        "image_create": {"status": "BackendStatusType.OK"},
        "image_edit": {"status": "BackendStatusType.OK"},
    },
    "data": {"actions": {}, "scene_overrides": {}},
}


@pytest.mark.parametrize("width", [1400, 1675, 1920])
def test_character_subpages_fit_desktop(app, browser, width):
    """Desktop: no character subpage (Visuals, Actor, ...) runs off the card."""
    context = browser.new_context(viewport={"width": width, "height": 1000})
    context.add_init_script(SOCKET_HOOK_JS)
    page = context.new_page()
    try:
        page.goto(app.frontend_url)
        dismiss_onboarding(page)
        _scene(app, page)
        main = page.locator("main.v-main")
        page.locator("header.v-app-bar .v-tab", has_text="World Editor").click()
        expect(main).to_have_attribute("data-tab", "world", timeout=TIMEOUT_MS)
        main.get_by_role("tab", name="Characters", exact=True).click()
        page.get_by_test_id("drawer-scene").get_by_text("Elara").locator(
            "visible=true"
        ).first.click()
        expect(main.locator(".cover-image[aria-label]")).to_be_visible(timeout=TIMEOUT_MS)
        inject_frontend_message(page, VISUAL_AGENT_READY)
        failures = []
        for name in ("Description", "Attributes", "Details", "States", "Actor", "Visuals", "Knowledge"):
            tab = main.locator(".character-main-col").get_by_role("tab", name=name, exact=True)
            if not tab.count():
                continue
            tab.click()
            page.wait_for_timeout(800)  # let the tab window finish sliding
            res = page.evaluate(CHARACTER_CARD_JS)
            if (
                res["cardScroll"] > res["cardWidth"] + 1
                or res["cardScrollLeft"]
                or res["colRight"] > res["cardRight"] + 1
            ):
                failures.append((name, res))
        assert failures == [], failures
    finally:
        try:
            close_scene(page, timeout_ms=5_000)
        except Exception:
            pass
        context.close()


@pytest.mark.parametrize("tab_name", ["Attributes", "Details", "States"])
def test_character_list_tabs_readable(app, phone_page, tab_name):
    # the item list and its editor stack on a phone instead of sharing the
    # width, so no label is split mid-word
    page = phone_page
    _scene(app, page)
    main = _pick_character(page)
    tab = main.get_by_role("tab", name=tab_name, exact=True).first
    tab.scroll_into_view_if_needed()
    tab.click()
    expect(tab).to_have_attribute("aria-selected", "true", timeout=TIMEOUT_MS)
    page.wait_for_timeout(500)
    assert squeezed(page, "main.v-main") == []
