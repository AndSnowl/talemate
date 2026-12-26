import asyncio
import json

from talemate.server.session import TAKEN_OVER, Session, SessionMemory


def ux_present(ux_id):
    return {
        "type": "ux",
        "id": ux_id,
        "data": {"action": "present", "element": {"id": ux_id}},
    }


def ux_close(ux_id):
    return {"type": "ux", "data": {"action": "close", "ux_id": ux_id}}


def error(request_id):
    return {"type": "generation_error", "data": {"request_id": request_id}}


def image(image_id):
    return {
        "type": "image_generated",
        "data": {"request": {"id": image_id}, "base64": "abc"},
    }


def test_ux_present_then_close_is_not_replayed():
    memory = SessionMemory()
    memory.record(ux_present("u1"))
    memory.record(ux_close("u1"))
    assert memory.replay(False, set()) == []


def test_open_ux_is_replayed_with_resync_flag():
    memory = SessionMemory()
    memory.record(ux_present("u1"))
    replayed = memory.replay(False, set())
    assert len(replayed) == 1
    assert replayed[0]["type"] == "ux"
    assert replayed[0]["resync"] is True


def test_error_replayed_only_while_pending():
    memory = SessionMemory()
    memory.record(error("r1"))
    memory.record(error("r2"))
    replayed = memory.replay(False, {"r2"})
    assert [m["data"]["request_id"] for m in replayed] == ["r2"]


def test_input_prompt_only_when_waiting():
    memory = SessionMemory()
    memory.record({"type": "request_input", "message": "?"})
    assert memory.replay(False, set()) == []
    replayed = memory.replay(True, set())
    assert replayed[-1]["type"] == "request_input"


def test_replay_keeps_last_20_images():
    memory = SessionMemory()
    for i in range(25):
        memory.record(image(f"i{i}"))
    replayed = memory.replay(False, set())
    assert len(replayed) == 20
    assert replayed[0]["data"]["request"]["id"] == "i5"
    assert replayed[-1]["data"]["request"]["id"] == "i24"


def test_clear_scene_keeps_images():
    memory = SessionMemory()
    memory.record(ux_present("u1"))
    memory.record({"type": "request_input"})
    memory.record(image("i0"))
    memory.clear_scene()
    replayed = memory.replay(True, set())
    assert [m["type"] for m in replayed] == ["image_generated"]


def test_unrelated_messages_ignored():
    memory = SessionMemory()
    memory.record({"type": "narrator"})
    assert memory.replay(True, {"x"}) == []


def test_replay_does_not_mutate_stored_messages():
    memory = SessionMemory()
    original = ux_present("u1")
    memory.record(original)
    memory.replay(False, set())
    assert "resync" not in original
    assert memory.replay(False, set())[0]["resync"] is True


def test_record_never_raises_on_malformed_messages():
    memory = SessionMemory()
    for message in (
        {},
        {"type": "ux"},
        {"type": "ux", "data": None},
        {"type": "ux", "data": {"action": "close"}},
        {"type": "generation_error", "data": {}},
    ):
        memory.record(message)
    assert memory.replay(True, set()) == []


class FakeSocket:
    def __init__(self):
        self.sent: list[dict] = []
        self.closed = False

    async def send(self, data):
        self.sent.append(json.loads(data))

    async def close(self):
        self.closed = True


async def test_first_resume_attaches_when_no_owner():
    session = Session()
    a = FakeSocket()
    assert await session.attach(a, "a", "resume") is True
    assert session.socket is a
    assert session.owner_id == "a"
    assert a.sent == []


async def test_resume_from_owner_attaches():
    session = Session()
    a1, a2 = FakeSocket(), FakeSocket()
    await session.attach(a1, "a", "take")
    session.detach(a1)
    assert await session.attach(a2, "a", "resume") is True
    assert session.socket is a2


async def test_resume_from_other_id_refused_while_detached_owner_exists():
    session = Session()
    a, b = FakeSocket(), FakeSocket()
    await session.attach(a, "a", "take")
    session.detach(a)
    assert await session.attach(b, "b", "resume") is False
    assert b.sent == [TAKEN_OVER]
    assert b.closed
    assert session.owner_id == "a"
    assert session.socket is None


async def test_take_displaces_live_owner():
    session = Session()
    a, b = FakeSocket(), FakeSocket()
    await session.attach(a, "a", "take")
    assert await session.attach(b, "b", "take") is True
    assert a.sent == [TAKEN_OVER]
    assert a.closed
    assert session.socket is b
    assert session.owner_id == "b"


async def test_same_owner_replaces_its_own_stale_socket():
    session = Session()
    a1, a2 = FakeSocket(), FakeSocket()
    await session.attach(a1, "a", "resume")
    await session.attach(a2, "a", "resume")
    assert a1.closed
    assert a1.sent == []
    assert session.socket is a2


async def test_attach_discards_queued_messages():
    session = Session()
    for i in range(3):
        session.queue.put_nowait({"n": i})
    await session.attach(FakeSocket(), "a", "resume")
    assert session.queue.empty()


async def test_detach_of_old_socket_is_ignored():
    session = Session()
    a, b = FakeSocket(), FakeSocket()
    await session.attach(a, "a", "take")
    await session.attach(b, "b", "take")
    session.detach(a)
    assert session.socket is b


class SlowSocket(FakeSocket):
    async def send(self, data):
        await asyncio.sleep(0)
        await super().send(data)


class BrokenSocket(FakeSocket):
    async def send(self, data):
        raise ConnectionError("gone")

    async def close(self):
        raise ConnectionError("gone")


async def test_overlapping_takes_leave_exactly_one_current_socket():
    session = Session()
    a, b, c = SlowSocket(), SlowSocket(), SlowSocket()
    await session.attach(a, "a", "take")
    await asyncio.gather(session.attach(b, "b", "take"), session.attach(c, "c", "take"))
    assert session.socket is c
    assert session.owner_id == "c"
    assert a.closed and b.closed and not c.closed
    assert a.sent == [TAKEN_OVER]
    assert b.sent == [TAKEN_OVER]
    assert c.sent == []


async def test_attach_survives_errors_from_previous_socket():
    session = Session()
    a, b = BrokenSocket(), FakeSocket()
    await session.attach(a, "a", "take")
    assert await session.attach(b, "b", "take") is True
    assert session.socket is b
    assert session.owner_id == "b"
