from talemate.server.session import SessionMemory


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
