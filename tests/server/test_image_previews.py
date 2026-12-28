import json
import os
import shutil
import threading

import pytest
from PIL import Image

from talemate.server.image_http import asset_url, file_url, resolve_request
from talemate.server.image_previews import (
    delete_asset_previews,
    ensure_preview,
    preview_path_for_asset,
    preview_path_for_file,
    snap_width,
)
from talemate.tale_mate import Scene

ASSET_ID = "c" * 64


def make_png(path, size=(832, 1216)):
    Image.new("RGB", size, (200, 30, 30)).save(path, "PNG")


@pytest.mark.parametrize(
    "w,orig,expected",
    [
        (100, 2000, 256),
        (256, 2000, 256),
        (300, 2000, 512),
        (1500, 2000, None),
        (512, 400, None),
    ],
)
def test_snap_width(w, orig, expected):
    assert snap_width(w, orig) == expected


def test_preview_is_webp_and_sized(tmp_path):
    src = tmp_path / "a.png"
    make_png(src)
    dest = tmp_path / "out" / "p.webp"
    ensure_preview(str(src), str(dest), 512)
    with Image.open(dest) as im:
        assert im.format == "WEBP"
        assert im.width == 512
        assert abs(im.height - 749) <= 1


def test_preview_cached_on_disk(tmp_path):
    src = tmp_path / "a.png"
    make_png(src)
    dest = tmp_path / "p.webp"
    ensure_preview(str(src), str(dest), 256)
    before = os.stat(dest).st_mtime_ns
    ensure_preview(str(src), str(dest), 256)
    assert os.stat(dest).st_mtime_ns == before


def test_concurrent_preview_writes_atomic(tmp_path):
    src = tmp_path / "a.png"
    make_png(src)
    dest = tmp_path / "pv" / "p.webp"
    errors = []

    def run():
        try:
            ensure_preview(str(src), str(dest), 256)
        except Exception as exc:  # pragma: no cover
            errors.append(exc)

    threads = [threading.Thread(target=run) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors
    assert os.listdir(dest.parent) == ["p.webp"]
    with Image.open(dest) as im:
        im.load()
        assert im.format == "WEBP"


@pytest.fixture
def scenes(tmp_path, monkeypatch):
    root = tmp_path / "scenes"
    assets = root / "demo" / "assets"
    assets.mkdir(parents=True)
    make_png(assets / f"{ASSET_ID}.png")
    (assets / "library.json").write_text(
        json.dumps({"assets": {ASSET_ID: {"id": ASSET_ID, "file_type": "png"}}})
    )
    make_png(root / "demo" / "cover.png")
    monkeypatch.setattr(Scene, "scenes_dir", classmethod(lambda cls: str(root)))
    return root


def test_route_serves_preview(scenes):
    result = resolve_request(asset_url("demo", ASSET_ID) + "?w=512", {})
    assert result.status == 200
    assert result.headers["Content-Type"] == "image/webp"
    assert "immutable" in result.headers["Cache-Control"]
    assert result.body_path == preview_path_for_asset(
        str(scenes / "demo"), ASSET_ID, 512
    )
    with Image.open(result.body_path) as im:
        assert im.width == 512


def test_route_original_when_w_exceeds_width(scenes):
    result = resolve_request(asset_url("demo", ASSET_ID) + "?w=1024", {})
    assert result.headers["Content-Type"] == "image/png"


def test_route_bad_w_is_original(scenes):
    result = resolve_request(asset_url("demo", ASSET_ID) + "?w=abc", {})
    assert result.headers["Content-Type"] == "image/png"


def test_file_route_preview(scenes):
    url = file_url("demo/cover.png")
    result = resolve_request(url + "&w=256", {})
    assert result.headers["Content-Type"] == "image/webp"
    assert "immutable" in result.headers["Cache-Control"]
    assert os.path.dirname(result.body_path) == str(scenes / ".previews")


def test_file_route_preview_without_v_uses_source_etag(scenes):
    first = resolve_request("/img/file?path=demo/cover.png&w=256", {})
    assert first.headers["Cache-Control"] == "no-cache"
    etag = first.headers["ETag"]
    again = resolve_request(
        "/img/file?path=demo/cover.png&w=256", {"If-None-Match": etag}
    )
    assert again.status == 304
    make_png(scenes / "demo" / "cover.png", (900, 900))
    os.utime(scenes / "demo" / "cover.png", ns=(1, 1))
    changed = resolve_request("/img/file?path=demo/cover.png&w=256", {})
    assert changed.headers["ETag"] != etag
    with Image.open(changed.body_path) as im:
        assert im.width == 256 and im.height == 256


def test_file_preview_path_changes_with_mtime():
    assert preview_path_for_file("a/b.png", 1, 256) != preview_path_for_file(
        "a/b.png", 2, 256
    )


def test_delete_asset_previews(tmp_path):
    pv = tmp_path / ".previews"
    pv.mkdir()
    for name in (f"{ASSET_ID}-256.webp", f"{ASSET_ID}-512.webp", "other-256.webp"):
        (pv / name).write_bytes(b"x")
    delete_asset_previews(str(tmp_path), ASSET_ID)
    assert os.listdir(pv) == ["other-256.webp"]
    delete_asset_previews(str(tmp_path / "missing"), ASSET_ID)


async def test_remove_asset_deletes_previews(scene):
    a = await scene.assets.add_asset(b"x", "png", "image/png")
    pv = os.path.join(scene.assets.asset_directory, ".previews")
    os.makedirs(pv, exist_ok=True)
    mine = os.path.join(pv, f"{a.id}-256.webp")
    other = os.path.join(pv, "keep-256.webp")
    for p in (mine, other):
        open(p, "wb").write(b"x")
    scene.assets.remove_asset(a.id)
    try:
        assert not os.path.exists(mine)
        assert os.path.exists(other)
    finally:
        os.remove(other)


def test_copy_ignore_skips_previews_and_unsaved(tmp_path):
    from talemate.export import ASSET_COPY_IGNORE

    src = tmp_path / "assets"
    for d in (".previews", ".unsaved", "keep"):
        (src / d).mkdir(parents=True)
        (src / d / "f").write_text("x")
    shutil.copytree(src, tmp_path / "dest", ignore=ASSET_COPY_IGNORE)
    assert sorted(os.listdir(tmp_path / "dest")) == ["keep"]


async def test_process_request_makes_preview_off_loop(scenes):
    from types import SimpleNamespace

    from talemate.server.image_http import process_request

    req = SimpleNamespace(path=asset_url("demo", ASSET_ID) + "?w=256", headers={})
    resp = await process_request(None, req)
    assert resp.status_code == 200
    assert resp.headers["Content-Type"] == "image/webp"
    assert resp.body[:4] == b"RIFF"


def test_preview_applies_exif_orientation(tmp_path):
    # stored wide; orientation 6 means it is shown rotated a quarter turn (tall)
    src = tmp_path / "phone.jpg"
    im = Image.new("RGB", (1200, 600), (200, 30, 30))
    exif = Image.Exif()
    exif[0x0112] = 6
    im.save(src, "JPEG", exif=exif)
    dest = tmp_path / "p.webp"
    ensure_preview(str(src), str(dest), 256)
    with Image.open(dest) as out:
        assert out.width == 256
        assert out.height == 512


def test_route_snaps_against_the_shown_width(scenes):
    # 1200 wide as stored but 600 wide as shown: w=1024 is the original
    src = scenes / "demo" / "phone.jpg"
    im = Image.new("RGB", (1200, 600), (200, 30, 30))
    exif = Image.Exif()
    exif[0x0112] = 6
    im.save(src, "JPEG", exif=exif)
    result = resolve_request("/img/file?path=demo/phone.jpg&w=1024", {})
    assert result.headers["Content-Type"] == "image/jpeg"
    result = resolve_request("/img/file?path=demo/phone.jpg&w=512", {})
    with Image.open(result.body_path) as out:
        assert (out.width, out.height) == (512, 1024)


@pytest.mark.parametrize("mode", ["LA", "P"])
def test_preview_keeps_transparency(tmp_path, mode):
    src = tmp_path / f"{mode}.png"
    im = Image.new("LA", (800, 400), (120, 255))
    im.paste((120, 0), (0, 0, 400, 400))  # left half transparent
    if mode == "P":
        im = im.convert("RGBA").convert("P")
        im.info["transparency"] = im.getpixel((0, 0))
    im.save(src, "PNG")
    with Image.open(src) as check:
        assert check.mode == mode
    dest = tmp_path / "p.webp"
    ensure_preview(str(src), str(dest), 256)
    with Image.open(dest) as out:
        assert out.mode == "RGBA"
        assert out.getpixel((10, 64))[3] == 0
        assert out.getpixel((250, 64))[3] == 255


def _truncate(path):
    # the header still reads (so ?w is honoured) but decoding fails
    data = path.read_bytes()
    path.write_bytes(data[: len(data) // 3])


def test_unreadable_asset_serves_the_original(scenes):
    src = scenes / "demo" / "assets" / f"{ASSET_ID}.png"
    _truncate(src)
    result = resolve_request(asset_url("demo", ASSET_ID) + "?w=256", {})
    assert result.status == 200
    assert result.headers["Content-Type"] == "image/png"
    assert result.body_path == str(src)


def test_unreadable_file_serves_the_original(scenes):
    src = scenes / "demo" / "cover.png"
    _truncate(src)
    result = resolve_request(file_url("demo/cover.png") + "&w=256", {})
    assert result.status == 200
    assert result.headers["Content-Type"] == "image/png"
    assert result.body_path == str(src)
