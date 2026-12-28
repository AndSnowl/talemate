"""Scene asset messages carry a URL to the image endpoint, not base64."""

from unittest.mock import AsyncMock

import pytest

import talemate.scene_assets as scene_assets_module
from talemate.agents.visual.schema import VIS_TYPE
from talemate.character import Character
from talemate.context import active_scene
from talemate.scene_assets import (
    AssetMeta,
    CharacterAvatarTarget,
    CharacterCoverTarget,
    SceneCoverTarget,
)
from talemate.server.image_http import asset_url
from talemate.server.scene_assets_batching import SceneAssetsBatchingMixin
from talemate.tale_mate import Scene


@pytest.fixture
def active(scene, monkeypatch, tmp_path):
    monkeypatch.setattr(Scene, "scenes_dir", classmethod(lambda cls: str(tmp_path)))
    monkeypatch.setattr(scene, "attempt_auto_save", AsyncMock())
    scene.active = False
    token = active_scene.set(scene)
    yield scene
    active_scene.reset(token)


@pytest.fixture
def emitted(monkeypatch):
    sent = []

    def record(typ, *args, **kwargs):
        sent.append({"type": typ, **kwargs.get("kwargs", {})})

    monkeypatch.setattr(scene_assets_module, "emit", record)
    return sent


class Server(SceneAssetsBatchingMixin):
    def __init__(self, scene):
        self.scene = scene
        self.queued = []

    def queue_put(self, data):
        self.queued.append(data)


def assert_url_message(message, scene, asset_id):
    assert "asset" not in message
    assert message["asset_id"] == asset_id
    assert message["url"].startswith("/img/asset/")
    assert message["url"] == asset_url(scene.project_name, asset_id)
    assert message["media_type"] == "image/png"


async def test_scene_asset_messages_have_url(active, emitted):
    scene = active
    asset = await scene.assets.add_asset(
        b"png-bytes", "png", "image/png", meta=AssetMeta(vis_type=VIS_TYPE.UNSPECIFIED)
    )
    scene.character_data["Alice"] = Character(name="Alice")

    server = Server(scene)
    server._send_scene_assets_immediate([asset.id])
    [message] = server.queued
    assert message["type"] == "scene_asset"
    assert_url_message(message, scene, asset.id)

    await scene.assets.set_asset(SceneCoverTarget(), asset.id)
    await scene.assets.set_asset(CharacterCoverTarget(character_name="Alice"), asset.id)
    await scene.assets.set_asset(
        CharacterAvatarTarget(character_name="Alice"), asset.id
    )
    await scene.assets.set_asset(
        CharacterAvatarTarget(character_name="Alice", slot="current"), asset.id
    )

    by_type = {m["type"]: m for m in emitted if m["type"].startswith("scene_asset")}
    assert set(by_type) == {
        "scene_asset_scene_cover_image",
        "scene_asset_character_cover_image",
        "scene_asset_character_avatar",
        "scene_asset_character_current_avatar",
    }
    for message in by_type.values():
        assert_url_message(message, scene, asset.id)


async def test_unset_messages_have_no_asset_key(active, emitted):
    scene = active
    scene.assets.cover_image = "f" * 64
    character = Character(name="Alice")
    character.cover_image = "f" * 64
    character.avatar = "f" * 64
    character.current_avatar = "f" * 64
    scene.character_data["Alice"] = character

    scene.assets.cleanup_cover_images()
    scene.assets.cleanup_character_avatars()

    unset = [m for m in emitted if m["type"].startswith("scene_asset")]
    assert len(unset) == 4
    for message in unset:
        assert "asset" not in message
        assert message["asset_id"] is None
        assert message["url"] is None


# request_assets / request_file_image_data


@pytest.fixture
def handler(monkeypatch, tmp_path):
    from talemate.server.websocket_server import WebsocketHandler

    monkeypatch.setattr(Scene, "scenes_dir", classmethod(lambda cls: str(tmp_path)))
    h = WebsocketHandler.__new__(WebsocketHandler)
    h.queued = []
    h.queue_put = h.queued.append
    return h


def _project(tmp_path, name="my-project"):
    project = tmp_path / name
    (project / "assets").mkdir(parents=True)
    (project / f"{name}.json").write_text("{}")
    return project


def test_request_assets_urls(handler, tmp_path):
    project = _project(tmp_path)
    asset_id = "a" * 64
    (project / "assets" / f"{asset_id}.png").write_bytes(b"png")

    handler.request_assets(
        [
            {
                "path": str(project / "my-project.json"),
                "id": asset_id,
                "media_type": "image/png",
                "file_type": "png",
            },
            {  # asset file missing: skipped, not fatal
                "path": str(project / "my-project.json"),
                "id": "b" * 64,
                "media_type": "image/png",
                "file_type": "png",
            },
            {  # outside the scenes dir: skipped
                "path": "/etc/passwd",
                "id": "c" * 64,
                "media_type": "image/png",
                "file_type": "png",
            },
        ]
    )

    [message] = handler.queued
    assert message["type"] == "assets"
    assert message["assets"] == {
        asset_id: {
            "url": asset_url("my-project", asset_id),
            "media_type": "image/png",
        }
    }


def test_request_assets_scene_file_in_scenes_dir_uses_no_project(handler, tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "loose.json").write_text("{}")
    asset_id = "d" * 64
    (tmp_path / "assets" / f"{asset_id}.png").write_bytes(b"png")

    handler.request_assets(
        [
            {
                "path": str(tmp_path / "loose.json"),
                "id": asset_id,
                "media_type": "image/png",
                "file_type": "png",
            }
        ]
    )
    assert handler.queued[0]["assets"][asset_id]["url"] == asset_url("", asset_id)
    assert "/_/" in handler.queued[0]["assets"][asset_id]["url"]


def test_file_image_data_image_is_url(handler, tmp_path):
    from talemate.server.image_http import file_url

    (tmp_path / "characters").mkdir()
    card = tmp_path / "characters" / "card.png"
    card.write_bytes(b"png")

    handler.request_file_image_data(str(card), "req-1")

    [message] = handler.queued
    assert message["type"] == "file_image_data"
    assert message["request_id"] == "req-1"
    assert message["file_path"] == str(card)
    assert message["url"] == file_url(str(card))
    assert message["url"].startswith("/img/file?path=characters/card.png&v=")
    assert message["media_type"] == "image/png"
    assert "image_data" not in message


def test_file_image_data_json_stays_inline(handler, tmp_path):
    import base64

    (tmp_path / "characters").mkdir()
    card = tmp_path / "characters" / "card.json"
    card.write_text('{"spec": "x"}')

    handler.request_file_image_data(str(card), "req-2")

    [message] = handler.queued
    assert message["media_type"] == "application/json"
    assert "url" not in message
    prefix, data = message["image_data"].split(",", 1)
    assert prefix == "data:application/json;base64"
    assert base64.b64decode(data) == b'{"spec": "x"}'


def test_file_image_data_outside_scenes_is_error(handler, tmp_path, monkeypatch):
    scenes = tmp_path / "scenes"
    scenes.mkdir()
    outside = tmp_path / "secret.png"
    outside.write_bytes(b"png")
    outside_json = tmp_path / "secret.json"
    outside_json.write_text("{}")
    monkeypatch.setattr(Scene, "scenes_dir", classmethod(lambda cls: str(scenes)))

    for path in (outside, outside_json):
        handler.queued.clear()
        handler.request_file_image_data(str(path), "req-3")
        [message] = handler.queued
        assert "error" in message
        assert "url" not in message
        assert "image_data" not in message


# image_generated: the generated image by URL, saved or not


def noise_png(seed: int, size: int = 128) -> bytes:
    """A PNG that does not compress: its base64 alone is far over 64 KB."""
    import io
    import random

    from PIL import Image

    rng = random.Random(seed)
    image = Image.frombytes("RGB", (size, size), rng.randbytes(size * size * 3))
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


class InstantBackend:
    name = "instant"

    def __init__(self):
        self.images = []
        self.requests = []
        self.reference_bytes = []

    async def generate(self, request, response):
        self.requests.append(request)
        self.reference_bytes.append(request.reference_bytes)
        response.generated = self.images.pop(0)
        return response

    async def cancel_request(self):
        pass


@pytest.fixture
def named(active):
    active.name = "Image Messages"
    return active


@pytest.fixture
def visual(named, monkeypatch):
    import talemate.agents.visual.generation as generation_module
    from talemate.agents.visual.agent import VisualAgent

    generated = []

    def record(typ, *args, **kwargs):
        if typ == "image_generated":
            generated.append(kwargs["data"])

    monkeypatch.setattr(generation_module, "emit", record)
    monkeypatch.setattr(VisualAgent, "can_generate_images", property(lambda s: True))
    monkeypatch.setattr(VisualAgent, "can_edit_images", property(lambda s: True))
    monkeypatch.setattr(VisualAgent, "backend", None, raising=False)
    monkeypatch.setattr(VisualAgent, "backend_image_edit", None, raising=False)
    agent = VisualAgent()
    agent.backend = InstantBackend()
    agent.backend_image_edit = agent.backend

    async def nothing(*args, **kwargs):
        pass

    monkeypatch.setattr(agent, "finalize_prompt_request", nothing)
    monkeypatch.setattr(agent, "emit_status", nothing)
    agent.generated = generated
    return agent


async def generate(visual, request, image: bytes) -> dict:
    import asyncio

    before = len(visual.generated)
    visual.backend.images.append(image)
    await visual.generate(request)
    for _ in range(50):
        if len(visual.generated) > before:
            break
        await asyncio.sleep(0.01)
    return visual.generated[-1]


async def test_image_generated_unsaved_has_url(visual, named):
    import hashlib

    from talemate import unsaved_images
    from talemate.agents.visual.schema import GenerationRequest
    from talemate.server.image_http import unsaved_url

    image = noise_png(1)
    data = await generate(visual, GenerationRequest(prompt="dawn"), image)

    image_id = hashlib.sha256(image).hexdigest()
    assert "base64" not in data
    assert data["saved"] is False
    assert data["unsaved_id"] == image_id
    assert data["asset_id"] is None
    assert data["url"] == unsaved_url(named.project_name, image_id)
    assert data["url"] == f"/img/unsaved/image-messages/{image_id}"
    with open(unsaved_images.path_for(named.save_dir, image_id), "rb") as f:
        assert f.read() == image
    assert image_id not in named.assets.assets


async def test_image_generated_without_scene_goes_to_no_project(visual, tmp_path):
    import hashlib

    from talemate import unsaved_images
    from talemate.agents.visual.schema import GenerationRequest

    image = noise_png(2)
    token = active_scene.set(None)
    try:
        data = await generate(visual, GenerationRequest(prompt="dawn"), image)
    finally:
        active_scene.reset(token)

    image_id = hashlib.sha256(image).hexdigest()
    assert "base64" not in data
    assert data["url"] == f"/img/unsaved/_/{image_id}"
    assert unsaved_images.path_for(str(tmp_path), image_id)


async def test_image_generated_saved_has_asset_url(visual, named):
    import hashlib

    from talemate.agents.visual.schema import AssetAttachmentContext, GenerationRequest

    image = noise_png(3)
    request = GenerationRequest(
        prompt="cover",
        asset_attachment_context=AssetAttachmentContext(scene_cover=True),
    )
    data = await generate(visual, request, image)

    image_id = hashlib.sha256(image).hexdigest()
    assert "base64" not in data
    assert data["saved"] is True
    assert data["asset_id"] == image_id
    assert data["unsaved_id"] is None
    assert data["url"] == asset_url(named.project_name, image_id)
    assert image_id in named.assets.assets


async def test_image_generated_request_carries_no_inline_image(visual, named):
    import base64

    from talemate.agents.visual.schema import GEN_TYPE, GenerationRequest

    reference = noise_png(4)
    request = GenerationRequest(
        prompt="again",
        gen_type=GEN_TYPE.IMAGE_EDIT,
        inline_reference="data:image/png;base64,"
        + base64.b64encode(reference).decode(),
    )
    data = await generate(visual, request, noise_png(5))

    assert visual.backend.reference_bytes[-1] == [reference]
    assert "inline_reference" not in data["request"]


@pytest.fixture
def visual_handler(named):
    from talemate.agents.visual.websocket_handler import VisualWebsocketHandler

    class WebsocketHandler:
        scene = named
        queued = []
        requested = []

        def queue_put(self, data):
            self.queued.append(data)

        def request_scene_assets(self, ids):
            self.requested.extend(ids)

    named.emit_status = lambda *args, **kwargs: None
    return VisualWebsocketHandler(WebsocketHandler())


async def test_save_image_by_unsaved_id(visual, visual_handler, named):
    from talemate import unsaved_images
    from talemate.agents.visual.schema import GenerationRequest

    image = noise_png(6)
    data = await generate(visual, GenerationRequest(prompt="dawn"), image)

    await visual_handler.handle_save_image(
        {
            "unsaved_id": data["unsaved_id"],
            "generation_request": data["request"],
            "name": "Dawn",
        }
    )

    asset = named.assets.get_asset(data["unsaved_id"])
    assert asset.meta.name == "Dawn"
    assert asset.meta.prompt == "dawn"
    with open(named.assets.asset_path(asset.id), "rb") as f:
        assert f.read() == image
    assert unsaved_images.path_for(named.save_dir, data["unsaved_id"]) is None
    assert visual_handler.websocket_handler.requested == [asset.id]


async def test_save_image_needs_exactly_one_source(visual_handler):
    import pydantic

    request = {"prompt": "dawn"}
    for payload in (
        {"generation_request": request},
        {
            "generation_request": request,
            "base64": "data:image/png;base64,AA==",
            "unsaved_id": "a" * 64,
        },
    ):
        with pytest.raises(pydantic.ValidationError):
            await visual_handler.handle_save_image(payload)


async def test_save_image_by_base64_still_works(visual_handler, named):
    import base64
    import hashlib

    image = noise_png(7)
    await visual_handler.handle_save_image(
        {
            "base64": "data:image/png;base64," + base64.b64encode(image).decode(),
            "generation_request": {"prompt": "upload"},
            "name": "Upload",
        }
    )
    assert (
        named.assets.get_asset(hashlib.sha256(image).hexdigest()).meta.name == "Upload"
    )


async def test_discard_unsaved_removes_the_file(visual, visual_handler, named):
    from talemate import unsaved_images
    from talemate.agents.visual.schema import GenerationRequest

    data = await generate(visual, GenerationRequest(prompt="dawn"), noise_png(8))

    await visual_handler.handle_discard_unsaved({"unsaved_id": data["unsaved_id"]})

    assert unsaved_images.path_for(named.save_dir, data["unsaved_id"]) is None


async def test_iterate_inline_reference_unsaved_id_resolves_bytes(visual, named):
    from talemate.agents.visual.schema import GEN_TYPE, GenerationRequest

    first = noise_png(9)
    data = await generate(visual, GenerationRequest(prompt="dawn"), first)

    request = GenerationRequest(
        prompt="brighter",
        gen_type=GEN_TYPE.IMAGE_EDIT,
        inline_reference_unsaved_id=data["unsaved_id"],
    )
    again = await generate(visual, request, noise_png(10))

    assert visual.backend.reference_bytes[-1] == [first]
    assert again["request"]["inline_reference_unsaved_id"] == data["unsaved_id"]


async def test_iterate_inline_reference_asset_id_resolves_bytes(visual, named):
    from talemate.agents.visual.schema import GEN_TYPE, GenerationRequest

    saved = noise_png(11)
    asset = await named.assets.add_asset(saved, "png", "image/png")

    request = GenerationRequest(
        prompt="brighter",
        gen_type=GEN_TYPE.IMAGE_EDIT,
        inline_reference_asset_id=asset.id,
        reference_assets=[],
    )
    await generate(visual, request, noise_png(12))

    assert visual.backend.reference_bytes[-1] == [saved]


async def test_iterate_on_a_pruned_image_falls_back_to_text_to_image(visual, named):
    from talemate.agents.visual.schema import GEN_TYPE, GenerationRequest

    request = GenerationRequest(
        prompt="brighter",
        gen_type=GEN_TYPE.IMAGE_EDIT,
        inline_reference_unsaved_id="a" * 64,
    )
    await generate(visual, request, noise_png(13))

    sent = visual.backend.requests[-1]
    assert sent.gen_type == GEN_TYPE.TEXT_TO_IMAGE
    assert sent.inline_reference_unsaved_id is None
    assert visual.backend.reference_bytes[-1] == []


async def test_resume_replay_carries_urls(visual, named):
    import json

    from talemate.agents.visual.schema import GenerationRequest
    from talemate.server.session import SessionMemory

    memory = SessionMemory()
    for i in range(25):
        data = await generate(
            visual, GenerationRequest(prompt=f"p{i}"), noise_png(100 + i)
        )
        memory.record(
            {"type": "image_generated", "message": None, "data": data, "meta": None}
        )

    replayed = memory.replay(False, set())

    assert len(replayed) == 20
    assert all("base64" not in m["data"] for m in replayed)
    assert all(m["data"]["url"].startswith("/img/unsaved/") for m in replayed)
    assert len(json.dumps(replayed)) < 64 * 1024


async def test_save_image_of_a_gone_image_fails_without_an_asset(visual_handler, named):
    await visual_handler.handle_save_image(
        {"unsaved_id": "e" * 64, "generation_request": {"prompt": "dawn"}}
    )

    [reply] = visual_handler.websocket_handler.queued
    assert reply["action"] == "operation_done"
    assert "no longer available" in reply["error"]["message"]
    assert "e" * 64 not in named.assets.assets


async def test_iterate_on_an_image_saved_since_stays_an_image_edit(
    visual, visual_handler, named
):
    from talemate.agents.visual.schema import GEN_TYPE, GenerationRequest

    first = noise_png(14)
    data = await generate(visual, GenerationRequest(prompt="dawn"), first)
    await visual_handler.handle_save_image(
        {"unsaved_id": data["unsaved_id"], "generation_request": data["request"]}
    )

    # a page that still names the image by its unsaved id
    request = GenerationRequest(
        prompt="brighter",
        gen_type=GEN_TYPE.IMAGE_EDIT,
        inline_reference_unsaved_id=data["unsaved_id"],
    )
    await generate(visual, request, noise_png(15))

    sent = visual.backend.requests[-1]
    assert sent.gen_type == GEN_TYPE.IMAGE_EDIT
    assert sent.inline_reference_unsaved_id == data["unsaved_id"]
    assert visual.backend.reference_bytes[-1] == [first]


def test_file_image_data_outside_scenes_hides_whether_it_exists(
    handler, tmp_path, monkeypatch
):
    scenes = tmp_path / "scenes"
    scenes.mkdir()
    there = tmp_path / "there.png"
    there.write_bytes(b"png")
    monkeypatch.setattr(Scene, "scenes_dir", classmethod(lambda cls: str(scenes)))

    errors = []
    for path in (there, tmp_path / "not-there.png", tmp_path / "not-there"):
        handler.queued.clear()
        handler.request_file_image_data(str(path), "req-4")
        [message] = handler.queued
        errors.append(message["error"].replace(str(path), "<path>"))
    assert errors == ["Path is outside the scenes directory: <path>"] * 3


def test_file_image_data_missing_inside_scenes_is_not_found(handler, tmp_path):
    handler.request_file_image_data(str(tmp_path / "gone.png"), "req-5")
    [message] = handler.queued
    assert message["error"].startswith("File not found")


async def test_cover_image_of_a_gone_image_fails_without_an_asset(
    visual_handler, named
):
    named.assets.cover_image = None
    await visual_handler.handle_cover_image({"unsaved_id": "e" * 64})

    [reply] = visual_handler.websocket_handler.queued
    assert reply["action"] == "operation_done"
    assert "no longer available" in reply["error"]["message"]
    assert named.assets.cover_image is None
    assert "e" * 64 not in named.assets.assets
