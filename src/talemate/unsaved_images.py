"""
Generated images the user has not saved yet, kept on disk so the page can load
them over HTTP and they survive a backend restart.

They live in `<project>/assets/.unsaved/<id>.<ext>`; the id is the SHA-256 of
the content, like a scene asset's, so saving one makes an asset with the same
id. Their previews share `assets/.previews/` with the assets (same id, same
bytes). Kept: the newest `keep` per project, none older than `max_age_days`.
"""

import asyncio
import hashlib
import io
import os
import re
import time
import uuid
from typing import TYPE_CHECKING

import structlog
from PIL import Image

from talemate.server.image_previews import delete_asset_previews

if TYPE_CHECKING:
    from talemate.scene_assets import Asset, AssetMeta
    from talemate.tale_mate import Scene

__all__ = [
    "UNSAVED_DIR",
    "write",
    "path_for",
    "prune",
    "prune_all",
    "discard",
    "project_dir_for",
    "locate",
    "reference_path",
    "discard_for_scene",
    "promote",
]

log = structlog.get_logger("talemate.unsaved_images")

UNSAVED_DIR = ".unsaved"
EXTENSIONS = ("png", "jpg", "jpeg", "webp", "gif")
KEEP = 50
MAX_AGE_DAYS = 7

_ID_RE = re.compile(r"^[0-9a-f]{64}$")
_FILE_RE = re.compile(r"^([0-9a-f]{64})\.(" + "|".join(EXTENSIONS) + r")$")


def _assets_dir(project_dir: str) -> str:
    return os.path.join(project_dir, "assets")


def _unsaved_dir(project_dir: str) -> str:
    return os.path.join(_assets_dir(project_dir), UNSAVED_DIR)


def write(project_dir: str, data: bytes, ext: str = "png") -> str:
    """Store `data`; returns its id. Writing the same bytes again keeps one file."""
    ext = ext.lower().lstrip(".")
    if ext not in EXTENSIONS:
        raise ValueError(f"not an image extension: {ext}")
    image_id = hashlib.sha256(data).hexdigest()
    folder = _unsaved_dir(project_dir)
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{image_id}.{ext}")
    if os.path.isfile(path):
        # the same picture again counts as the newest
        os.utime(path)
    else:
        tmp = f"{path}.{uuid.uuid4().hex}.tmp"
        try:
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
    prune(project_dir)
    return image_id


def path_for(project_dir: str, image_id: str) -> str | None:
    """Path of the unsaved image `image_id`, None if the id is bad or it is gone."""
    if not isinstance(image_id, str) or not _ID_RE.match(image_id):
        return None
    folder = _unsaved_dir(project_dir)
    for ext in EXTENSIONS:
        path = os.path.join(folder, f"{image_id}.{ext}")
        if os.path.isfile(path):
            return path
    return None


def _remove(project_dir: str, path: str, image_id: str) -> bool:
    try:
        os.remove(path)
    except OSError:
        return False
    delete_asset_previews(_assets_dir(project_dir), image_id)
    return True


def prune(project_dir: str, keep: int = KEEP, max_age_days: int = MAX_AGE_DAYS) -> int:
    """Drop all but the newest `keep` and anything older than `max_age_days`."""
    folder = _unsaved_dir(project_dir)
    try:
        names = os.listdir(folder)
    except OSError:
        return 0
    entries = []
    for name in names:
        match = _FILE_RE.match(name)
        if not match:
            continue
        path = os.path.join(folder, name)
        try:
            mtime = os.stat(path).st_mtime
        except OSError:
            continue
        entries.append((mtime, name, path, match.group(1)))
    entries.sort(reverse=True)
    cutoff = time.time() - max_age_days * 86400
    removed = 0
    for index, (mtime, _, path, image_id) in enumerate(entries):
        if index >= keep or mtime < cutoff:
            removed += _remove(project_dir, path, image_id)
    if removed:
        log.debug("unsaved images pruned", project_dir=project_dir, removed=removed)
    return removed


def prune_all() -> int:
    """
    Prune every project's unsaved images and those made without a scene, so
    a project never reopened does not keep them past `MAX_AGE_DAYS`. Run once
    at server start; a folder that fails is logged and skipped.
    """
    from talemate.tale_mate import Scene

    root = Scene.scenes_dir()
    try:
        folders = [root] + [entry.path for entry in os.scandir(root) if entry.is_dir()]
    except OSError as exc:
        log.warning("unsaved images: cannot list scenes", root=root, error=str(exc))
        return 0
    removed = 0
    for folder in folders:
        try:
            removed += prune(folder)
        except Exception as exc:
            log.warning("unsaved images: prune failed", folder=folder, error=str(exc))
    return removed


def discard(project_dir: str, image_id: str) -> bool:
    """Delete an unsaved image and its previews; False if there was none."""
    path = path_for(project_dir, image_id)
    if path is None:
        return False
    return _remove(project_dir, path, image_id)


def project_dir_for(scene: "Scene | None") -> str:
    """The folder holding `assets/` for `scene`; the scenes dir without one."""
    from talemate.tale_mate import Scene

    if scene is None:
        return Scene.scenes_dir()
    return os.path.join(Scene.scenes_dir(), scene.project_name)


def _folders(scene: "Scene | None") -> list[str]:
    """
    Where the unsaved images the page can name while in `scene` live: the
    scene's own, and those made while no scene was loaded (the scenes dir).
    """
    from talemate.tale_mate import Scene

    return list(dict.fromkeys((project_dir_for(scene), Scene.scenes_dir())))


def locate(scene: "Scene | None", image_id: str) -> str | None:
    """Path of the unsaved image `image_id` as seen from `scene`."""
    for folder in _folders(scene):
        path = path_for(folder, image_id)
        if path:
            return path
    return None


def reference_path(scene: "Scene | None", image_id: str) -> str | None:
    """
    The file an unsaved id names as a generation reference: the unsaved
    image, or the asset it was saved as since (same id, same bytes).
    """
    path = locate(scene, image_id)
    if path or scene is None or not isinstance(image_id, str):
        return path
    if scene.assets.validate_asset_id(image_id):
        return scene.assets.asset_path(image_id)
    return None


def discard_for_scene(scene: "Scene | None", image_id: str) -> bool:
    """`discard` the unsaved image `image_id` as seen from `scene`."""
    return any(discard(folder, image_id) for folder in _folders(scene))


async def promote(scene: "Scene", image_id: str, meta: "AssetMeta") -> "Asset":
    """
    Add the unsaved image to the scene's library (the asset id is the unsaved
    id) and delete the unsaved file. Its previews stay: they are the asset's.
    Promoting an id that is already in the library returns that asset.
    """
    from talemate.scene_assets import get_media_type_from_extension

    path = locate(scene, image_id)
    if path is None:
        if isinstance(image_id, str) and scene.assets.validate_asset_id(image_id):
            return scene.assets.get_asset(image_id)
        raise FileNotFoundError(f"unsaved image {image_id} is no longer available")
    data = await asyncio.to_thread(_read, path)
    ext = os.path.splitext(path)[1].lstrip(".")
    asset = await scene.assets.add_asset(
        data, ext, get_media_type_from_extension(ext), meta
    )
    try:
        with Image.open(io.BytesIO(data)) as img:
            asset.meta.set_dimensions(*img.size)
    except Exception as e:
        log.warning("unsaved image dimensions unknown", error=str(e))
    try:
        os.remove(path)
    except OSError:
        pass
    return asset


def _read(path: str) -> bytes:
    with open(path, "rb") as f:
        return f.read()
