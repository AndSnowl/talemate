"""Settings pages and big dialogs fit a phone (and stay as they were on desktop)."""

import re

from playwright.sync_api import expect

from e2e.seed import open_scene, seed_scene_without_world

TITLE = "e2e-settings"
TIMEOUT_MS = 30_000
ACTIVE = re.compile(r"v-navigation-drawer--active")
PHONE_W = 412

# every element of the settings content that sticks out past the viewport,
# ignoring what sits inside a scroller (tab strips, tables with a wrapper)
OVERFLOW_JS = """
(sel) => {
  const root = document.querySelector(sel);
  const w = window.innerWidth;
  const bad = [];
  for (const el of root.querySelectorAll('*')) {
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height) continue;
    const cs = getComputedStyle(el);
    if (cs.visibility === 'hidden' || cs.display === 'none') continue;
    let scrolled = false;
    for (let p = el.parentElement; p && p !== root; p = p.parentElement) {
      const ox = getComputedStyle(p).overflowX;
      if (ox === 'auto' || ox === 'scroll') { scrolled = true; break; }
    }
    if (scrolled) continue;
    if (r.right > w + 1) bad.push(el.tagName + '.' + el.className + ' ' + Math.round(r.right));
  }
  return {bad: bad.slice(0, 8), scroll: document.documentElement.scrollWidth, w};
}
"""


def _close_clients_if_open(page):
    """An unconfigured app opens the Clients drawer once; close it first."""
    clients = page.get_by_test_id("drawer-clients")
    close = clients.get_by_test_id("drawer-close")
    if close.count():
        expect(clients).to_have_class(ACTIVE, timeout=TIMEOUT_MS)
        close.click()
        expect(clients).not_to_have_class(ACTIVE, timeout=10_000)


def _settings_page(page, title):
    """Open Settings and pick ``title`` from the menu drawer."""
    page.get_by_test_id("bottom-nav-settings").click()
    left = page.get_by_test_id("drawer-scene")
    page.get_by_test_id("drawer-toggle-left").click()
    expect(left).to_have_class(ACTIVE, timeout=10_000)
    left.get_by_text(title, exact=True).click()
    page.wait_for_timeout(500)
    # picking the page that is already open changes nothing: close by hand
    if ACTIVE.search(left.get_attribute("class") or ""):
        left.get_by_test_id("drawer-close").click()
    expect(left).not_to_have_class(ACTIVE, timeout=10_000)
    page.locator(".app-settings-content").wait_for(state="visible", timeout=10_000)
    # the page window cross-fades: wait until only the new page is active
    page.wait_for_function(
        """() => [...document.querySelectorAll('.app-settings-content .v-window-item--active')]
            .filter((e) => e.parentElement.closest('.v-window').parentElement
                .classList.contains('app-settings-content')).length === 1""",
        timeout=10_000,
    )


def _fits(page, selector=".app-settings"):
    res = page.evaluate(OVERFLOW_JS, selector)
    assert res["bad"] == [], res
    assert res["scroll"] <= res["w"], res


def _select(page):
    """The list select of the page showing (earlier pages stay mounted)."""
    return page.locator('.app-settings-content [data-testid="list-select"]:visible')


def _width(locator):
    return locator.bounding_box()["width"]


def _add_client(page):
    """Add a client in the working copy (what the "Add client" button does).

    The e2e app runs without a client and has no config seeding hook, so this
    goes through the UI; nothing is saved.
    """
    page.locator('[data-setting-anchor="add-client"]').click()
    page.get_by_text("Client type").wait_for(state="visible", timeout=10_000)
    page.locator(".v-menu .v-list-item").first.click()
    page.get_by_label("Client Name").wait_for(state="visible", timeout=10_000)


def test_clients_page_fits(phone_page):
    page = phone_page
    _close_clients_if_open(page)
    _settings_page(page, "Clients")
    _add_client(page)
    expect(_select(page)).to_be_visible()
    assert _width(page.get_by_label("Client Name")) >= 300
    _fits(page)
    page.get_by_test_id("client-actions").click()
    for name in ("Remove", "Assign to all agents"):
        item = page.locator(".v-overlay--active .v-list-item", has_text=name)
        expect(item).to_be_visible()
        box = item.bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= PHONE_W, name


def test_list_select_keeps_item_status(phone_page):
    page = phone_page
    _close_clients_if_open(page)
    _settings_page(page, "Clients")
    _add_client(page)
    select = _select(page)
    # the selection shows the status dot, the type hint and the Unsaved marker
    selection = select.get_by_test_id("list-select-selection")
    expect(selection.get_by_test_id("item-status")).to_be_visible()
    expect(selection.get_by_test_id("item-chip")).to_have_text("Unsaved")
    expect(selection.locator(".text-body-small")).to_be_visible()
    # and so does the open list
    select.click()
    row = page.locator(".v-overlay--active .v-list-item").first
    expect(row.get_by_test_id("item-status")).to_be_visible()
    expect(row.get_by_test_id("item-chip")).to_have_text("Unsaved")
    expect(row.locator(".v-list-item-subtitle")).to_be_visible()
    page.keyboard.press("Escape")
    # agents without a client say so
    _settings_page(page, "Agents")
    select = _select(page)
    select.click()
    rows = page.locator(".v-overlay--active .v-list-item")
    rows.first.wait_for(state="visible", timeout=TIMEOUT_MS)
    expect(rows.get_by_text("No client assigned").first).to_be_visible()
    expect(rows.first.get_by_test_id("item-status")).to_be_visible()


def test_unsaved_marker_is_a_label(phone_page):
    page = phone_page
    _close_clients_if_open(page)
    _settings_page(page, "Clients")
    _add_client(page)
    expect(page.get_by_test_id("settings-unsaved")).to_have_text("Unsaved")


def test_onboarding_close_clear_of_title(app, browser):
    context = browser.new_context(
        viewport={"width": PHONE_W, "height": 915}, is_mobile=True, has_touch=True
    )
    try:
        page = context.new_page()
        page.goto(app.frontend_url)
        close = page.locator(".wizard-close")
        close.wait_for(state="visible", timeout=TIMEOUT_MS)
        page.wait_for_timeout(600)
        title = page.get_by_text("Welcome to Talemate")
        c = close.bounding_box()
        t = title.evaluate(
            """(el) => { const r = document.createRange(); r.selectNodeContents(el);
                const b = r.getBoundingClientRect(); return {x: b.x, right: b.right, y: b.y, bottom: b.bottom}; }"""
        )
        assert t["right"] <= c["x"] or t["bottom"] <= c["y"], (c, t)
        assert page.locator(".wizard-card").bounding_box()["width"] == PHONE_W
    finally:
        context.close()


def test_agents_page_fits(phone_page):
    page = phone_page
    _close_clients_if_open(page)
    _settings_page(page, "Agents")
    select = _select(page)
    expect(select).to_be_visible(timeout=TIMEOUT_MS)
    text = select.locator(".list-select-selection .text-truncate").first
    expect(text).to_be_visible()
    assert text.evaluate("(e) => e.scrollWidth <= e.clientWidth"), text.evaluate("(e) => [e.textContent, e.scrollWidth, e.clientWidth, e.className]")
    assert _width(select) >= 300
    # the open list shows whole names too
    select.click()
    items = page.locator(".v-overlay--active .v-list-item-title")
    items.first.wait_for(state="visible", timeout=10_000)
    assert items.count() >= 3
    cut = [
        items.nth(i).evaluate("(e) => [e.textContent, e.scrollWidth, e.clientWidth]")
        for i in range(items.count())
        if not items.nth(i).evaluate("(e) => e.scrollWidth <= e.clientWidth")
    ]
    assert not cut, cut
    page.keyboard.press("Escape")
    # editor fields use the full width
    field = page.locator(".app-settings-content .v-expansion-panel .v-field").first
    field.wait_for(state="visible", timeout=10_000)
    assert _width(field) >= 300
    _fits(page)


def test_presets_pages_fit(phone_page):
    page = phone_page
    _close_clients_if_open(page)
    for title in ("Embeddings", "System Prompts", "Inference"):
        _settings_page(page, title)
        select = _select(page)
        expect(select).to_be_visible(timeout=TIMEOUT_MS)
        _fits(page)
        assert _width(select) >= 300
        # pick the first real entry: its editor shows under the select
        select.click()
        options = page.locator(".v-overlay--active .v-list-item")
        options.nth(1 if title == "Embeddings" else 0).click()
        editor = page.locator(".app-settings-content .v-card:has(.v-field):visible").last
        expect(editor).to_be_visible(timeout=10_000)
        assert _width(editor) >= 300, title
        _fits(page)


def test_appearance_fits(phone_page):
    page = phone_page
    _close_clients_if_open(page)
    _settings_page(page, "Visuals")
    expect(page.get_by_text("Portrait", exact=True)).to_be_visible(timeout=TIMEOUT_MS)
    _fits(page)
    for sel in page.locator(".app-settings-content .v-table .v-select").all():
        assert _width(sel) >= 200
    # label above its control
    label = page.get_by_text("Portrait", exact=True).bounding_box()
    control = page.locator(".app-settings-content .v-table .v-select").first.bounding_box()
    assert label["y"] < control["y"]
    _settings_page(page, "Messages")
    picker = page.locator(".app-settings-content .v-color-picker")
    picker.wait_for(state="attached", timeout=10_000)
    page.get_by_text("Narrator").first.wait_for(state="visible")
    _fits(page)
    box = picker.bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= PHONE_W


def test_small_pages_fit(phone_page):
    page = phone_page
    _close_clients_if_open(page)
    for title in ("Sound", "General", "Player Character", "Environment Variables"):
        _settings_page(page, title)
        _fits(page)
    _settings_page(page, "Sound")
    assert _width(page.locator(".app-settings-content .v-slider").first) >= 300


def test_settings_first_control_near_top(phone_page):
    page = phone_page
    _close_clients_if_open(page)
    _settings_page(page, "Sound")
    control = page.locator(".app-settings-content .v-input").first
    expect(control).to_be_visible()
    top = control.bounding_box()["y"]
    pin = page.locator(".app-settings-toolbar-pin").bounding_box()
    assert top <= 200, top
    # sticky toolbar + page header
    assert top - pin["y"] <= 120, (top, pin)
    # the description is behind an info icon
    info = page.get_by_test_id("settings-page-info")
    expect(page.get_by_test_id("settings-page-description")).to_have_count(0)
    info.click()
    expect(page.get_by_test_id("settings-page-description")).to_be_visible()


def test_visual_library_fullscreen(app, phone_page):
    page = phone_page
    _close_clients_if_open(page)
    open_scene(page, seed_scene_without_world(app.root, project=TITLE))
    page.get_by_test_id("bottom-nav-more").click()
    page.get_by_test_id("more-tool-visual-library").click()
    dialog = page.locator(".v-dialog > .v-overlay__content").last
    expect(dialog).to_be_visible(timeout=10_000)
    page.wait_for_timeout(600)  # the dialog scales in
    assert _width(dialog) == PHONE_W
    page.get_by_role("tab", name="Scene Assets").click()
    viewer = page.get_by_text("Select an asset to view")
    expect(viewer).to_be_visible(timeout=10_000)
    assets = page.get_by_text("Assets", exact=True)
    assert assets.bounding_box()["y"] < viewer.bounding_box()["y"]
    assert _width(page.locator(".dropzone:visible")) >= 300
    assert page.evaluate("document.documentElement.scrollWidth") <= PHONE_W


def test_desktop_settings_unchanged(app, page):
    # 1280x720, fine pointer: the list and the editor stay side by side
    assert page.evaluate("innerWidth") >= 1200
    page.get_by_role("tab", name="Settings").click()
    page.get_by_text("Clients", exact=True).first.click()
    page.locator(".app-settings-content").wait_for(state="visible", timeout=10_000)
    assert _select(page).count() == 0
    _add_client(page)
    item = page.locator(".app-settings-content .v-list-item").first.bounding_box()
    name = page.get_by_label("Client Name").bounding_box()
    assert item["x"] + item["width"] <= name["x"]
    assert item["width"] < 450


def test_desktop_dialog_not_fullscreen(app, page):
    open_scene(page, seed_scene_without_world(app.root, project=TITLE))
    page.locator("button:has(.mdi-image-multiple-outline)").first.click()
    dialog = page.locator(".v-dialog > .v-overlay__content").last
    expect(dialog).to_be_visible(timeout=10_000)
    assert _width(dialog) < page.evaluate("innerWidth")
    assert not page.locator(".v-dialog--fullscreen").count()
