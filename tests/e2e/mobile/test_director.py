"""Director console on a phone: pinned chat input, wrapping toolbar, big buttons."""

import re

from playwright.sync_api import expect

from e2e.seed import (
    inject_frontend_message,
    open_scene,
    seed_scene_without_world,
)

TITLE = "e2e-director"
TIMEOUT_MS = 30_000
ACTIVE = re.compile(r"v-navigation-drawer--active")
LONG_TASK = (
    "Rewrite the harbour chapter so that the smuggler's confession comes "
    "before the storm, then carry the consequences through every later scene "
    "that mentions the lighthouse keeper"
)

_CHAT_ID_JS = """() => {
    const root = document.querySelector('.chats-root');
    let c = root && root.__vueParentComponent;
    while (c && c.type.name !== 'DirectorConsoleChats') c = c.parent;
    return c ? c.proxy.activeChatId : null;
}"""


def _scene(app, page):
    open_scene(page, seed_scene_without_world(app.root, project=TITLE))
    clients = page.get_by_test_id("drawer-clients")
    close = clients.get_by_test_id("drawer-close")
    if close.count():
        expect(clients).to_have_class(ACTIVE, timeout=TIMEOUT_MS)
        close.click()
        expect(clients).not_to_have_class(ACTIVE, timeout=10_000)


def _open_director(app, page):
    _scene(app, page)
    page.get_by_test_id("bottom-nav-director").click()
    drawer = page.get_by_test_id("drawer-director")
    expect(drawer).to_have_class(ACTIVE, timeout=10_000)
    # the chat the app creates for a scene without one
    page.wait_for_function(f"!!({_CHAT_ID_JS})()", timeout=TIMEOUT_MS)
    return drawer, page.evaluate(_CHAT_ID_JS)


def _history(page, chat_id, messages, plan=None):
    inject_frontend_message(
        page,
        {
            "type": "director",
            "action": "chat_history",
            "chat_id": chat_id,
            "messages": messages,
            "mode": "normal",
            "confirm_write_actions": True,
            "title": "Chat",
            "plan": plan,
            "processing": False,
            "token_total": 1234,
        },
    )


def _messages(n):
    return [
        {
            "id": f"m{i}",
            "source": "user" if i % 2 else "director",
            "type": "text",
            "message": f"Message number {i}: the director considers the scene.",
        }
        for i in range(n)
    ]


def test_chat_input_pinned(app, phone_page):
    page = phone_page
    drawer, chat_id = _open_director(app, page)
    _history(page, chat_id, _messages(30))
    expect(drawer.get_by_text("Message number 29")).to_be_attached(timeout=TIMEOUT_MS)
    textarea = drawer.locator(".chats-root textarea").first
    nav_top = page.get_by_test_id("bottom-nav").bounding_box()["y"]
    box = textarea.bounding_box()
    assert box["y"] >= 0 and box["y"] + box["height"] <= nav_top + 1, (box, nav_top)
    info = page.evaluate(
        """() => {
            const d = document.querySelector('[data-testid=drawer-director] .v-navigation-drawer__content');
            const m = document.querySelector('.chats-root .message-container');
            return {
                drawerScroll: d.scrollHeight - d.clientHeight,
                listScroll: m.scrollHeight - m.clientHeight,
                page: document.documentElement.scrollHeight - innerHeight,
            };
        }"""
    )
    assert info["drawerScroll"] <= 1, info
    assert info["listScroll"] > 100, info
    assert info["page"] <= 1, info


def test_toolbar_fits(app, phone_page):
    page = phone_page
    drawer, chat_id = _open_director(app, page)
    _history(page, chat_id, _messages(2))
    expect(drawer.get_by_text("Confirm On")).to_be_visible(timeout=TIMEOUT_MS)
    _mark_ready(page)  # the chips are disabled (not tap targets) until then
    over = page.evaluate(
        """() => {
            const d = document.querySelector('[data-testid=drawer-director]').getBoundingClientRect();
            const bad = [];
            for (const tb of document.querySelectorAll('.chats-root .v-toolbar')) {
                for (const el of tb.querySelectorAll('*')) {
                    const r = el.getBoundingClientRect();
                    if (r.width && r.right > d.right + 0.5) bad.push(el.className + ' ' + r.right);
                }
            }
            return bad;
        }"""
    )
    assert over == []
    # the cheat sheet and the token budget are one tap away
    drawer.get_by_test_id("director-chat-info").click()
    expect(page.get_by_text("Chat with the director about the story")).to_be_visible()
    expect(page.get_by_text("Tokens / Scene Context Max.")).to_be_visible()
    chip = drawer.locator(".chats-root .v-chip", has_text="Actions")
    expect(chip).not_to_have_class(re.compile("v-chip--disabled"), timeout=10_000)
    assert chip.bounding_box()["height"] >= 40, chip.bounding_box()


def test_confirm_buttons_big(app, phone_page):
    page = phone_page
    drawer, chat_id = _open_director(app, page)
    _history(page, chat_id, _messages(2))
    inject_frontend_message(
        page,
        {
            "type": "request_action_confirmation",
            "data": {
                "chat_id": chat_id,
                "id": "c1",
                "name": "set_scene_intro",
                "description": "Change the intro",
                "timer": 180,
            },
        },
    )
    confirm = drawer.get_by_role("button", name="Confirm", exact=True)
    reject = drawer.get_by_role("button", name="Reject and abort")
    expect(confirm).to_be_visible(timeout=TIMEOUT_MS)
    a, b = confirm.bounding_box(), reject.bounding_box()
    assert a["height"] >= 40 and b["height"] >= 40, (a, b)
    # stacked, full width
    assert b["y"] > a["y"] + a["height"] - 1
    assert abs(a["width"] - b["width"]) < 2 and a["width"] > 250


def test_plan_task_wraps(app, phone_page):
    page = phone_page
    drawer, chat_id = _open_director(app, page)
    plan = {
        "id": "p1",
        "status": "executing",
        "tasks": [{"id": "t1", "description": LONG_TASK, "status": "pending"}],
    }
    _history(page, chat_id, _messages(2), plan=plan)
    task = drawer.locator(".task-description").first
    expect(task).to_be_visible(timeout=TIMEOUT_MS)
    info = task.evaluate(
        """(el) => {
            const cs = getComputedStyle(el);
            return {
                ws: cs.whiteSpace, over: el.scrollWidth - el.clientWidth,
                clipped: el.scrollHeight - el.clientHeight, h: el.clientHeight,
                line: parseFloat(cs.lineHeight) || 16,
            };
        }"""
    )
    assert info["ws"] != "nowrap" and info["over"] <= 1 and info["clipped"] <= 1, info
    assert info["h"] > info["line"] * 1.5, info


def test_tabs_have_labels(app, phone_page):
    page = phone_page
    drawer, _ = _open_director(app, page)
    for name in ("Direction", "Chat", "Actions", "Calls"):
        tab = drawer.get_by_role("tab", name=name)
        expect(tab).to_be_visible()
        assert tab.bounding_box()["height"] >= 40
    # icon above the label
    assert drawer.get_by_role("tab").first.evaluate(
        "el => getComputedStyle(el).flexDirection"
    ) == "column"


def _mark_ready(page):
    """The app disables chat actions until a client is configured (none is in
    an e2e run): mark the app ready, as a configured one would be."""
    page.evaluate(
        """() => {
            let c = document.querySelector('[data-testid=drawer-director]').__vueParentComponent;
            while (c && !('ready' in (c.proxy.$data || {}))) c = c.parent;
            c.proxy.ready = true;
        }"""
    )


def _hook_sends(page):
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


def _sent(page, action):
    import json

    frames = [json.loads(d) for d in page.evaluate("() => window.__sent")]
    return [f for f in frames if f.get("action") == action]


def test_enter_is_newline_and_send_sends(app, phone_page):
    page = phone_page
    drawer, chat_id = _open_director(app, page)
    _history(page, chat_id, _messages(2))
    box = drawer.locator(".chats-root textarea").first
    _mark_ready(page)
    expect(box).to_be_enabled(timeout=TIMEOUT_MS)
    _hook_sends(page)
    box.click()
    page.keyboard.type("first")
    page.keyboard.press("Enter")
    page.keyboard.type("second")
    assert box.input_value() == "first\nsecond"
    assert _sent(page, "chat_send") == []
    drawer.get_by_role("button", name="Send").click()
    assert len(_sent(page, "chat_send")) == 1


def test_message_menu_delete_and_regenerate(app, phone_page):
    page = phone_page
    drawer, chat_id = _open_director(app, page)
    _history(page, chat_id, _messages(4))
    expect(drawer.get_by_text("Message number 3")).to_be_visible(timeout=TIMEOUT_MS)
    _mark_ready(page)
    _hook_sends(page)
    menus = drawer.get_by_test_id("message-actions")
    # the last message is a user one (odd index): delete only
    menus.last.click()
    page.get_by_test_id("message-action-delete").click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_be_visible()
    assert _sent(page, "chat_remove_message") == []
    dialog.get_by_role("button", name="Delete").click()
    sent = _sent(page, "chat_remove_message")
    assert len(sent) == 1 and sent[0]["message_id"] == "m3", sent
    # a director message last: regenerate is offered
    _history(page, chat_id, _messages(3))
    expect(drawer.get_by_text("Message number 2")).to_be_visible(timeout=TIMEOUT_MS)
    menus.last.click()
    page.get_by_test_id("message-action-regenerate").click()
    page.wait_for_function("() => window.__sent.some(d => d.includes('chat_regenerate'))")
    assert len(_sent(page, "chat_regenerate")) == 1


def test_scene_type_label_does_not_overlap(app, phone_page):
    page = phone_page
    drawer, _ = _open_director(app, page)
    drawer.get_by_role("tab", name="Direction").click()
    field = drawer.locator(".v-select").first
    expect(field).to_be_visible(timeout=TIMEOUT_MS)
    expect(field.locator(".v-select__selection")).to_be_visible(timeout=TIMEOUT_MS)
    # the glyph boxes of the label and of the chosen value, not their padding
    info = field.evaluate(
        """(el) => {
            const box = (n) => {
                const r = document.createRange();
                r.selectNodeContents(n);
                return r.getBoundingClientRect();
            };
            const label = el.querySelector('.v-field-label--floating');
            const value = el.querySelector('.v-select__selection-text');
            return { label: box(label), value: box(value) };
        }"""
    )
    assert info["label"]["bottom"] <= info["value"]["top"] + 0.5, info
    assert info["value"]["top"] - info["label"]["bottom"] >= 2, info


_SMALL_TARGETS_JS = """(root) => {
    const bad = [];
    const sel = 'button, [role=button], [role=tab], .v-chip--link';
    for (const el of root.querySelectorAll(sel)) {
        const r = el.getBoundingClientRect();
        const cs = getComputedStyle(el);
        if (!r.width || !r.height || cs.visibility === 'hidden') continue;
        if (r.bottom < 0 || r.top > innerHeight) continue;
        if (r.height < 39.5 || r.width < 39.5) {
            bad.push((el.innerText || el.getAttribute('aria-label') || el.className)
                .trim().slice(0, 40) + ' ' + Math.round(r.width) + 'x' + Math.round(r.height));
        }
    }
    return bad;
}"""


def test_director_tap_targets_are_40px(app, phone_page):
    page = phone_page
    drawer, chat_id = _open_director(app, page)
    _history(page, chat_id, _messages(4))
    expect(drawer.get_by_text("Message number 3")).to_be_visible(timeout=TIMEOUT_MS)
    _mark_ready(page)
    for tab in ("Direction", "Chat", "Actions", "Calls"):
        drawer.get_by_role("tab", name=tab).click()
        page.wait_for_timeout(400)
        bad = drawer.evaluate(_SMALL_TARGETS_JS)
        assert bad == [], (tab, bad)
    drawer.get_by_role("tab", name="Chat").click()
    send = drawer.get_by_role("button", name="Send")
    assert send.bounding_box()["height"] >= 40


def test_chat_send_without_an_open_socket_keeps_the_text(app, phone_page):
    page = phone_page
    drawer, chat_id = _open_director(app, page)
    _history(page, chat_id, _messages(2))
    box = drawer.locator(".chats-root textarea").first
    _mark_ready(page)
    expect(box).to_be_enabled(timeout=TIMEOUT_MS)
    box.fill("A long instruction I must not lose")
    page.evaluate(
        """() => {
            const s = (window.__e2eSockets || []).filter(
                (x) => x.readyState === WebSocket.OPEN && x.protocol !== "vite-hmr"
            ).pop();
            Object.defineProperty(s, "readyState", { get: () => WebSocket.CLOSED });
        }"""
    )
    drawer.get_by_role("button", name="Send").click()
    expect(page.get_by_text("Not connected", exact=False)).to_be_visible(timeout=10_000)
    expect(page.get_by_text("your text is kept", exact=False)).to_be_visible()
    expect(box).to_have_value("A long instruction I must not lose")
    # no optimistic bubble for a message that never went out
    expect(drawer.get_by_text("A long instruction I must not lose")).to_have_count(0)
