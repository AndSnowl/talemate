"""Director suggestions and UX choices wrap instead of being cut off."""

import json
import re

from playwright.sync_api import expect

from e2e.seed import (
    inject_frontend_message,
    open_scene,
    seed_scene_without_world,
)

TITLE = "e2e-suggestions"
TIMEOUT_MS = 30_000
ACTIVE = re.compile(r"v-navigation-drawer--active")
CHOICES = [
    f"Choice {n}: she leans across the weathered table, lowers her voice to a "
    "whisper and asks the stranger, one careful word at a time, who sent him "
    "and what he truly wants from the village."
    for n in range(3)
]


def _scene(app, page):
    open_scene(page, seed_scene_without_world(app.root, project=TITLE))
    # a run without an AI client opens the Clients drawer once; on a phone
    # it covers the story (desktop has no close button: it is a side panel)
    clients = page.get_by_test_id("drawer-clients")
    close = clients.get_by_test_id("drawer-close")
    if close.count():
        expect(clients).to_have_class(ACTIVE, timeout=TIMEOUT_MS)
        close.click()
        expect(clients).not_to_have_class(ACTIVE, timeout=10_000)


def _suggest(page, choices, msg_id=9100):
    inject_frontend_message(
        page,
        {
            "type": "player_choice",
            "id": msg_id,
            # the backend emits the raw model response as the message
            "message": "\n".join(choices),
            "data": {"choices": choices, "character": "Hero"},
        },
    )
    card = page.locator(".player-choice-message")
    card.wait_for(state="visible", timeout=TIMEOUT_MS)
    return card


def _rows(card):
    return card.locator(".v-list-item")


def _hook_sends(page):
    """Record what the page sends on its backend socket."""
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


def _sent(page):
    """Frames the page sent since the hook, minus unrelated chatter."""
    frames = [json.loads(d) for d in page.evaluate("() => window.__sent")]
    return [f for f in frames if f.get("action") == "select_choice"]


def _title_ok(title):
    return title.evaluate(
        """(el) => {
            const cs = getComputedStyle(el);
            return {
                fits: el.scrollWidth <= el.clientWidth,
                wraps: cs.textOverflow !== "ellipsis" || cs.whiteSpace !== "nowrap",
                nowrap: cs.whiteSpace === "nowrap",
                ellipsis: cs.textOverflow === "ellipsis",
            };
        }"""
    )


def test_suggestions_wrap_on_phone(app, phone_page):
    page = phone_page
    _scene(app, page)
    card = _suggest(page, CHOICES)
    for i, text in enumerate(CHOICES):
        title = _rows(card).nth(i).locator(".v-list-item-title")
        state = _title_ok(title)
        assert state["fits"], (i, state)
        assert not state["nowrap"] and not state["ellipsis"], (i, state)
        assert title.inner_text().strip() == text
        box = title.bounding_box()
        assert box["height"] > 40  # several lines, not one cut-off line


def test_suggestion_buttons_visible(app, phone_page):
    page = phone_page
    _scene(app, page)
    card = _suggest(page, CHOICES)
    for name in ("Regenerate", "Settings"):
        button = card.get_by_role("button", name=name)
        button.scroll_into_view_if_needed()
        box = button.bounding_box()
        assert box is not None, name
        assert box["height"] >= 40, (name, box)
        assert box["x"] >= 0 and box["x"] + box["width"] <= 412, (name, box)
        assert box["y"] >= 0 and box["y"] + box["height"] <= 915, (name, box)
        button.click(trial=True, timeout=5_000)


def test_long_word_suggestion_wraps(app, phone_page):
    page = phone_page
    _scene(app, page)
    card = _suggest(page, ["Say " + "x" * 60, "short"])
    assert card.evaluate("(el) => el.scrollWidth <= el.clientWidth")
    title = _rows(card).first.locator(".v-list-item-title")
    assert _title_ok(title)["fits"]
    box = title.bounding_box()
    assert box["x"] + box["width"] <= 412


def test_ux_choice_wraps(app, phone_page):
    page = phone_page
    _scene(app, page)
    label = "Pick this option: " + "wordy " * 25 + "end"
    inject_frontend_message(
        page,
        {
            "type": "ux",
            "id": "ux-wrap-1",
            "data": {
                "action": "present",
                "element": {
                    "id": "ux-wrap-1",
                    "kind": "choice",
                    "title": "Pick",
                    "blocking": False,
                    "choices": [{"id": "a", "label": label, "value": "a"}],
                },
            },
        },
    )
    row = page.locator(".ux-element-message .v-list-item").first
    row.wait_for(state="visible", timeout=TIMEOUT_MS)
    title = row.locator(".v-list-item-title")
    state = _title_ok(title)
    assert state["fits"] and not state["nowrap"] and not state["ellipsis"], state
    assert title.inner_text().strip() == label.strip()
    assert row.bounding_box()["height"] >= 48


def test_pick_suggestion_sends(app, phone_page):
    page = phone_page
    _scene(app, page)
    card = _suggest(page, CHOICES)
    _hook_sends(page)
    _rows(card).nth(1).tap()
    page.wait_for_function(
        "window.__sent.some((d) => d.includes('select_choice'))", timeout=10_000
    )
    assert _sent(page) == [
        {
            "type": "director",
            "action": "select_choice",
            "choice": CHOICES[1],
            "character": "Hero",
        }
    ]


def test_suggestions_on_desktop(app, page):
    _scene(app, page)
    card = _suggest(page, CHOICES)
    assert card.is_visible()
    _hook_sends(page)
    _rows(card).first.click()
    page.wait_for_function(
        "window.__sent.some((d) => d.includes('select_choice'))", timeout=10_000
    )
    assert _sent(page)[0]["choice"] == CHOICES[0]
