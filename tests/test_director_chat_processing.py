"""The director chat reports whether a generation task is still running,
so a tab that reattaches mid-generation can show it."""

import asyncio
from types import SimpleNamespace

import pytest

from talemate.agents.director.chat import websocket_handler as handler_module
from talemate.agents.director.chat.websocket_handler import (
    DirectorChatWebsocketMixin,
)


class _Handler:
    def __init__(self):
        self.messages = []

    def queue_put(self, data):
        self.messages.append(data)


class _Director:
    def __init__(self, gate: asyncio.Event, outcome: str = "ok"):
        self.gate = gate
        self.outcome = outcome
        self.chat = SimpleNamespace(
            id="c1",
            messages=[],
            mode="normal",
            confirm_write_actions=True,
            title="t",
            plan_id=None,
        )

    def chat_get(self, chat_id):
        return self.chat

    async def chat_send(self, chat_id, message, **kwargs):
        await self.gate.wait()
        if self.outcome == "raise":
            raise RuntimeError("boom")


class _Plugin(DirectorChatWebsocketMixin):
    def __init__(self, director):
        self._director = director
        self.websocket_handler = _Handler()

    @property
    def director(self):
        return self._director


async def _settle():
    for _ in range(5):
        await asyncio.sleep(0)


@pytest.mark.parametrize("outcome", ["ok", "raise", "cancel"])
async def test_chat_history_reports_processing_while_task_runs(outcome, monkeypatch):
    tasks = []
    real = handler_module.create_task_with_chat_context

    def recording(*args, **kwargs):
        tasks.append(real(*args, **kwargs))
        return tasks[-1]

    monkeypatch.setattr(handler_module, "create_task_with_chat_context", recording)
    gate = asyncio.Event()
    director = _Director(gate, outcome)
    plugin = _Plugin(director)
    chat = director.chat

    assert plugin._chat_history_payload(chat)["processing"] is False

    await plugin.handle_chat_send({"chat_id": "c1", "message": "hi"})
    await _settle()
    assert plugin._chat_history_payload(chat)["processing"] is True

    if outcome == "cancel":
        tasks[0].cancel()
    gate.set()
    await _settle()
    assert plugin._chat_history_payload(chat)["processing"] is False


class _DetachedHandler:
    """The session's handler while no tab is attached: it only records
    (`WebsocketHandler.queue_put` with `frontend_attached = False`)."""

    def __init__(self):
        from talemate.server.session import SessionMemory

        self.memory = SessionMemory()
        self.frontend_attached = False
        self.out_queue = asyncio.Queue()
        self.messages = []

    def queue_put(self, data, record=True):
        from talemate.server.websocket_server import WebsocketHandler

        WebsocketHandler.queue_put(self, data, record=record)


async def test_reply_that_finishes_while_no_tab_is_attached_is_in_the_history(
    monkeypatch,
):
    """Review focus 3: the director's reply generates on after the phone's
    socket dropped; the tab that attaches later refetches the chat (resync
    `scene.loaded`) and gets the finished reply, no longer processing."""
    gate = asyncio.Event()
    director = _Director(gate)
    chat = director.chat
    reply = {"source": "director", "message": "Done while you were away."}

    async def chat_send(chat_id, message, **kwargs):
        chat.messages.append({"source": "user", "message": message})
        await gate.wait()
        chat.messages.append(reply)

    director.chat_send = chat_send
    director.chat_history = lambda chat_id: list(chat.messages)
    plugin = _Plugin(director)
    plugin.websocket_handler = _DetachedHandler()

    await plugin.handle_chat_send({"chat_id": "c1", "message": "hi"})
    await _settle()
    # the tab is gone: nothing reaches the queue while the reply generates
    gate.set()
    await _settle()
    assert plugin.websocket_handler.out_queue.empty()

    # a tab attaches and asks for the chat's history
    plugin.websocket_handler = _Handler()
    await plugin.handle_chat_history({"chat_id": "c1"})

    (payload,) = [
        m
        for m in plugin.websocket_handler.messages
        if m.get("action") == "chat_history"
    ]
    assert payload["messages"][-1] == reply
    assert payload["processing"] is False
