"""Scene input and message actions on touch: Enter is a newline, act-as and
message actions are menus, a draft is kept until the backend takes the text."""

import json
import re

from playwright.sync_api import expect

from e2e.seed import (
    inject_frontend_message,
    open_scene,
    seed_scene_without_world,
)

TITLE = "e2e-scene-input"
TIMEOUT_MS = 30_000
ACTIVE = re.compile(r"v-navigation-drawer--active")
CHARACTERS = [
    {"name": "Hero", "is_player": True},
    {"name": "Ilsa"},
]

# the scene input is disabled until the app has a client: force it ready
_READY_JS = """
() => {
    let c = document.querySelector('.scene-message-input-root').__vueParentComponent;
    while (c && !('ready' in (c.data || {}))) c = c.parent;
    c.ctx.configurationRequired = () => false;
    c.proxy.ready = true;
}
"""


def _scene(app, page, narration=None):
    open_scene(
        page,
        seed_scene_without_world(
            app.root,
            project=TITLE,
            characters=CHARACTERS,
            messages=[{"text": narration}] if narration else [],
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
    inject_frontend_message(
        page,
        {
            "type": "request_input",
            "message": None,
            "character": "Hero",
            "data": {"reason": "talk"},
            "reason": "talk",
        },
    )
    box = _box(page)
    expect(box).to_be_enabled(timeout=TIMEOUT_MS)
    return box


def _box(page):
    return page.locator(".scene-message-input-root textarea").first


def _hook_sends(page, drop=False):
    """Record what the page sends on its backend socket; with ``drop`` the
    frames never leave the page (the backend never hears them)."""
    page.evaluate(
        """(drop) => {
            const s = (window.__e2eSockets || []).filter(
                (x) => x.readyState === WebSocket.OPEN && x.protocol !== "vite-hmr"
            ).pop();
            window.__sent = [];
            const send = s.send.bind(s);
            s.send = (d) => { window.__sent.push(d); return drop ? undefined : send(d); };
        }""",
        drop,
    )


def _interacts(page):
    frames = [json.loads(d) for d in page.evaluate("() => window.__sent")]
    return [f for f in frames if f.get("type") == "interact"]


def test_enter_adds_newline_on_phone(app, phone_page):
    box = _scene(app, phone_page)
    _hook_sends(phone_page)
    box.click()
    phone_page.keyboard.type("line one")
    phone_page.keyboard.press("Enter")
    phone_page.keyboard.type("line two")
    assert "\n" in box.input_value()
    assert box.input_value() == "line one\nline two"
    assert _interacts(phone_page) == []
    assert box.get_attribute("enterkeyhint") == "enter"


def test_send_button_sends(app, phone_page):
    box = _scene(app, phone_page)
    _hook_sends(phone_page)
    box.fill("I wave.")
    phone_page.locator(".scene-message-input-root .v-input__append button").tap()
    phone_page.wait_for_function("() => window.__sent.length > 0", timeout=TIMEOUT_MS)
    assert [f["text"] for f in _interacts(phone_page)] == ["I wave."]
    # the backend takes the text (processing_input): then the input is empty
    inject_frontend_message(phone_page, {"type": "processing_input"})
    expect(box).to_have_value("", timeout=TIMEOUT_MS)


def test_draft_survives_unacknowledged_send(app, phone_page):
    box = _scene(app, phone_page)
    _hook_sends(phone_page, drop=True)
    box.fill("The door creaks open")
    phone_page.wait_for_timeout(600)
    phone_page.locator(".scene-message-input-root .v-input__append button").tap()
    phone_page.wait_for_function("() => window.__sent.length > 0", timeout=TIMEOUT_MS)
    # no acknowledgement came: the text is still there, and saved
    expect(box).to_have_value("The door creaks open")
    phone_page.wait_for_timeout(600)
    phone_page.reload()
    from e2e.seed import dismiss_onboarding

    dismiss_onboarding(phone_page)
    expect(_box(phone_page)).to_have_value("The door creaks open", timeout=TIMEOUT_MS)


def test_act_as_menu(app, phone_page):
    _scene(app, phone_page)
    label = phone_page.get_by_test_id("act-as")
    label.tap()
    menu = phone_page.locator(".v-overlay--active .v-list")
    expect(menu.get_by_text("Narrator")).to_be_visible()
    expect(menu.get_by_text("Ilsa")).to_be_visible()
    menu.get_by_text("Narrator").tap()
    expect(phone_page.get_by_test_id("act-as")).to_contain_text("Narrator")


def test_message_menu_has_edit_and_delete(app, phone_page):
    _scene(app, phone_page, narration="The rain falls.")
    phone_page.get_by_text("The rain falls.").first.wait_for(timeout=TIMEOUT_MS)
    # the hover toolbar and the close x are not rendered on touch
    assert phone_page.locator(".message-close-button").count() == 0
    phone_page.get_by_test_id("message-actions").first.tap()
    menu = phone_page.locator(".v-overlay--active .v-list")
    expect(menu.get_by_text("Edit", exact=True)).to_be_visible()
    expect(menu.get_by_text("Delete", exact=True)).to_be_visible()
    phone_page.wait_for_timeout(500)  # the menu scales in
    for row in menu.locator(".v-list-item").all():
        assert row.bounding_box()["height"] >= 40
    # Delete asks first
    menu.get_by_text("Delete", exact=True).tap()
    expect(phone_page.get_by_text("Delete this message?")).to_be_visible()


def test_edit_from_menu(app, phone_page):
    _scene(app, phone_page, narration="The rain falls.")
    phone_page.get_by_text("The rain falls.").first.wait_for(timeout=TIMEOUT_MS)
    phone_page.get_by_test_id("message-actions").first.tap()
    phone_page.locator(".v-overlay--active .v-list").get_by_text(
        "Edit", exact=True
    ).tap()
    editor = phone_page.locator(".narrator-editor textarea.v-field__input:not(.v-textarea__sizer)")
    expect(editor).to_be_visible()
    phone_page.wait_for_timeout(500)
    expect(editor).to_be_visible()
    expect(editor).to_have_value("The rain falls.")


def test_placeholder_mentions_both_prefixes(app, phone_page):
    box = _scene(app, phone_page)
    box.focus()
    hint = phone_page.locator(".scene-message-input-root .v-messages")
    expect(hint).to_contain_text("@")
    expect(hint).to_contain_text("writes out an action")
    expect(hint).to_contain_text("~")
    expect(hint).to_contain_text("directs the character's turn")


def test_desktop_enter_still_sends(app, page):
    box = _scene(app, page)
    _hook_sends(page)
    box.click()
    page.keyboard.type("I wave.")
    page.keyboard.press("Enter")
    page.wait_for_function("() => window.__sent.length > 0", timeout=TIMEOUT_MS)
    assert [f["text"] for f in _interacts(page)] == ["I wave."]
