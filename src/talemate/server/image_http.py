"""
Serve scene images over plain HTTP on the websocket port.

`process_request` is the `websockets.serve` hook: `/img/...` is answered
directly (unknown `/img/...` paths are 404), every other path returns None so
the WebSocket handshake continues as before. `resolve_request` holds all the
routing and path-safety logic. It is sync and may be slow (it reads
`library.json` and makes WebP previews when `w` is given), so the hook runs it
in a thread.
"""

import asyncio
import dataclasses
import json
import os
import re
import structlog
from collections.abc import Mapping
from http import HTTPStatus
from urllib.parse import parse_qs, quote, unquote, urlsplit

from websockets.datastructures import Headers
from websockets.http11 import Response

from PIL import Image

from talemate import unsaved_images
from talemate.scene_assets import get_media_type_from_file_path
from talemate.server.image_previews import (
    ensure_preview,
    preview_path_for_asset,
    preview_path_for_file,
    shown_width,
    snap_width,
)
from talemate.tale_mate import Scene

log = structlog.get_logger("talemate.server.image_http")

__all__ = [
    "ImageResult",
    "asset_url",
    "unsaved_url",
    "file_url",
    "project_dir",
    "resolve_request",
    "process_request",
]

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
ASSET_ID_RE = re.compile(r"^[0-9a-f]{64}$")
NO_PROJECT = "_"

IMMUTABLE = "public, max-age=31536000, immutable"
NO_CACHE = "no-cache"

# Seconds a reply may take to reach the client. websockets sends a
# process_request reply inside the opening handshake: it is cut off when the
# server's `open_timeout` (run.py passes this) or the connection's
# `close_timeout` (set below for an image) runs out, 10 s each by default.
# 180 s lets a 10 MB original through at ~60 KB/s (a slow phone link).
IMAGE_SEND_TIMEOUT = 180


@dataclasses.dataclass
class ImageResult:
    status: int
    headers: dict[str, str]
    body_path: str | None = None


def _project_segment(project: str) -> str:
    return quote(project or NO_PROJECT, safe="")


def asset_url(project: str, asset_id: str) -> str:
    return f"/img/asset/{_project_segment(project)}/{asset_id}"


def unsaved_url(project: str, image_id: str) -> str:
    return f"/img/unsaved/{_project_segment(project)}/{image_id}"


def project_dir(project: str) -> str:
    """Directory holding `assets/` for a project; `_` means the scenes dir."""
    scenes_dir = Scene.scenes_dir()
    if project == NO_PROJECT:
        return scenes_dir
    return os.path.join(scenes_dir, project)


def _is_image_file(path: str) -> bool:
    if os.path.splitext(path)[1].lower() not in IMAGE_EXTENSIONS:
        return False
    try:
        return get_media_type_from_file_path(path).startswith("image/")
    except ValueError:
        return False


def _safe_real_path(path: str) -> str | None:
    """
    Real path of `path` if it is an existing image file inside the scenes
    directory (after resolving symlinks), else None.
    """
    root = os.path.realpath(Scene.scenes_dir())
    real = os.path.realpath(path)
    if os.path.commonpath([root, real]) != root or real == root:
        return None
    if not os.path.isfile(real) or not _is_image_file(real):
        return None
    return real


def _etag(real_path: str) -> str:
    st = os.stat(real_path)
    return f'"{st.st_size}-{st.st_mtime_ns}"'


def file_url(path: str) -> str | None:
    """URL for an image file by path (absolute or relative to scenes_dir)."""
    try:
        if "\x00" in path:
            return None
        root = os.path.realpath(Scene.scenes_dir())
        candidate = path if os.path.isabs(path) else os.path.join(root, path)
        real = _safe_real_path(candidate)
        if real is None:
            return None
        rel = os.path.relpath(real, root).replace(os.sep, "/")
        mtime = os.stat(real).st_mtime_ns
    except OSError:
        return None
    return f"/img/file?path={quote(rel, safe='/')}&v={mtime}"


def _not_found() -> ImageResult:
    return ImageResult(404, {"Access-Control-Allow-Origin": "*"}, None)


def _preview_width(query: dict[str, list[str]], real: str) -> int | None:
    """Snapped preview width for `?w=`, None when the original is served."""
    try:
        w = int((query.get("w") or [""])[0])
    except ValueError:
        return None
    if w <= 0:
        return None
    try:
        with Image.open(real) as im:
            return snap_width(w, shown_width(im))
    except (OSError, ValueError):
        return None


def _try_preview(real: str, dest: str, width: int) -> str | None:
    """
    The preview of `real` at `dest`, None when it cannot be made (a corrupt
    or unreadable source): the original is served instead, so the page does
    not take an image that exists for gone.
    """
    try:
        return ensure_preview(real, dest, width)
    except Exception as exc:
        log.warning("image preview failed", path=real, width=width, error=str(exc))
        return None


def _ok(
    real: str,
    cache: str,
    etag: str | None,
    headers: Mapping[str, str],
    media_type: str | None = None,
):
    out = {
        "Content-Type": media_type or get_media_type_from_file_path(real),
        "Cache-Control": cache,
        "Access-Control-Allow-Origin": "*",
    }
    if etag:
        out["ETag"] = etag
        if headers.get("If-None-Match") == etag:
            return ImageResult(304, out, None)
    return ImageResult(200, out, real)


def _valid_project(project: str) -> bool:
    return (
        bool(project)
        and project not in (".", "..")
        and not any(c in project for c in ("/", "\\", "\x00"))
    )


def _resolve_asset(
    project: str, asset_id: str, query: dict[str, list[str]], headers
) -> ImageResult | None:
    if not _valid_project(project) or not ASSET_ID_RE.match(asset_id):
        return None
    assets_dir = os.path.join(project_dir(project), "assets")
    try:
        with open(os.path.join(assets_dir, "library.json"), encoding="utf-8") as f:
            entry = json.load(f).get("assets", {}).get(asset_id)
        if not isinstance(entry, dict):
            return None
        file_type = str(entry.get("file_type", "")).lstrip(".")
        if not file_type or "/" in file_type or "\\" in file_type:
            return None
        real = _safe_real_path(os.path.join(assets_dir, f"{asset_id}.{file_type}"))
    except (OSError, ValueError, AttributeError):
        return None
    if real is None:
        return None
    return _serve_by_id(real, project, asset_id, query, headers)


def _serve_by_id(
    real: str, project: str, image_id: str, query: dict[str, list[str]], headers
) -> ImageResult:
    """An asset or unsaved image: immutable, previews keyed by its id."""
    width = _preview_width(query, real)
    preview = None
    if width is not None:
        dest = preview_path_for_asset(project_dir(project), image_id, width)
        preview = _try_preview(real, dest, width)
    if preview is None:
        return _ok(real, IMMUTABLE, None, headers)
    return _ok(preview, IMMUTABLE, None, headers, "image/webp")


def _resolve_unsaved(
    project: str, image_id: str, query: dict[str, list[str]], headers
) -> ImageResult | None:
    if not _valid_project(project) or not ASSET_ID_RE.match(image_id):
        return None
    try:
        path = unsaved_images.path_for(project_dir(project), image_id)
        real = _safe_real_path(path) if path else None
    except (OSError, ValueError):
        return None
    if real is None:
        # saved since the URL was handed out (a replayed message): the asset
        # has the same id and bytes
        return _resolve_asset(project, image_id, query, headers)
    return _serve_by_id(real, project, image_id, query, headers)


def _resolve_file(query: dict[str, list[str]], headers) -> ImageResult | None:
    rel = (query.get("path") or [""])[0]
    if (
        not rel
        or "\x00" in rel
        or os.path.isabs(rel)
        or "\\" in rel
        or ".." in rel.split("/")
    ):
        return None
    try:
        real = _safe_real_path(os.path.join(Scene.scenes_dir(), rel))
        if real is None:
            return None
        etag = _etag(real)
    except OSError:
        return None
    cache = IMMUTABLE if query.get("v") else NO_CACHE
    width = _preview_width(query, real)
    preview = None
    if width is not None:
        root = os.path.realpath(Scene.scenes_dir())
        preview = _try_preview(
            real,
            preview_path_for_file(
                os.path.relpath(real, root), os.stat(real).st_mtime_ns, width
            ),
            width,
        )
    if preview is None:
        return _ok(real, cache, etag, headers)
    # the ETag is the source file's, so a changed source busts the cache
    return _ok(preview, cache, etag, headers, "image/webp")


def resolve_request(
    path_and_query: str, headers: Mapping[str, str]
) -> ImageResult | None:
    """
    Route an image request. Returns None when the path is not an image route;
    otherwise an ImageResult (404 on any failure, without detail).
    """
    parts = urlsplit(path_and_query)
    segments = parts.path.split("/")
    # ["", "img", kind, ...]
    if len(segments) < 3 or segments[0] != "" or segments[1] != "img":
        return None

    query = parse_qs(parts.query)
    result = None
    kind = segments[2]
    if kind == "asset" and len(segments) == 5:
        result = _resolve_asset(
            unquote(segments[3]), unquote(segments[4]), query, headers
        )
    elif kind == "unsaved" and len(segments) == 5:
        result = _resolve_unsaved(
            unquote(segments[3]), unquote(segments[4]), query, headers
        )
    elif kind == "file" and len(segments) == 3:
        result = _resolve_file(query, headers)
    return result or _not_found()


async def process_request(connection, request):
    """
    `websockets.serve` hook: answer `/img/...` requests, let everything else
    continue with the WebSocket handshake as before.
    """
    path = urlsplit(request.path).path
    if path.split("/")[1:2] != ["img"]:
        return None

    try:
        result, body = await asyncio.to_thread(_answer, request.path, request.headers)
    except Exception:
        log.exception("image request failed", path=request.path)
        result = _not_found()
        body = b""

    headers = Headers(result.headers)
    headers["Content-Length"] = str(len(body))
    # websockets closes the connection after any process_request reply
    headers["Connection"] = "close"
    if body and connection is not None:
        connection.close_timeout = IMAGE_SEND_TIMEOUT
    status = HTTPStatus(result.status)
    return Response(status.value, status.phrase, headers, body)


def _answer(path: str, headers) -> tuple[ImageResult, bytes]:
    result = resolve_request(path, headers) or _not_found()
    body = _read(result.body_path) if result.body_path else b""
    return result, body


def _read(path: str) -> bytes:
    with open(path, "rb") as f:
        return f.read()
