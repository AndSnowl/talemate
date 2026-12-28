"""Generated images the user has not saved yet, kept on disk by content hash."""

import hashlib
import os
import time
from unittest.mock import AsyncMock

import pytest

from talemate import unsaved_images
from talemate.scene_assets import AssetMeta
from talemate.server.image_previews import preview_path_for_asset
from talemate.tale_mate import Scene


def png(n: int) -> bytes:
    return b"\x89PNG\r\n\x1a\n" + n.to_bytes(4, "big")


def unsaved_files(project_dir) -> list[str]:
    folder = os.path.join(project_dir, "assets", ".unsaved")
    return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


def age(path: str, days: float):
    then = time.time() - days * 86400
    os.utime(path, (then, then))


def test_write_is_content_hashed(tmp_path):
    first = unsaved_images.write(str(tmp_path), png(1))
    second = unsaved_images.write(str(tmp_path), png(1))

    assert first == second == hashlib.sha256(png(1)).hexdigest()
    assert unsaved_files(tmp_path) == [f"{first}.png"]
    path = unsaved_images.path_for(str(tmp_path), first)
    assert path == os.path.join(tmp_path, "assets", ".unsaved", f"{first}.png")
    with open(path, "rb") as f:
        assert f.read() == png(1)


def test_prune_keeps_newest_50(tmp_path):
    ids = [unsaved_images.write(str(tmp_path), png(i)) for i in range(50)]
    # write order is not mtime order on a fast disk: set the ages explicitly
    for i, image_id in enumerate(ids):
        age(unsaved_images.path_for(str(tmp_path), image_id), (60 - i) / 24)
    extra = [
        os.path.join(tmp_path, "assets", ".unsaved", f"{'f' * 63}{i}.png")
        for i in range(5)
    ]
    for i, path in enumerate(extra):
        with open(path, "wb") as f:
            f.write(png(100 + i))
        age(path, (70 - i) / 24)

    assert unsaved_images.prune(str(tmp_path)) == 5

    assert len(unsaved_files(tmp_path)) == 50
    assert all(unsaved_images.path_for(str(tmp_path), i) for i in ids)


def test_write_prunes(tmp_path):
    ids = []
    for i in range(51):
        image_id = unsaved_images.write(str(tmp_path), png(i))
        age(unsaved_images.path_for(str(tmp_path), image_id), (60 - i) / 24)
        ids.append(image_id)

    unsaved_images.write(str(tmp_path), png(51))

    assert len(unsaved_files(tmp_path)) == 50
    assert unsaved_images.path_for(str(tmp_path), ids[0]) is None
    assert unsaved_images.path_for(str(tmp_path), ids[1]) is None


def test_prune_drops_older_than_7_days(tmp_path):
    old = unsaved_images.write(str(tmp_path), png(1))
    recent = unsaved_images.write(str(tmp_path), png(2))
    age(unsaved_images.path_for(str(tmp_path), old), 7.5)
    age(unsaved_images.path_for(str(tmp_path), recent), 6.5)

    assert unsaved_images.prune(str(tmp_path)) == 1

    assert unsaved_images.path_for(str(tmp_path), old) is None
    assert unsaved_images.path_for(str(tmp_path), recent)


def test_prune_without_folder_is_a_no_op(tmp_path):
    assert unsaved_images.prune(str(tmp_path / "missing")) == 0


def test_discard_removes_file_and_previews(tmp_path):
    image_id = unsaved_images.write(str(tmp_path), png(1))
    preview = preview_path_for_asset(str(tmp_path), image_id, 256)
    os.makedirs(os.path.dirname(preview))
    with open(preview, "wb") as f:
        f.write(b"webp")

    assert unsaved_images.discard(str(tmp_path), image_id) is True

    assert unsaved_files(tmp_path) == []
    assert not os.path.exists(preview)
    assert unsaved_images.discard(str(tmp_path), image_id) is False


def test_path_for_rejects_bad_id(tmp_path):
    unsaved_images.write(str(tmp_path), png(1))
    for bad in ("", "../library", "A" * 64, "a" * 63, "a" * 64 + "/x", "*"):
        assert unsaved_images.path_for(str(tmp_path), bad) is None
    assert unsaved_images.discard(str(tmp_path), "../../etc") is False


def test_write_rejects_non_image_extension(tmp_path):
    with pytest.raises(ValueError):
        unsaved_images.write(str(tmp_path), png(1), ext="json")


@pytest.fixture
def saved_scene(scene, monkeypatch, tmp_path):
    monkeypatch.setattr(Scene, "scenes_dir", classmethod(lambda cls: str(tmp_path)))
    monkeypatch.setattr(scene, "attempt_auto_save", AsyncMock())
    scene.name = "Promote Test"
    return scene


async def test_promote_moves_into_library(saved_scene):
    scene = saved_scene
    image_id = unsaved_images.write(scene.save_dir, png(1))

    asset = await unsaved_images.promote(scene, image_id, AssetMeta(name="dawn"))

    assert asset.id == image_id
    assert scene.assets.get_asset(image_id).meta.name == "dawn"
    with open(scene.assets.asset_path(image_id), "rb") as f:
        assert f.read() == png(1)
    assert unsaved_images.path_for(scene.save_dir, image_id) is None


async def test_promote_unknown_id_raises(saved_scene):
    with pytest.raises(FileNotFoundError):
        await unsaved_images.promote(saved_scene, "a" * 64, AssetMeta())


async def test_promote_an_already_saved_id_returns_the_asset(saved_scene):
    scene = saved_scene
    image_id = unsaved_images.write(scene.save_dir, png(2))
    first = await unsaved_images.promote(scene, image_id, AssetMeta(name="dawn"))

    again = await unsaved_images.promote(scene, image_id, AssetMeta(name="dusk"))

    assert again.id == first.id == image_id


async def test_scene_load_prunes_unsaved_images(persistence_scene_factory):
    import json
    from pathlib import Path

    from talemate.load import load_scene_from_data

    scene = persistence_scene_factory()
    scene.name = "Prune On Load"
    scene.filename = "prune-on-load.json"
    await scene.save()
    old = unsaved_images.write(scene.save_dir, png(1))
    recent = unsaved_images.write(scene.save_dir, png(2))
    age(unsaved_images.path_for(scene.save_dir, old), 8)
    saved_path = Path(scene.full_path)

    fresh = persistence_scene_factory()
    await load_scene_from_data(
        fresh, json.loads(saved_path.read_text()), name=str(saved_path)
    )

    assert unsaved_images.path_for(fresh.save_dir, old) is None
    assert unsaved_images.path_for(fresh.save_dir, recent)


def _old_and_recent(project_dir) -> tuple[str, str]:
    old = unsaved_images.write(str(project_dir), png(1))
    recent = unsaved_images.write(str(project_dir), png(2))
    age(unsaved_images.path_for(str(project_dir), old), 8)
    return old, recent


def test_prune_all_prunes_every_project_and_no_project(tmp_path, monkeypatch):
    monkeypatch.setattr(Scene, "scenes_dir", classmethod(lambda cls: str(tmp_path)))
    folders = [tmp_path, tmp_path / "never-reopened", tmp_path / "other"]
    for folder in folders[1:]:
        folder.mkdir()
    (tmp_path / "loose-file.json").write_text("{}")
    made = [_old_and_recent(folder) for folder in folders]

    assert unsaved_images.prune_all() == 3

    for folder, (old, recent) in zip(folders, made):
        assert unsaved_images.path_for(str(folder), old) is None
        assert unsaved_images.path_for(str(folder), recent)


def test_prune_all_failures_are_logged_not_raised(tmp_path, monkeypatch):
    monkeypatch.setattr(Scene, "scenes_dir", classmethod(lambda cls: str(tmp_path)))
    (tmp_path / "broken").mkdir()
    (tmp_path / "fine").mkdir()
    old, _ = _old_and_recent(tmp_path / "fine")
    real_prune = unsaved_images.prune

    def prune(project_dir, *args, **kwargs):
        if project_dir.endswith("broken"):
            raise PermissionError("nope")
        return real_prune(project_dir, *args, **kwargs)

    monkeypatch.setattr(unsaved_images, "prune", prune)

    assert unsaved_images.prune_all() == 1
    assert unsaved_images.path_for(str(tmp_path / "fine"), old) is None


def test_prune_all_without_scenes_dir_is_a_no_op(tmp_path, monkeypatch):
    missing = tmp_path / "missing"
    monkeypatch.setattr(Scene, "scenes_dir", classmethod(lambda cls: str(missing)))
    assert unsaved_images.prune_all() == 0


def test_run_server_prunes_unsaved_images_at_start():
    import ast
    import pathlib

    import talemate.server.run as run

    tree = ast.parse(pathlib.Path(run.__file__).read_text())
    calls = [ast.unparse(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)]
    assert "migrate_scene_assets_to_library" in calls
    assert "unsaved_images.prune_all" in calls
