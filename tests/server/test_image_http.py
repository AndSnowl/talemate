import ast
import json
import os
import pathlib

import pytest

from talemate.server import image_http
from talemate.server.image_http import (
    asset_url,
    file_url,
    process_request,
    resolve_request,
)
from talemate.tale_mate import Scene

ASSET_ID = "a" * 64
PNG = b"\x89PNG\r\n\x1a\n" + b"fake-png-body"


@pytest.fixture
def scenes(tmp_path, monkeypatch):
    root = tmp_path / "scenes"
    assets = root / "demo" / "assets"
    assets.mkdir(parents=True)
    (assets / f"{ASSET_ID}.png").write_bytes(PNG)
    (assets / "library.json").write_text(
        json.dumps({"assets": {ASSET_ID: {"id": ASSET_ID, "file_type": "png"}}})
    )
    (root / "demo" / "demo.json").write_text("{}")
    (root / "demo" / "cover.png").write_bytes(PNG)
    monkeypatch.setattr(Scene, "scenes_dir", classmethod(lambda cls: str(root)))
    return root


def get(path, headers=None):
    return resolve_request(path, headers or {})


def test_asset_route_serves_png(scenes):
    result = get(asset_url("demo", ASSET_ID))
    assert result.status == 200
    assert pathlib.Path(result.body_path).read_bytes() == PNG
    assert result.headers["Content-Type"] == "image/png"
    assert "immutable" in result.headers["Cache-Control"]
    assert result.headers["Access-Control-Allow-Origin"] == "*"


def test_unknown_asset_id_is_404(scenes):
    assert get(f"/img/asset/demo/{'b' * 64}").status == 404


@pytest.mark.parametrize("bad", ["abc", "a" * 63, "A" * 64])
def test_bad_id_is_404(scenes, bad):
    assert get(f"/img/asset/demo/{bad}").status == 404


@pytest.mark.parametrize(
    "path",
    [
        "/img/file?path=../x.png",
        "/img/file?path=/etc/passwd",
        "/img/file?path=a%00.png",
        "/img/file?path=demo/../../x.png",
        f"/img/asset/../{ASSET_ID}",
        f"/img/asset/%2e%2e/{ASSET_ID}",
        f"/img/asset/demo%2F..%2Fdemo/{ASSET_ID}",
    ],
)
def test_traversal_is_404(scenes, tmp_path, path):
    (tmp_path / "x.png").write_bytes(PNG)
    assert get(path).status == 404


def test_non_image_is_404(scenes):
    assert get("/img/file?path=demo/demo.json").status == 404


def test_symlink_escape_is_404(scenes, tmp_path):
    outside = tmp_path / "outside.png"
    outside.write_bytes(PNG)
    os.symlink(outside, scenes / "demo" / "link.png")
    assert get("/img/file?path=demo/link.png").status == 404


def test_scenes_dir_itself_a_symlink_serves(tmp_path, monkeypatch, scenes):
    link = tmp_path / "scenes-link"
    os.symlink(scenes, link)
    monkeypatch.setattr(Scene, "scenes_dir", classmethod(lambda cls: str(link)))
    assert get("/img/file?path=demo/cover.png").status == 200
    assert get(asset_url("demo", ASSET_ID)).status == 200


def test_file_route_etag_and_304(scenes):
    first = get("/img/file?path=demo/cover.png")
    assert first.status == 200
    assert first.headers["Cache-Control"] == "no-cache"
    etag = first.headers["ETag"]
    st = os.stat(scenes / "demo" / "cover.png")
    assert etag == f'"{st.st_size}-{st.st_mtime_ns}"'
    second = get("/img/file?path=demo/cover.png", {"If-None-Match": etag})
    assert second.status == 304
    assert second.body_path is None


def test_file_route_with_version_is_immutable(scenes):
    result = get("/img/file?path=demo/cover.png&v=123")
    assert "immutable" in result.headers["Cache-Control"]


def test_unnamed_scene_project_underscore(scenes):
    assets = scenes / "assets"
    assets.mkdir()
    (assets / f"{ASSET_ID}.png").write_bytes(PNG)
    (assets / "library.json").write_text(
        json.dumps({"assets": {ASSET_ID: {"file_type": "png"}}})
    )
    result = get(asset_url("", ASSET_ID))
    assert result.status == 200
    assert pathlib.Path(result.body_path).read_bytes() == PNG


def test_url_helpers(scenes):
    assert asset_url("", ASSET_ID) == f"/img/asset/_/{ASSET_ID}"
    assert image_http.unsaved_url("", "x") == "/img/unsaved/_/x"
    url = file_url("demo/cover.png")
    assert url.startswith("/img/file?path=demo/cover.png&v=")
    assert get(url).status == 200
    assert file_url("demo/demo.json") is None
    assert file_url("../x.png") is None
    assert file_url(str(scenes / "demo" / "cover.png")) == url


def test_non_image_route_is_not_resolved(scenes):
    assert get("/other") is None


class _Request:
    def __init__(self, path):
        self.path = path
        self.headers = {}


@pytest.mark.asyncio
async def test_ws_path_continues_handshake(scenes):
    assert await process_request(None, _Request("/ws")) is None


@pytest.mark.asyncio
async def test_process_request_responses(scenes):
    ok = await process_request(None, _Request(asset_url("demo", ASSET_ID)))
    assert ok.status_code == 200
    assert ok.body == PNG
    assert ok.headers["Content-Length"] == str(len(PNG))
    missing = await process_request(None, _Request("/img/nope"))
    assert missing.status_code == 404
    assert missing.body == b""


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/", "/some/other", "/ws"])
async def test_non_image_paths_continue_handshake(scenes, path):
    assert await process_request(None, _Request(path)) is None


@pytest.mark.asyncio
async def test_unexpected_error_is_empty_404(scenes, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("boom")

    monkeypatch.setattr(image_http, "resolve_request", boom)
    response = await process_request(None, _Request("/img/file?path=x.png"))
    assert response.status_code == 404
    assert response.body == b""
    assert response.headers["Access-Control-Allow-Origin"] == "*"


def test_run_server_passes_process_request():
    import talemate.server.run as run

    tree = ast.parse(pathlib.Path(run.__file__).read_text())
    serve_calls = [
        n
        for n in ast.walk(tree)
        if isinstance(n, ast.Call)
        and isinstance(n.func, ast.Attribute)
        and n.func.attr == "serve"
    ]
    assert serve_calls
    assert any(k.arg == "process_request" for k in serve_calls[0].keywords)


# /img/unsaved/: generated images not saved yet (talemate.unsaved_images)


def wide_png(width=600, height=300) -> bytes:
    import io

    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (width, height), (200, 80, 40)).save(out, "PNG")
    return out.getvalue()


def test_unsaved_route_serves_png(scenes):
    from talemate import unsaved_images
    from talemate.server.image_http import unsaved_url

    image_id = unsaved_images.write(str(scenes / "demo"), PNG)
    result = get(unsaved_url("demo", image_id))
    assert result.status == 200
    assert pathlib.Path(result.body_path).read_bytes() == PNG
    assert result.headers["Content-Type"] == "image/png"
    assert result.headers["Cache-Control"] == image_http.IMMUTABLE
    assert result.headers["Access-Control-Allow-Origin"] == "*"


def test_unsaved_route_no_project(scenes):
    from talemate import unsaved_images
    from talemate.server.image_http import unsaved_url

    image_id = unsaved_images.write(str(scenes), PNG)
    assert unsaved_url("", image_id) == f"/img/unsaved/_/{image_id}"
    assert get(unsaved_url("", image_id)).status == 200


def test_unsaved_route_preview(scenes):
    from talemate import unsaved_images
    from talemate.server.image_previews import preview_path_for_asset

    image_id = unsaved_images.write(str(scenes / "demo"), wide_png())
    result = get(f"/img/unsaved/demo/{image_id}?w=256")
    assert result.status == 200
    assert result.headers["Content-Type"] == "image/webp"
    assert result.headers["Cache-Control"] == image_http.IMMUTABLE
    assert result.body_path == preview_path_for_asset(
        str(scenes / "demo"), image_id, 256
    )

    unsaved_images.discard(str(scenes / "demo"), image_id)
    assert not os.path.exists(result.body_path)


def test_unsaved_route_gone_is_404(scenes):
    from talemate import unsaved_images

    image_id = unsaved_images.write(str(scenes / "demo"), PNG)
    unsaved_images.discard(str(scenes / "demo"), image_id)
    assert get(f"/img/unsaved/demo/{image_id}").status == 404
    assert get(f"/img/unsaved/demo/{'b' * 64}").status == 404


def test_unsaved_route_after_save_serves_the_asset(scenes):
    # a replayed message still names the unsaved URL of an image saved since
    unsaved_dir = scenes / "demo" / "assets" / ".unsaved"
    unsaved_dir.mkdir()
    result = get(f"/img/unsaved/demo/{ASSET_ID}")
    assert result.status == 200
    assert pathlib.Path(result.body_path).read_bytes() == PNG


@pytest.mark.parametrize(
    "path",
    [
        "/img/unsaved/../" + "c" * 64,
        "/img/unsaved/%2e%2e/" + "c" * 64,
        "/img/unsaved/demo%2F..%2Fdemo/" + "c" * 64,
        "/img/unsaved/demo/" + "C" * 64,
        "/img/unsaved/demo/..%2Flibrary",
        "/img/unsaved/demo",
    ],
)
def test_unsaved_route_bad_paths_are_404(scenes, path):
    assert get(path).status == 404


def test_unsaved_symlink_escape_is_404(scenes, tmp_path):
    outside = tmp_path / "outside.png"
    outside.write_bytes(PNG)
    unsaved_dir = scenes / "demo" / "assets" / ".unsaved"
    unsaved_dir.mkdir(parents=True)
    (unsaved_dir / f"{'d' * 64}.png").symlink_to(outside)
    assert get(f"/img/unsaved/demo/{'d' * 64}").status == 404


def test_run_server_gives_slow_downloads_time():
    import talemate.server.run as run

    tree = ast.parse(pathlib.Path(run.__file__).read_text())
    [serve] = [
        n
        for n in ast.walk(tree)
        if isinstance(n, ast.Call)
        and isinstance(n.func, ast.Attribute)
        and n.func.attr == "serve"
    ]
    [open_timeout] = [k for k in serve.keywords if k.arg == "open_timeout"]
    assert ast.unparse(open_timeout.value) == "IMAGE_SEND_TIMEOUT"
    # 10 MB at 100 KB/s
    assert image_http.IMAGE_SEND_TIMEOUT >= 100


class _Connection:
    close_timeout = 10


async def test_image_reply_raises_close_timeout_and_closes(scenes):
    conn = _Connection()
    ok = await process_request(conn, _Request(asset_url("demo", ASSET_ID)))
    assert ok.headers["Connection"] == "close"
    assert conn.close_timeout == image_http.IMAGE_SEND_TIMEOUT

    conn = _Connection()
    missing = await process_request(conn, _Request("/img/nope"))
    assert missing.headers["Connection"] == "close"
    assert conn.close_timeout == 10
