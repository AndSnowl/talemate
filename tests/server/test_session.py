import asyncio
import json

from talemate.server.session import TAKEN_OVER, Session, SessionMemory


def ux_present(ux_id):
    return {
        "type": "ux",
        "id": ux_id,
        "data": {"action": "present", "element": {"id": ux_id, "kind": "choice"}},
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


# --- final review fixes ---


class Clock:
    def __init__(self, now=1000.0):
        self.now = now

    def __call__(self):
        return self.now


def ux_present_kind(ux_id, kind):
    message = ux_present(ux_id)
    message["data"]["element"]["kind"] = kind
    return message


def confirmation(confirm_id, chat_id="c1", timer=30):
    return {
        "type": "request_action_confirmation",
        "data": {
            "chat_id": chat_id,
            "id": confirm_id,
            "name": "act",
            "description": "do it",
            "timer": timer,
        },
    }


def test_only_awaited_ux_kinds_are_remembered():
    memory = SessionMemory()
    memory.record(ux_present_kind("n1", "notice"))
    memory.record(ux_present_kind("c1", "choice"))
    memory.record(ux_present_kind("t1", "text_input"))
    replayed = memory.replay(False, set())
    assert [m["id"] for m in replayed] == ["c1", "t1"]


def test_replay_forgets_errors_that_are_no_longer_pending():
    memory = SessionMemory()
    memory.record(error("r1"))
    memory.record(error("r2"))
    memory.replay(False, {"r2"})
    # r1 resolved: even if its id came back it is gone from memory
    assert [m["data"]["request_id"] for m in memory.replay(False, {"r1", "r2"})] == [
        "r2"
    ]


def test_confirmation_replayed_with_remaining_time():
    clock = Clock()
    memory = SessionMemory(clock=clock)
    memory.record(confirmation("x1", timer=30))
    clock.now += 12
    replayed = memory.replay(False, set())
    assert len(replayed) == 1
    assert replayed[0]["type"] == "request_action_confirmation"
    assert replayed[0]["data"]["timer"] == 18
    assert replayed[0]["resync"] is True
    # the stored message keeps its original timer
    assert memory.replay(False, set())[0]["data"]["timer"] == 18


def test_confirmation_without_timer_keeps_no_timer():
    clock = Clock()
    memory = SessionMemory(clock=clock)
    memory.record(confirmation("x1", timer=0))
    clock.now += 500
    assert memory.replay(False, set())[0]["data"]["timer"] == 0


def test_expired_confirmation_is_not_replayed():
    clock = Clock()
    memory = SessionMemory(clock=clock)
    memory.record(confirmation("x1", timer=10))
    clock.now += 11
    assert memory.replay(False, set()) == []


def test_processed_confirmation_is_forgotten():
    memory = SessionMemory()
    memory.record(confirmation("x1"))
    memory.record(confirmation("x2"))
    memory.record(
        {
            "type": "director",
            "action": "confirm_action_processed",
            "chat_id": "c1",
            "id": "x1",
            "decision": "confirm",
        }
    )
    assert [m["data"]["id"] for m in memory.replay(False, set())] == ["x2"]


def test_chat_done_forgets_that_chats_confirmations():
    memory = SessionMemory()
    memory.record(confirmation("x1", chat_id="c1"))
    memory.record(confirmation("x2", chat_id="c2"))
    memory.record({"type": "director", "action": "chat_done", "chat_id": "c1"})
    assert [m["data"]["id"] for m in memory.replay(False, set())] == ["x2"]


def test_clear_scene_forgets_confirmations():
    memory = SessionMemory()
    memory.record(confirmation("x1"))
    memory.clear_scene()
    assert memory.replay(False, set()) == []


def test_replay_order_puts_images_last():
    memory = SessionMemory()
    memory.record(image("i1"))
    memory.record({"type": "request_input", "message": "?"})
    memory.record(confirmation("x1"))
    memory.record(error("r1"))
    memory.record(ux_present_kind("u1", "choice"))
    replayed = memory.replay(True, {"r1"})
    assert [m["type"] for m in replayed] == [
        "ux",
        "generation_error",
        "request_action_confirmation",
        "request_input",
        "image_generated",
    ]


def test_replay_images_since_a_time():
    clock = Clock()
    memory = SessionMemory(clock=clock)
    for i in range(5):
        memory.record(image(f"i{i}"))
        clock.now += 10
    # images recorded at 1000, 1010, 1020, 1030, 1040
    replayed = memory.replay(False, set(), images_since=1020)
    assert [m["data"]["request"]["id"] for m in replayed] == ["i2", "i3", "i4"]
    assert len(memory.replay(False, set())) == 5


class GatedCloseSocket(FakeSocket):
    """A half-open socket: `close` waits for the close handshake forever
    (until `release`)."""

    def __init__(self):
        super().__init__()
        self.release = asyncio.Event()

    async def close(self):
        await self.release.wait()
        self.closed = True


async def test_attach_does_not_wait_for_the_previous_socket_to_close():
    session = Session()
    a, b = GatedCloseSocket(), FakeSocket()
    await session.attach(a, "a", "take")
    assert await asyncio.wait_for(session.attach(b, "b", "take"), 0.5) is True
    assert session.socket is b
    # the notice still goes out, and the close finishes when it can
    await asyncio.sleep(0)
    assert a.sent == [TAKEN_OVER]
    a.release.set()
    await asyncio.sleep(0.01)
    assert a.closed


async def test_superseded_attach_does_not_drain_the_new_connections_resync():
    session = Session()
    a, b, c = GatedCloseSocket(), FakeSocket(), FakeSocket()
    await session.attach(a, "a", "take")

    b_attach = asyncio.create_task(session.attach(b, "b", "take"))
    await asyncio.sleep(0)
    assert await session.attach(c, "c", "take") is True
    resync = {"type": "system", "id": "session.attached"}
    session.queue.put_nowait(resync)

    a.release.set()
    assert await b_attach is False
    assert session.socket is c
    assert session.queue.get_nowait() is resync


class Handler:
    frontend_attached = None


async def test_attach_and_detach_switch_frontend_delivery():
    session = Session()
    session.handler = Handler()
    a = FakeSocket()
    await session.attach(a, "a", "take")
    assert session.handler.frontend_attached is True
    session.detach(a)
    assert session.handler.frontend_attached is False


async def test_resume_replays_images_from_shortly_before_the_drop():
    clock = Clock()
    session = Session(clock=clock)
    a1, a2 = FakeSocket(), FakeSocket()
    await session.attach(a1, "a", "take")
    assert session.replay_images_since is None
    clock.now = 2000.0
    session.detach(a1)
    clock.now = 5000.0
    await session.attach(a2, "a", "resume")
    assert session.replay_images_since == 2000.0 - 60


async def test_resume_over_a_still_current_socket_counts_from_now():
    clock = Clock(3000.0)
    session = Session(clock=clock)
    a1, a2 = FakeSocket(), FakeSocket()
    await session.attach(a1, "a", "take")
    await session.attach(a2, "a", "resume")
    assert session.replay_images_since == 3000.0 - 60


async def test_take_replays_the_last_images():
    clock = Clock()
    session = Session(clock=clock)
    a, b = FakeSocket(), FakeSocket()
    await session.attach(a, "a", "take")
    session.detach(a)
    await session.attach(b, "b", "take")
    assert session.replay_images_since is None


def test_own_input_ack_is_replayed_even_after_the_next_prompt():
    memory = SessionMemory()
    memory.record({"type": "request_input"})
    memory.record({"type": "processing_input", "input_id": "a1"})
    # the turn ended while the page was away
    memory.record({"type": "request_input"})
    replayed = memory.replay(True, set())
    assert [m["type"] for m in replayed] == ["processing_input", "request_input"]
    assert replayed[0]["input_id"] == "a1"
    assert replayed[0]["resync"] is True


def test_recent_acks_are_all_replayed_so_another_devices_does_not_hide_ours():
    memory = SessionMemory()
    memory.record({"type": "processing_input", "input_id": "a1"})
    memory.record({"type": "processing_input", "input_id": "b1"})
    assert [m["input_id"] for m in memory.replay(False, set())] == ["a1", "b1"]


def test_only_the_last_five_acks_are_kept():
    memory = SessionMemory()
    for n in range(8):
        memory.record({"type": "processing_input", "input_id": f"i{n}"})
    assert [m["input_id"] for m in memory.replay(False, set())] == [
        f"i{n}" for n in range(3, 8)
    ]


def test_ack_without_input_id_is_not_kept():
    # a tool's interact (no id) is not a page's own send
    memory = SessionMemory()
    memory.record({"type": "processing_input", "input_id": None})
    memory.record({"type": "processing_input"})
    assert memory.replay(False, set()) == []


def test_clear_scene_drops_the_ack():
    memory = SessionMemory()
    memory.record({"type": "processing_input", "input_id": "a1"})
    memory.clear_scene()
    assert memory.replay(False, set()) == []
