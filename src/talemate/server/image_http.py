"""
Serve scene images over plain HTTP on the websocket port.

`process_request` is the `websockets.serve` hook: `/ws` continues with the
WebSocket handshake, `/img/...` is answered directly, anything else is 404.
`resolve_request` holds all the routing and path-safety logic and is pure
(no I/O beyond reading `library.json` and stat'ing files) so it can be tested
without a server.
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

from talemate.scene_assets import get_media_type_from_file_path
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


def _ok(real: str, cache: str, etag: str | None, headers: Mapping[str, str]):
    out = {
        "Content-Type": get_media_type_from_file_path(real),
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


def _resolve_asset(project: str, asset_id: str, headers) -> ImageResult | None:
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
    return _ok(real, IMMUTABLE, None, headers)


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
    return _ok(real, cache, etag, headers)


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
        result = _resolve_asset(unquote(segments[3]), unquote(segments[4]), headers)
    elif kind == "file" and len(segments) == 3:
        result = _resolve_file(query, headers)
    # `w` (preview width) is accepted but previews are not made yet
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
        result = resolve_request(request.path, request.headers) or _not_found()
        body = b""
        if result.body_path:
            body = await asyncio.to_thread(_read, result.body_path)
    except Exception:
        log.exception("image request failed", path=request.path)
        result = _not_found()
        body = b""

    headers = Headers(result.headers)
    headers["Content-Length"] = str(len(body))
    status = HTTPStatus(result.status)
    return Response(status.value, status.phrase, headers, body)


def _read(path: str) -> bytes:
    with open(path, "rb") as f:
        return f.read()
