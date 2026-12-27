"""Character and scene images upload by tapping (a file picker), not only drop/paste."""

import json
import re
from pathlib import Path

from playwright.sync_api import expect

from e2e.seed import open_scene, seed_scene_without_world

TITLE = "e2e-upload"
TIMEOUT_MS = 30_000
ACTIVE = re.compile(r"v-navigation-drawer--active")
TINY = Path(__file__).resolve().parents[1] / "data" / "tiny.png"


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
    page.evaluate(
        """() => {
            const s = (window.__e2eSockets || []).filter(
                (x) => x.readyState === WebSocket.OPEN && x.protocol !== "vite-hmr"
            ).pop();
            window.__sent = [];
            const send = s.send.bind(s);
            s.send = (d) => { window.__sent.push(d); return send(d); };
        }"""
    )


def _uploads(page, kind="upload_scene_asset"):
    frames = [json.loads(d) for d in page.evaluate("() => window.__sent")]
    return [f for f in frames if f.get("type") == kind]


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


def _shown(cover):
    img = cover.locator(".v-img__img").first
    expect(img).to_have_attribute("src", re.compile("^data:image/"), timeout=TIMEOUT_MS)
    return img.get_attribute("src")


def _upload(button, files):
    # the input sits next to the visible button
    button.locator("xpath=..").locator("input[type=file]").set_input_files(files)


def test_upload_character_cover_on_phone(app, phone_page):
    page = phone_page
    _scene(app, page)
    main = _pick_character(page)
    cover = main.locator(".cover-image[aria-label]")

    button = cover.get_by_test_id("upload-image")
    expect(button).to_be_visible()
    _upload(button, str(TINY))

    _shown(cover)
    sent = _uploads(page)
    assert len(sent) == 1
    assert sent[0]["character_cover_image"] == "Elara"
    assert sent[0]["vis_type"] == "CHARACTER_CARD"
    assert sent[0]["content"].startswith("data:image/png;base64,")


def test_tapping_the_empty_card_opens_the_picker(app, phone_page):
    page = phone_page
    _scene(app, page)
    main = _pick_character(page)
    with page.expect_file_chooser(timeout=10_000) as chooser:
        main.locator(".empty-portrait.droppable").tap()
    chooser.value.set_files(str(TINY))
    _shown(main.locator(".cover-image[aria-label]"))


def test_replace_cover(app, phone_page, tmp_path):
    page = phone_page
    _scene(app, page)
    main = _pick_character(page)
    cover = main.locator(".cover-image[aria-label]")
    button = cover.get_by_test_id("upload-image")

    _upload(button, str(TINY))
    first = _shown(cover)

    # a different image (different bytes), and the same input takes it again
    other = tmp_path / "other.png"
    other.write_bytes(_recolor())
    _upload(button, str(other))
    expect(cover.locator(".v-img__img").first).not_to_have_attribute(
        "src", first, timeout=TIMEOUT_MS
    )
    assert len(_uploads(page)) == 2
    # picking the same file twice still triggers
    _upload(button, str(other))
    for _ in range(50):
        if len(_uploads(page)) == 3:
            break
        page.wait_for_timeout(100)
    assert len(_uploads(page)) == 3


def _recolor(color=(40, 40, 200)):
    """The 8x8 test PNG in another colour (same size)."""
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (8, 8), color).save(buf, format="PNG")
    return buf.getvalue()


def test_upload_visuals_tile(app, phone_page, tmp_path):
    page = phone_page
    _scene(app, page)
    main = _pick_character(page)
    main.get_by_role("tab", name="Visuals").click()
    # assets are keyed by their bytes: an image an earlier test saved would
    # add nothing, so this one has a colour of its own
    unique = tmp_path / "unique.png"
    unique.write_bytes(_recolor((20, 160, 60)))
    tile = main.locator(".dropzone-card").first
    expect(tile).to_be_visible(timeout=TIMEOUT_MS)
    assets = main.locator(".asset-card:visible:not(.dropzone-card)")
    page.wait_for_timeout(1_500)
    before = assets.count()

    tile.get_by_test_id("upload-image").locator("xpath=..").locator(
        "input[type=file]"
    ).set_input_files(str(unique))

    expect(assets).to_have_count(before + 1, timeout=TIMEOUT_MS)
    sent = [f for f in _uploads(page, "scene_assets") if f.get("action") == "add"]
    assert len(sent) == 1
    assert sent[0]["character_name"] == "Elara"


def test_upload_scene_cover(app, phone_page, tmp_path):
    page = phone_page
    _scene(app, page)
    _open_world(page, "Scene")
    page.get_by_test_id("drawer-toggle-left").click()
    left = page.get_by_test_id("drawer-scene")
    expect(left).to_have_class(ACTIVE, timeout=10_000)
    cover = left.locator(".cover-image[aria-label]")
    expect(cover).to_be_visible(timeout=TIMEOUT_MS)

    scene_png = tmp_path / "scene.png"
    scene_png.write_bytes(_recolor((200, 160, 20)))
    _upload(cover.get_by_test_id("upload-image"), str(scene_png))

    _shown(cover)
    sent = _uploads(page)
    assert len(sent) == 1
    assert sent[0]["scene_cover_image"] is True
    assert sent[0]["vis_type"] == "SCENE_CARD"


def test_upload_buttons_are_tap_sized_on_phone(app, phone_page):
    page = phone_page
    _scene(app, page)
    main = _pick_character(page)

    cover_btn = main.locator(".cover-image[aria-label]").get_by_test_id("upload-image")
    expect(cover_btn).to_be_visible()
    assert cover_btn.bounding_box()["height"] >= 40

    main.get_by_role("tab", name="Visuals").click()
    tile_btn = main.locator(".dropzone-card").first.get_by_test_id("upload-image")
    expect(tile_btn).to_be_visible(timeout=TIMEOUT_MS)
    assert tile_btn.bounding_box()["height"] >= 40


def test_cover_hint_wording_follows_the_pointer(app, phone_page):
    page = phone_page
    _scene(app, page)
    _open_world(page, "Scene")
    page.get_by_test_id("drawer-toggle-left").click()
    left = page.get_by_test_id("drawer-scene")
    expect(left).to_have_class(ACTIVE, timeout=10_000)
    hint = left.locator(".drop-hint")
    expect(hint.first).to_be_visible(timeout=TIMEOUT_MS)
    text = hint.first.inner_text()
    assert text.startswith("Tap to upload or paste"), text
    assert "drag" not in text and "Click" not in text, text


def test_cover_hint_on_a_mouse_says_click_and_drag(app, page):
    page.set_viewport_size({"width": 1400, "height": 900})
    open_scene(page, seed_scene_without_world(app.root, project=TITLE))
    page.get_by_role("tab", name="World Editor").click()
    main = page.locator("main.v-main")
    main.get_by_role("tab", name="Scene", exact=True).click()
    hint = page.locator(".cover-image .drop-hint").first
    expect(hint).to_be_visible(timeout=TIMEOUT_MS)
    assert hint.inner_text().startswith("Click to upload, or drag, drop or paste")
