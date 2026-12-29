"""Scene input and message actions on touch: Enter is a newline, act-as and
message actions are menus, a draft is kept until the backend takes the text."""

import json
import re

from playwright.sync_api import expect

from e2e.seed import (
    dismiss_onboarding,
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
    # Delete asks once: the app's own confirmation, not a second one in the menu
    menu.get_by_text("Delete", exact=True).tap()
    dialog = phone_page.locator(".v-dialog")
    expect(dialog.get_by_role("button", name="Delete")).to_be_visible(timeout=TIMEOUT_MS)
    # (no second confirmation inside the menu)
    expect(phone_page.locator(".message-actions-list")).to_have_count(0)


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


SEND_BUTTON = ".scene-message-input-root .v-input__append button"


def _send_and_get_input_id(page, box, text):
    # the frame never reaches the backend: no real acknowledgement
    _hook_sends(page, drop=True)
    box.fill(text)
    page.wait_for_timeout(600)
    page.locator(SEND_BUTTON).tap()
    page.wait_for_function("() => window.__sent.length > 0", timeout=TIMEOUT_MS)
    (frame,) = _interacts(page)
    assert frame["input_id"]
    return frame["input_id"]


def _draft_saved(page):
    return page.evaluate(
        "() => Object.entries(localStorage).filter(([k]) => k.includes('draft'))"
        ".map(([k, v]) => v)"
    )


def test_replayed_ack_clears_the_text_after_a_lost_socket(app, phone_page):
    # the backend took the text, but the socket died before its
    # processing_input reached the page; after the reconnect the backend
    # replays that ack (flagged resync) ahead of the next prompt
    box = _scene(app, phone_page)
    input_id = _send_and_get_input_id(phone_page, box, "The door creaks open")
    expect(box).to_have_value("The door creaks open")
    inject_frontend_message(
        phone_page,
        {"type": "processing_input", "input_id": input_id, "resync": True},
    )
    inject_frontend_message(
        phone_page,
        {
            "type": "request_input",
            "message": None,
            "character": "Hero",
            "data": {"reason": "talk"},
            "reason": "talk",
            "resync": True,
        },
    )
    expect(box).to_have_value("", timeout=TIMEOUT_MS)
    expect(box).to_be_enabled()
    phone_page.wait_for_timeout(600)
    assert "The door creaks open" not in _draft_saved(phone_page)


def test_a_tools_ack_does_not_clear_the_text(app, phone_page):
    box = _scene(app, phone_page)
    input_id = _send_and_get_input_id(phone_page, box, "Not processed yet")
    # a tool's interact: no input_id; and another page's id
    inject_frontend_message(phone_page, {"type": "processing_input"})
    inject_frontend_message(
        phone_page, {"type": "processing_input", "input_id": input_id + "-x"}
    )
    phone_page.wait_for_timeout(500)
    expect(box).to_have_value("Not processed yet")
    inject_frontend_message(
        phone_page, {"type": "processing_input", "input_id": input_id}
    )
    expect(box).to_have_value("", timeout=TIMEOUT_MS)


def test_send_without_an_open_socket_says_so_and_keeps_the_text(app, phone_page):
    box = _scene(app, phone_page)
    box.fill("Still here")
    phone_page.wait_for_timeout(600)
    phone_page.evaluate(
        """() => {
            const s = (window.__e2eSockets || []).filter(
                (x) => x.readyState === WebSocket.OPEN && x.protocol !== "vite-hmr"
            ).pop();
            window.__socketsBefore = window.__e2eSockets.length;
            Object.defineProperty(s, "readyState", { get: () => WebSocket.CLOSED });
        }"""
    )
    phone_page.locator(SEND_BUTTON).tap()
    expect(phone_page.get_by_text("Not connected", exact=False)).to_be_visible(
        timeout=5_000
    )
    expect(box).to_have_value("Still here")


def test_retrying_a_failed_send_adds_one_history_entry(app, phone_page):
    box = _scene(app, phone_page)
    box.fill("Same words")
    phone_page.wait_for_timeout(600)
    phone_page.evaluate(
        """() => {
            const s = (window.__e2eSockets || []).filter(
                (x) => x.readyState === WebSocket.OPEN && x.protocol !== "vite-hmr"
            ).pop();
            Object.defineProperty(s, "readyState", { get: () => WebSocket.CLOSED });
        }"""
    )
    for _ in range(2):
        phone_page.locator(SEND_BUTTON).tap()
        expect(phone_page.get_by_text("Not connected", exact=False)).to_be_visible(
            timeout=5_000
        )
    history = phone_page.evaluate(
        """() => {
            let c = document.querySelector('.scene-message-input-root').__vueParentComponent;
            while (c && c.type.name !== 'SceneMessageInput') c = c.parent;
            return c.proxy.inputHistory;
        }"""
    )
    assert history == ["Same words"], history


def _edit_frames(page):
    frames = [json.loads(d) for d in page.evaluate("() => window.__sent")]
    return [f for f in frames if f.get("action") == "edit"]


def test_edit_on_touch_enter_is_newline_and_save_submits(app, phone_page):
    _scene(app, phone_page, narration="The rain falls.")
    phone_page.get_by_text("The rain falls.").first.wait_for(timeout=TIMEOUT_MS)
    _hook_sends(phone_page)
    phone_page.get_by_test_id("message-actions").first.tap()
    phone_page.locator(".v-overlay--active .v-list").get_by_text(
        "Edit", exact=True
    ).tap()
    editor = phone_page.locator(
        ".narrator-editor textarea.v-field__input:not(.v-textarea__sizer)"
    )
    expect(editor).to_be_visible()
    phone_page.wait_for_timeout(500)
    editor.click()
    phone_page.keyboard.press("Control+End")
    phone_page.keyboard.press("Enter")
    phone_page.keyboard.type("Thunder.")
    assert editor.input_value() == "The rain falls.\nThunder."
    assert _edit_frames(phone_page) == []
    expect(phone_page.get_by_text("Press `enter` to submit")).to_have_count(0)
    save = phone_page.get_by_test_id("edit-save")
    expect(save).to_be_visible()
    assert save.bounding_box()["height"] >= 40
    save.tap()
    phone_page.wait_for_function(
        "() => window.__sent.some((d) => d.includes('\"edit\"'))",
        timeout=TIMEOUT_MS,
    )
    assert _edit_frames(phone_page)[0]["text"] == "The rain falls.\nThunder."


def test_reinforcement_menu_offers_edit(app, phone_page):
    _scene(app, phone_page)
    # the scene's own history and drawers settle first; they replace the rows
    phone_page.wait_for_timeout(3_000)
    inject_frontend_message(
        phone_page,
        {
            "type": "reinforcement",
            "id": 9300,
            "message": "She is wary.",
            "question": "How does she feel?",
            "character": "Ilsa",
            "flags": 0,
        },
    )
    row = phone_page.locator(".reinforcement-row")
    row.wait_for(state="visible", timeout=TIMEOUT_MS)
    # a drawer closing behind the injected row must be gone before tapping
    expect(phone_page.locator(".v-navigation-drawer__scrim")).to_have_count(
        0, timeout=10_000
    )
    row.get_by_test_id("message-actions").tap()
    menu = phone_page.locator(".v-overlay--active .v-list")
    expect(menu.get_by_text("Delete", exact=True)).to_be_visible()
    menu.get_by_text("Edit", exact=True).tap()
    editor = row.locator("textarea.v-field__input:not(.v-textarea__sizer)")
    expect(editor).to_be_visible(timeout=5_000)
    phone_page.wait_for_timeout(500)
    expect(editor).to_have_value("She is wary.")
    expect(row.get_by_test_id("edit-save")).to_be_visible()


def test_ack_replayed_after_a_reload_clears_the_text(app, phone_page):
    # sent, the ack never reached the page, the page was reloaded: the text
    # comes back from the draft, but the replayed ack still says it was taken
    box = _scene(app, phone_page)
    input_id = _send_and_get_input_id(phone_page, box, "The door creaks open")
    phone_page.wait_for_timeout(600)
    phone_page.reload()
    dismiss_onboarding(phone_page)
    expect(_box(phone_page)).to_have_value("The door creaks open", timeout=TIMEOUT_MS)
    phone_page.wait_for_timeout(1_000)
    inject_frontend_message(
        phone_page,
        {"type": "processing_input", "input_id": input_id, "resync": True},
    )
    expect(_box(phone_page)).to_have_value("", timeout=TIMEOUT_MS)
    phone_page.wait_for_timeout(600)
    assert _draft_saved(phone_page) == []
    # and another reload does not bring it back
    phone_page.reload()
    dismiss_onboarding(phone_page)
    phone_page.wait_for_timeout(2_000)
    expect(_box(phone_page)).to_have_value("")


def test_story_tap_targets_are_40px(app, phone_page):
    _scene(app, phone_page, narration="The rain keeps falling.")
    phone_page.wait_for_timeout(500)
    bad = phone_page.evaluate(
        """() => {
            const bad = [];
            const sel = 'button, [role=button], [role=tab], .v-chip--link';
            for (const el of document.querySelectorAll('.scene-message-input-root ' + sel.split(', ').join(', .scene-message-input-root '))) {
                const r = el.getBoundingClientRect();
                if (!r.width || !r.height) continue;
                if (r.height < 39.5 || r.width < 39.5)
                    bad.push((el.innerText || el.className).trim().slice(0, 40)
                        + ' ' + Math.round(r.width) + 'x' + Math.round(r.height));
            }
            return bad;
        }"""
    )
    assert bad == [], bad
    assert phone_page.get_by_test_id("act-as").bounding_box()["height"] >= 40


def _dialog_titled(page, title):
    return page.locator(".v-overlay--active .v-card", has_text=title)


def test_regenerate_with_direction_without_a_keyboard(app, phone_page):
    page = phone_page
    _scene(app, page, narration="The rain keeps falling.")
    more = page.get_by_test_id("regenerate-more")
    expect(more).to_be_visible()
    assert more.bounding_box()["height"] >= 40
    inject_frontend_message(
        page,
        {
            "type": "scene_status",
            "name": TITLE,
            "status": "ok",
            "data": {
                "can_regenerate": True,
                "can_auto_save": True,
                "auto_save": False,
                "auto_progress": False,
                "characters": [],
            },
        },
    )
    expect(more).to_be_enabled(timeout=TIMEOUT_MS)
    more.tap()
    page.wait_for_timeout(600)  # the menu finishes opening
    for key in ("direction", "rewrite", "nuke-direction", "nuke-rewrite"):
        expect(page.get_by_test_id(f"regenerate-{key}")).to_be_visible()
    page.get_by_test_id("regenerate-direction").tap()
    expect(_dialog_titled(page, "Directed regenerate")).to_be_visible(timeout=10_000)


def test_narrator_menu_progress_with_instructions(app, phone_page):
    page = phone_page
    _scene(app, page)
    page.get_by_role("button", name="Narrator actions").tap()
    variant = page.get_by_role("button", name="Progress Story with instructions")
    expect(variant).to_be_visible()
    page.wait_for_timeout(600)  # the menu finishes opening
    assert variant.bounding_box()["height"] >= 40
    variant.tap()
    expect(_dialog_titled(page, "Narrator Prompt")).to_be_visible(timeout=10_000)


def test_desktop_has_no_touch_variant_buttons(app, page):
    page.set_viewport_size({"width": 1400, "height": 900})
    _scene(app, page)
    page.get_by_role("button", name="Narrator actions").click()
    expect(page.get_by_text("Progress Story")).to_be_visible()
    assert page.get_by_test_id("touch-variant").count() == 0
    assert page.get_by_test_id("regenerate-more").count() == 0


EARLIER = " ".join(
    f"Sentence {n} of a long earlier passage the player goes back to fix."
    for n in range(1, 25)
)


def test_editing_an_earlier_message_with_the_keyboard_open(app, phone_page):
    # the keyboard shrinks the page (interactive-widget=resizes-content); the
    # pinned controls step aside while a message is edited, so the text being
    # edited isn't hidden behind them
    page = phone_page
    _scene(app, page, narration=EARLIER)
    for n in range(3):
        inject_frontend_message(
            page,
            {"type": "narrator", "id": 9100 + n, "message": f"Later message {n}. " * 12},
        )
    page.get_by_text("Later message 2.").first.wait_for(timeout=TIMEOUT_MS)
    controls = page.locator(".scene-controls")
    expect(controls).to_be_visible()

    page.get_by_test_id("message-actions").first.tap()
    page.locator(".v-overlay--active .v-list").get_by_text("Edit", exact=True).tap()
    editor = page.locator(
        ".narrator-editor textarea.v-field__input:not(.v-textarea__sizer)"
    )
    expect(editor).to_be_focused()
    page.set_viewport_size({"width": 412, "height": 915 - 340})
    page.wait_for_timeout(500)

    expect(controls).to_be_hidden()
    scroller = page.locator(".scene-scroller").bounding_box()
    assert scroller["height"] >= 400, scroller

    # Save, below the editor, is still reachable and works; the controls
    # come back after it
    _hook_sends(page)
    save = page.get_by_test_id("edit-save")
    save.scroll_into_view_if_needed()
    save.tap()
    page.wait_for_function(
        "() => window.__sent.some((d) => d.includes('\"edit\"'))",
        timeout=TIMEOUT_MS,
    )
    expect(controls).to_be_visible()


INPUT_BOX = ".scene-message-input-root textarea.v-field__input:not(.v-textarea__sizer)"


def test_long_prompt_scrolls_inside_the_box(app, phone_page):
    # a long prompt scrolls inside its box instead of growing the pinned
    # controls past the screen, where a swipe moved the hidden story and a
    # tap to place the caret threw the view to the bottom
    page = phone_page
    _scene(app, page, narration="The rain falls. " * 30)
    box = page.locator(INPUT_BOX).first
    box.tap()
    page.keyboard.type("\n".join(f"Prompt line {n} of the plan." for n in range(1, 41)))
    page.set_viewport_size({"width": 412, "height": 915 - 340})
    page.wait_for_timeout(500)
    # where the story sits while you write: at its end
    page.evaluate(
        "() => { const s = document.querySelector('.scene-scroller');"
        " s.scrollTop = s.scrollHeight; }"
    )
    page.wait_for_timeout(300)

    scroller = page.locator(".scene-scroller").bounding_box()
    controls = page.locator(".scene-controls").bounding_box()
    assert controls["y"] >= scroller["y"], (controls, scroller)
    assert controls["y"] + controls["height"] <= scroller["y"] + scroller["height"] + 1
    assert box.evaluate("(t) => t.scrollHeight > t.clientHeight")

    # scrolling over the text scrolls the prompt itself (headless Chromium
    # drops synthetic touch scrolls, so the gesture is a mouse one; the
    # target that scrolls is the same)
    before = box.evaluate("(t) => t.scrollTop")
    area = box.bounding_box()
    cdp = page.context.new_cdp_session(page)
    cdp.send(
        "Input.synthesizeScrollGesture",
        {
            "x": area["x"] + area["width"] / 2,
            "y": area["y"] + 20,
            "yDistance": 120,
            "speed": 800,
            "gestureSourceType": "mouse",
        },
    )
    page.wait_for_timeout(400)
    assert box.evaluate("(t) => t.scrollTop") < before

    # placing the caret where you tap leaves the box where it is
    area = box.bounding_box()
    page.touchscreen.tap(area["x"] + 60, area["y"] + 30)
    page.wait_for_timeout(500)
    assert abs(box.bounding_box()["y"] - area["y"]) <= 2
    assert 0 < box.evaluate("(t) => t.selectionStart") < len(box.input_value())
