import asyncio
import json

import pytest
import websockets

import talemate.client.base as client_base
import talemate.instance as instance
import talemate.server.api as api
from talemate.server.session import SessionMemory


class StubHandler:
    def __init__(self, socket, out_queue, *args, **kwargs):
        self.socket = socket
        self.out_queue = out_queue
        self.scene = None
        self.memory = SessionMemory()
        self.waiting_for_input = False
        self.resync_calls = 0
        self.disconnect_calls = 0
        self.scenes_tree_requests = 0
        self.resync_messages = []
        self.closed_scene_while = []
        self.resync_images_since = []

    def queue_put(self, data, record=True):
        self.out_queue.put_nowait(data)

    async def resync(self, images_since=None):
        self.resync_calls += 1
        self.resync_images_since.append(images_since)
        for message in self.resync_messages:
            self.queue_put(message)

    async def close_scene(self):
        self.closed_scene_while.append(
            "task running"
            if api.get_session().scene_task is not None
            else "task cleared"
        )

    def disconnect(self):
        self.disconnect_calls += 1

    def request_scenes_tree(self):
        self.scenes_tree_requests += 1


class ScriptedSocket:
    """Yields the given messages from `recv`, then reports a closed connection."""

    def __init__(self, *messages, raw=None, hold_until_sent=0):
        self.messages = [json.dumps(message) for message in messages]
        if raw is not None:
            self.messages.insert(0, raw)
        self.sent = []
        self.closed = False
        # stay open until this many non-ping messages were sent
        self.hold_until_sent = hold_until_sent

    def sent_messages(self):
        return [m for m in self.sent if m.get("type") != "ping"]

    async def recv(self):
        await asyncio.sleep(0)
        if not self.messages:
            while len(self.sent_messages()) < self.hold_until_sent:
                await asyncio.sleep(0.01)
            raise websockets.exceptions.ConnectionClosedOK(None, None)
        return self.messages.pop(0)

    async def send(self, data):
        self.sent.append(json.loads(data))

    async def close(self):
        self.closed = True


def hello(client_id="a", mode="take"):
    return {"type": "session.hello", "client_id": client_id, "mode": mode}


@pytest.fixture(autouse=True)
def stub_backend(monkeypatch):
    async def async_noop(*args, **kwargs):
        pass

    def noop(*args, **kwargs):
        pass

    api.reset_session_for_tests()
    monkeypatch.setattr(api, "WebsocketHandler", StubHandler)
    monkeypatch.setattr(instance, "emit_clients_status", async_noop)
    monkeypatch.setattr(instance, "agent_ready_checks", async_noop)
    monkeypatch.setattr(api, "commit_config", async_noop)
    monkeypatch.setattr(api, "import_initial_node_definitions", noop)
    yield
    api.reset_session_for_tests()


async def run_endpoint(socket):
    await asyncio.wait_for(api.websocket_endpoint(socket), timeout=5)


async def test_drop_does_not_disconnect_handler():
    await run_endpoint(ScriptedSocket(hello("a")))

    session = api.get_session()
    assert session.handler.disconnect_calls == 0
    assert session.owner_id == "a"
    assert session.socket is None


async def test_bare_handshake_never_attaches():
    await run_endpoint(ScriptedSocket())

    session = api.get_session()
    assert session.owner_id is None
    assert session.handler.resync_calls == 0


async def test_legacy_first_message_takes_over_and_is_processed():
    await run_endpoint(ScriptedSocket({"type": "request_scenes_tree"}))

    session = api.get_session()
    assert session.owner_id.startswith("legacy-")
    assert session.handler.scenes_tree_requests == 1


async def test_attach_runs_resync():
    await run_endpoint(ScriptedSocket(hello("a")))

    assert api.get_session().handler.resync_calls == 1


async def test_later_hello_on_attached_connection_is_ignored():
    await run_endpoint(ScriptedSocket(hello("a"), hello("b")))

    session = api.get_session()
    assert session.owner_id == "a"
    assert session.handler.resync_calls == 1


async def test_refused_resume_does_not_resync():
    await run_endpoint(ScriptedSocket(hello("a")))
    refused = ScriptedSocket(hello("b", mode="resume"))
    await run_endpoint(refused)

    session = api.get_session()
    assert session.owner_id == "a"
    assert session.handler.resync_calls == 1
    assert refused.closed


@pytest.mark.parametrize("raw", ["not json", "[1, 2]"])
async def test_malformed_first_message_never_attaches(raw):
    await run_endpoint(ScriptedSocket(raw=raw))

    session = api.get_session()
    assert session.owner_id is None
    assert session.handler.resync_calls == 0


async def test_unserialisable_message_is_skipped_and_sending_goes_on():
    bad = {"type": "bad"}
    bad["self"] = bad  # circular: json.dumps raises ValueError
    good = {"type": "good"}
    api.get_session().handler.resync_messages = [bad, good]

    socket = ScriptedSocket(hello("a"), hold_until_sent=1)
    await run_endpoint(socket)

    assert socket.sent_messages() == [good]


async def test_close_scene_waits_for_the_cancelled_scene_task():
    session = api.get_session()
    session.handler.scene = type("Scene", (), {"continue_scene": True})()
    unwound = []

    async def scene_loop():
        try:
            await asyncio.sleep(60)
        finally:
            await asyncio.sleep(0.05)
            unwound.append(len(session.handler.closed_scene_while))

    session.scene_task = asyncio.create_task(scene_loop())
    await asyncio.sleep(0)

    await run_endpoint(ScriptedSocket(hello("a"), {"type": "close_scene"}))

    # the task finished unwinding before the scene was closed
    assert unwound == [0]
    assert session.handler.closed_scene_while == ["task cleared"]
    assert session.handler.scene.continue_scene is False


async def test_get_active_frontend_handler_is_the_session_handler():
    # no frontend yet: none, and asking does not make one
    assert api.get_active_frontend_handler() is None
    assert api._session is None
    handler = api.get_session().handler
    assert api.get_active_frontend_handler() is handler


async def test_attach_drains_messages_scheduled_before_it():
    session = api.get_session()
    loop = asyncio.get_running_loop()
    stale = {"type": "stale", "data": {}}
    # what `WebsocketHandler.queue_put` does for a message meant for the
    # previous connection
    loop.call_soon_threadsafe(session.queue.put_nowait, stale)

    socket = ScriptedSocket(hello("a"))
    await run_endpoint(socket)

    assert session.queue.empty()
    assert stale not in socket.sent


def test_pending_generation_error_ids_skips_done_futures(monkeypatch):
    loop = asyncio.new_event_loop()
    try:
        pending = loop.create_future()
        done = loop.create_future()
        done.set_result("cancel")
        monkeypatch.setattr(
            client_base,
            "_generation_error_futures",
            {"pending": pending, "done": done},
        )
        assert client_base.pending_generation_error_ids() == {"pending"}
    finally:
        loop.close()


class Plugin:
    def __init__(self):
        self.resync_calls = 0

    async def resync(self):
        self.resync_calls += 1


class NoResyncRoute:
    pass


class HandlerState:
    """The attributes `WebsocketHandler`'s session methods use, nothing more."""

    def __init__(self):
        from talemate.server.websocket_server import WebsocketHandler

        self.out_queue = asyncio.Queue()
        self.memory = SessionMemory()
        self.scene = None
        self.waiting_for_input = False
        self.plugin = Plugin()
        self.routes = {"plugin": self.plugin, "other": NoResyncRoute()}
        self.queue_put = lambda data, record=True: WebsocketHandler.queue_put(
            self, data, record=record
        )

    async def sent(self):
        await asyncio.sleep(0)
        messages = []
        while not self.out_queue.empty():
            messages.append(self.out_queue.get_nowait())
        return messages


@pytest.fixture
def handler_state(monkeypatch):
    async def async_noop(*args, **kwargs):
        pass

    monkeypatch.setattr(instance, "emit_clients_status", async_noop)
    monkeypatch.setattr(instance, "emit_agents_status", lambda: None)
    import talemate.server.websocket_server as websocket_server

    state = HandlerState()
    state.decision_status_emits = 0

    def emit_decision_model_status():
        state.decision_status_emits += 1

    monkeypatch.setattr(
        websocket_server, "emit_decision_model_status", emit_decision_model_status
    )
    return state


async def test_queue_put_records_into_memory(handler_state):
    from talemate.server.websocket_server import WebsocketHandler

    prompt = {"type": "request_input", "message": "?"}
    WebsocketHandler.queue_put(handler_state, prompt)

    assert await handler_state.sent() == [prompt]
    assert handler_state.memory.replay(True, set())[0]["message"] == "?"


async def test_resync_without_scene_attaches_resyncs_plugins_and_replays(
    handler_state,
):
    from talemate.server.websocket_server import WebsocketHandler

    handler_state.memory.record(
        {"type": "image_generated", "data": {"request": {"id": "i1"}}}
    )
    await WebsocketHandler.resync(handler_state)

    sent = await handler_state.sent()
    assert sent[0] == {
        "type": "system",
        "id": "session.attached",
        "data": {"hidden": True, "scene_active": False},
    }
    assert [m["type"] for m in sent] == ["system", "image_generated"]
    assert sent[-1]["resync"] is True
    assert handler_state.plugin.resync_calls == 1
    # the replay is not recorded a second time
    assert len(handler_state.memory.replay(False, set())) == 1


async def test_close_scene_replaces_scene_and_forgets_its_prompt(
    handler_state, monkeypatch
):
    import talemate.server.websocket_server as websocket_server

    closed = []
    old_scene, new_scene = object(), object()
    handler_state.scene = old_scene

    def release_scene():
        closed.append(handler_state.scene)
        handler_state.scene = new_scene
        return new_scene

    handler_state.release_scene = release_scene
    handler_state.memory.record({"type": "request_input", "message": "?"})

    await websocket_server.WebsocketHandler.close_scene(handler_state)

    assert closed == [old_scene]
    assert handler_state.scene is new_scene
    assert handler_state.memory.replay(True, set()) == []
    assert await handler_state.sent() == [
        {"type": "system", "id": "scene.closed", "data": {"hidden": True}}
    ]


class StubWorldState:
    def __init__(self, calls):
        self.calls = calls

    def emit(self):
        self.calls.append("world_state")


class StubScene:
    def __init__(self, loading=False):
        self.active = True
        self.loading = loading
        self.environment = "scene"
        self.calls = []
        self.world_state = StubWorldState(self.calls)

    def emit_status(self):
        self.calls.append("status")

    async def emit_history(self):
        self.calls.append("history")


async def test_resync_of_an_active_scene_sends_loaded_then_its_state(handler_state):
    from talemate.server.websocket_server import WebsocketHandler

    scene = StubScene()
    handler_state.scene = scene
    await WebsocketHandler.resync(handler_state)

    sent = await handler_state.sent()
    assert [m.get("id") for m in sent[:2]] == ["session.attached", "scene.loaded"]
    assert sent[0]["data"]["scene_active"] is True
    assert sent[1]["data"] == {
        "hidden": True,
        "environment": "scene",
        "resync": True,
    }
    assert scene.calls == ["status", "history", "world_state"]


async def test_resync_of_a_loading_scene_sends_loading_not_loaded(handler_state):
    from talemate.server.websocket_server import WebsocketHandler

    scene = StubScene(loading=True)
    handler_state.scene = scene
    await WebsocketHandler.resync(handler_state)

    sent = await handler_state.sent()
    assert [m.get("id") for m in sent] == ["session.attached", "scene.loading"]
    assert sent[1]["status"] == "loading"
    assert scene.calls == []


async def test_resync_of_a_loading_scene_with_its_history_shown_shows_it_again(
    handler_state,
):
    from talemate.server.websocket_server import WebsocketHandler

    scene = StubScene(loading=True)
    handler_state.scene = scene
    # what `load_scene`'s `show_loaded_history` leaves behind
    handler_state.history_shown_for = scene
    await WebsocketHandler.resync(handler_state)

    sent = await handler_state.sent()
    assert [m.get("id") for m in sent] == [
        "session.attached",
        "scene.loading",
        "scene.history_ready",
    ]
    assert scene.calls == ["status", "history"]


async def test_queue_put_only_records_while_no_frontend_is_attached(handler_state):
    from talemate.server.websocket_server import WebsocketHandler

    handler_state.frontend_attached = False
    prompt = {"type": "request_input", "message": "?"}
    WebsocketHandler.queue_put(handler_state, prompt)

    assert await handler_state.sent() == []
    assert handler_state.memory.replay(True, set())[0]["message"] == "?"


async def test_session_handler_starts_without_a_frontend():
    session = api.get_session()
    assert session.handler.frontend_attached is False
    socket = ScriptedSocket(hello("a"), hold_until_sent=0)
    await run_endpoint(socket)
    # attached for the connection, off again after it dropped
    assert session.handler.frontend_attached is False
    assert session.socket is None


async def test_resync_gets_the_attach_image_window():
    session = api.get_session()
    await run_endpoint(ScriptedSocket(hello("a")))
    dropped_at = session.detached_at
    await run_endpoint(ScriptedSocket(hello("a", mode="resume")))

    first, second = session.handler.resync_images_since
    assert first is None
    assert second == dropped_at - 60


async def test_receive_loop_failure_closes_and_detaches_the_connection():
    socket = ScriptedSocket(hello("a"))
    # after the hello, a frame that isn't JSON breaks the receive loop
    socket.messages.append("not json")
    # the failure still ends the endpoint (and its server closes the socket)
    with pytest.raises(json.JSONDecodeError):
        await run_endpoint(socket)

    session = api.get_session()
    assert socket.closed
    assert session.socket is None


async def test_messages_from_a_displaced_connection_are_ignored():
    session = api.get_session()
    first = ScriptedSocket(hello("a"))
    # the second tab takes over before the first one's next frame is read
    first.messages.append(json.dumps({"type": "request_scenes_tree"}))
    original_recv = first.recv
    calls = {"n": 0}

    async def recv():
        calls["n"] += 1
        if calls["n"] == 2:
            await session.attach(ScriptedSocket(), "b", "take")
        return await original_recv()

    first.recv = recv
    await run_endpoint(first)

    assert session.owner_id == "b"
    assert session.handler.scenes_tree_requests == 0


async def test_resync_sends_the_decision_model_status(handler_state):
    """Upstream sends it only when the handler is made, which the session's
    handler outlives: every attaching page needs it again."""
    from talemate.server.websocket_server import WebsocketHandler

    await WebsocketHandler.resync(handler_state)

    assert handler_state.decision_status_emits == 1


async def test_accepted_input_is_acknowledged_with_its_id_and_replayed(handler_state):
    from types import SimpleNamespace

    from talemate.server.websocket_server import WebsocketHandler

    handler_state.waiting_for_input = True
    handler_state.scene = SimpleNamespace(
        commands=SimpleNamespace(processing_command=False), environment="scene"
    )
    WebsocketHandler.send_input(handler_state, "I wave.", input_id="in-1")

    assert await handler_state.sent() == [
        {"type": "processing_input", "input_id": "in-1"}
    ]
    # the page's socket died before it arrived; the turn has ended since
    WebsocketHandler.queue_put(handler_state, {"type": "request_input", "message": "?"})
    replayed = handler_state.memory.replay(True, set())
    assert [(m["type"], m.get("input_id")) for m in replayed] == [
        ("processing_input", "in-1"),
        ("request_input", None),
    ]
