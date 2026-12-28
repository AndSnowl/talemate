"""
image_http.process_request on a real `websockets.serve` socket: a full-size
image must reach a slow reader whole, and plain /img replies carry CORS.
"""

import asyncio
import hashlib
import json
import os
import socket
import time

import pytest
import websockets
from websockets.asyncio.client import connect

from talemate.server import image_http
from talemate.tale_mate import Scene

BODY_SIZE = 2 * 1024 * 1024
# the reader takes ~1 s for the body; the scaled-down timeouts are 0.3 s
READ_RATE = 2 * 1024 * 1024
SHORT = 0.3
LONG = 30


@pytest.fixture
def big_asset(tmp_path, monkeypatch):
    root = tmp_path / "scenes"
    assets = root / "demo" / "assets"
    assets.mkdir(parents=True)
    body = b"\x89PNG\r\n\x1a\n" + os.urandom(BODY_SIZE)
    asset_id = hashlib.sha256(body).hexdigest()
    (assets / f"{asset_id}.png").write_bytes(body)
    (assets / "library.json").write_text(
        json.dumps({"assets": {asset_id: {"id": asset_id, "file_type": "png"}}})
    )
    (root / "demo" / "cover.png").write_bytes(body[:1000])
    monkeypatch.setattr(Scene, "scenes_dir", classmethod(lambda cls: str(root)))
    return asset_id, body


def _listening_socket() -> socket.socket:
    # a small send buffer (inherited by accepted sockets) keeps the kernel
    # from holding most of the body, so a cut-off shows
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 32 * 1024)
    sock.bind(("127.0.0.1", 0))
    return sock


async def _serve(open_timeout: float):
    async def handler(ws):
        await ws.wait_closed()

    sock = _listening_socket()
    server = await websockets.serve(
        handler,
        sock=sock,
        process_request=image_http.process_request,
        open_timeout=open_timeout,
        # the library default (10 s), scaled down like open_timeout
        close_timeout=SHORT,
    )
    return server, sock.getsockname()[1]


def _http_get(port: int, path: str, headers=None, rate: int | None = None):
    """Raw HTTP/1.1 GET; returns (status line, headers dict, body bytes)."""
    s = socket.create_connection(("127.0.0.1", port))
    s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 128 * 1024)
    s.settimeout(LONG)
    extra = "".join(f"{k}: {v}\r\n" for k, v in (headers or {}).items())
    s.sendall(f"GET {path} HTTP/1.1\r\nHost: x\r\n{extra}\r\n".encode())
    data = bytearray()
    try:
        while True:
            try:
                chunk = s.recv(4096)
            except ConnectionResetError:
                break
            if not chunk:
                break
            data += chunk
            if rate:
                time.sleep(len(chunk) / rate)
    finally:
        s.close()
    head, _, body = bytes(data).partition(b"\r\n\r\n")
    lines = head.decode("latin-1").split("\r\n")
    parsed = {}
    for line in lines[1:]:
        key, _, value = line.partition(":")
        parsed[key.strip().lower()] = value.strip()
    return lines[0], parsed, body


async def _slow_download(asset_id: str, open_timeout: float):
    server, port = await _serve(open_timeout)
    try:
        return await asyncio.to_thread(
            _http_get, port, f"/img/asset/demo/{asset_id}", None, READ_RATE
        )
    finally:
        server.close()
        await server.wait_closed()


async def test_library_timeouts_cut_a_slow_download(big_asset, monkeypatch):
    """Control: with the library's timeouts (scaled down) the body is cut."""
    asset_id, body = big_asset
    monkeypatch.setattr(image_http, "IMAGE_SEND_TIMEOUT", SHORT)

    status, _, received = await _slow_download(asset_id, open_timeout=SHORT)

    assert status.startswith("HTTP/1.1 200")
    assert len(received) < len(body)


async def test_slow_download_arrives_whole(big_asset, monkeypatch):
    """With run.py's open_timeout and the hook's close_timeout it completes."""
    asset_id, body = big_asset
    monkeypatch.setattr(image_http, "IMAGE_SEND_TIMEOUT", LONG)

    status, headers, received = await _slow_download(
        asset_id, open_timeout=image_http.IMAGE_SEND_TIMEOUT
    )

    assert status.startswith("HTTP/1.1 200")
    assert headers["content-length"] == str(len(body))
    assert len(received) == len(body)
    assert received == body
    assert headers["connection"].lower() == "close"


async def test_304_and_404_carry_cors(big_asset):
    server, port = await _serve(LONG)
    try:
        status, first, _ = await asyncio.to_thread(
            _http_get, port, "/img/file?path=demo/cover.png"
        )
        assert status.startswith("HTTP/1.1 200")
        status, headers, body = await asyncio.to_thread(
            _http_get,
            port,
            "/img/file?path=demo/cover.png",
            {"If-None-Match": first["etag"]},
        )
        assert status.startswith("HTTP/1.1 304")
        assert headers["access-control-allow-origin"] == "*"
        assert headers["connection"].lower() == "close"
        assert body == b""

        status, headers, body = await asyncio.to_thread(
            _http_get, port, "/img/asset/demo/" + "b" * 64
        )
        assert status.startswith("HTTP/1.1 404")
        assert headers["access-control-allow-origin"] == "*"
        assert headers["connection"].lower() == "close"
        assert body == b""
    finally:
        server.close()
        await server.wait_closed()


async def test_other_paths_still_open_a_websocket(big_asset):
    async def echo(ws):
        async for message in ws:
            await ws.send(message)

    sock = _listening_socket()
    async with websockets.serve(
        echo,
        sock=sock,
        process_request=image_http.process_request,
        open_timeout=LONG,
    ):
        port = sock.getsockname()[1]
        async with connect(f"ws://127.0.0.1:{port}/ws") as ws:
            await ws.send("hello")
            assert await asyncio.wait_for(ws.recv(), 5) == "hello"
