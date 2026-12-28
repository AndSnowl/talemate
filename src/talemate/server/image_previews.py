"""
WebP previews of scene images, made once and kept on disk.

Asset previews live in `<project>/assets/.previews/<asset_id>-<w>.webp`; previews
of other image files in `<scenes_dir>/.previews/`, keyed by path hash and
mtime so a changed source gets a new preview. Everything here is sync and
slow (Pillow): callers run it in a thread.
"""

import hashlib
import os
import uuid

from PIL import Image

__all__ = [
    "PREVIEW_WIDTHS",
    "PREVIEWS_DIR",
    "snap_width",
    "preview_path_for_asset",
    "preview_path_for_file",
    "ensure_preview",
    "delete_asset_previews",
]

PREVIEW_WIDTHS = (256, 512, 1024)
PREVIEWS_DIR = ".previews"
QUALITY = 80



def snap_width(w: int, original_width: int) -> int | None:
    """
    Round `w` up to the next preview width. None when the original should be
    served (the snapped width would not be smaller than the original).
    """
    snapped = next((p for p in PREVIEW_WIDTHS if w <= p), None)
    if snapped is None or snapped >= original_width:
        return None
    return snapped


def preview_path_for_asset(project_dir: str, asset_id: str, w: int) -> str:
    return os.path.join(project_dir, "assets", PREVIEWS_DIR, f"{asset_id}-{w}.webp")


def preview_path_for_file(relpath: str, mtime_ns: int, w: int) -> str:
    from talemate.tale_mate import Scene

    digest = hashlib.sha256(relpath.encode("utf-8")).hexdigest()[:32]
    return os.path.join(
        Scene.scenes_dir(), PREVIEWS_DIR, f"{digest}-{mtime_ns}-{w}.webp"
    )


def ensure_preview(src: str, dest: str, w: int) -> str:
    """Make the preview of `src` at `dest` if missing; returns `dest`."""
    if os.path.isfile(dest):
        return dest

    os.makedirs(os.path.dirname(dest), exist_ok=True)
    tmp = f"{dest}.{uuid.uuid4().hex}.tmp"
    try:
        with Image.open(src) as im:
            im.thumbnail((w, 1_000_000))
            if im.mode not in ("RGB", "RGBA"):
                im = im.convert("RGBA" if "transparency" in im.info else "RGB")
            im.save(tmp, "WEBP", quality=QUALITY)
        os.replace(tmp, dest)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return dest


def delete_asset_previews(assets_dir: str, asset_id: str) -> None:
    previews = os.path.join(assets_dir, PREVIEWS_DIR)
    try:
        names = os.listdir(previews)
    except OSError:
        return
    prefix = f"{asset_id}-"
    for name in names:
        if name.startswith(prefix):
            try:
                os.remove(os.path.join(previews, name))
            except OSError:
                pass
