"""Foundations of the mobile UI: the phone fixture, viewport meta, injection."""

from e2e.seed import (
    inject_frontend_message,
    open_scene,
    seed_scene_without_world,
)

TITLE = "e2e-phone"


def test_phone_fixture_is_a_touch_phone(phone_page):
    assert phone_page.evaluate("matchMedia('(pointer: coarse)').matches") is True
    assert phone_page.evaluate("innerWidth") == 412


def test_viewport_meta_resizes_content(phone_page):
    content = phone_page.evaluate(
        "document.querySelector('meta[name=viewport]').content"
    )
    assert "interactive-widget=resizes-content" in content


def test_inject_frontend_message_renders(app, phone_page):
    open_scene(phone_page, seed_scene_without_world(app.root, project=TITLE))
    text = "A raven lands on the sill."
    inject_frontend_message(
        phone_page, {"type": "narrator", "id": 9001, "message": text}
    )
    phone_page.get_by_text(text).first.wait_for(state="visible", timeout=10_000)
