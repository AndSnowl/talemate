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
