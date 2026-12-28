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
