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

    def queue_put(self, data, record=True):
        self.out_queue.put_nowait(data)

    async def resync(self):
        self.resync_calls += 1

    def disconnect(self):
        self.disconnect_calls += 1

    def request_scenes_tree(self):
        self.scenes_tree_requests += 1


class ScriptedSocket:
    """Yields the given messages from `recv`, then reports a closed connection."""

    def __init__(self, *messages):
        self.messages = [json.dumps(message) for message in messages]
        self.sent = []
        self.closed = False

    async def recv(self):
        await asyncio.sleep(0)
        if not self.messages:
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
    return HandlerState()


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
