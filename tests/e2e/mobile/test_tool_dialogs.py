"""Dialogs opened from the scene tool row stay readable on a phone."""

from playwright.sync_api import expect

from e2e.mobile.squeeze import squeezed
from e2e.mobile.test_scene_input import _scene

DIALOG = ".v-dialog.v-overlay--active"


def _open_from_menu(page, button, item):
    page.get_by_role("button", name=button).tap()
    page.get_by_text(item, exact=True).tap()
    expect(page.locator(DIALOG)).to_be_visible(timeout=10_000)
    page.wait_for_timeout(600)  # the dialog finishes opening


def test_introduce_character_dialog_readable(app, phone_page):
    page = phone_page
    _scene(app, page)
    _open_from_menu(page, "Creative tools", "Introduce new character (Directed)")
    assert squeezed(page, DIALOG) == []


def test_long_progress_dialog_readable(app, phone_page):
    page = phone_page
    _scene(app, page)
    _open_from_menu(page, "Director actions", "Generate long progress")
    dialog = page.locator(DIALOG)
    assert squeezed(page, DIALOG) == []
    # the sliders keep a track to drag along
    tracks = dialog.locator(".v-slider-track")
    assert tracks.count() == 2
    for i in range(tracks.count()):
        assert tracks.nth(i).bounding_box()["width"] >= 150, i
    # both modes of the toggle are on screen
    card = dialog.locator(".v-card").first.bounding_box()
    for mode in ("Expand", "Turn by turn"):
        box = dialog.get_by_role("button", name=mode).bounding_box()
        assert (
            box["x"] >= card["x"]
            and box["x"] + box["width"] <= card["x"] + card["width"]
        ), mode
