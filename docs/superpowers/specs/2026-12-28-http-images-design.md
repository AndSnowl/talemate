# Images over HTTP, with small previews (phone fork)

Status: draft for approval · 2026-12-28 · branch `phone`

## Why

Talemate on a phone should handle images well: opening a scene's
visuals, seeing a new cover, coming back after the screen was off.

Today every image reaches the page inline, as base64 inside WebSocket
messages. On a slow mobile link (Tailscale, cellular) one multi-MB frame
holds up the backend's 1 s pings; the page's socket watchdog
(`talemate_frontend/src/session.js`, `SOCKET_SILENCE_PERIODIC_TIMEOUT_MS`
= 20 s) decides the socket is dead and reconnects; the resync and the
page's own re-requests send the same images again. Seen on 2026-12-28:
the Scene Card sub-tab stayed "loading" forever, with the connection
dropping 9–20 s after every `request_assets`, over and over.

This lives on the fork only; it is not shaped for upstream.

## Goals

- No image ever travels inside a WebSocket message from the server to
  the page. Messages carry a URL; the browser fetches it over HTTP.
- Grids and lists (Scene Card / Background / Illustration sub-tabs,
  Visual Library, character visuals, the Scene Library's cover cards,
  recent scenes, reference pickers) load a small preview; opening an
  image (the image view, the backdrop, a message image shown large) loads
  the full file.
- Assets are cached by the browser for good: an asset id is the SHA-256
  of its content, so its URL never changes meaning.
- A phone that reconnects re-downloads no images.

## Non-goals

- Uploads (page → server: add asset, import card or scene) stay on the
  WebSocket as they are.
- Splitting or streaming WebSocket frames; changing the watchdog.
- Authentication. The HTTP endpoint gives no more access than the
  WebSocket already does (which has none).
- Upstream compatibility of the message shapes.

## Anti-goals (a failure even if it works)

- The endpoint can read files outside the scenes directory, or anything
  but images.
- Desktop gets worse: images flicker, go missing, or load slower than now.
- An image that exists shows blank because a URL and the base64 path
  disagree halfway through the migration: the switch is complete per
  message type, not half-done.

## Constraints (as the code stands)

- Backend: `websockets` 16 (`websockets.serve` in
  `src/talemate/server/run.py`, port 5050, path `/ws`). Its
  `process_request` hook can answer plain HTTP requests on the same port,
  so no new port, process, or service-file change.
- The frontend is served separately (uvicorn, `frontend_wsgi.py`, port
  8082) and derives the backend from `VITE_TALEMATE_BACKEND_WEBSOCKET_URL`
  or `ws://<page host>:5050/ws` (`TalemateApp.vue` ~1475). The image base
  URL is derived from the same value (`ws`→`http`, `wss`→`https`, path
  `/ws` dropped), in one helper.
- Scene assets live at `<scenes_dir>/<project>/assets/<id>.<ext>`,
  indexed by `assets/library.json`; `Scene.scenes_dir()` is the root. In
  the deployed service `scenes/` is a bind mount; resolve real paths.
- Pillow is already a dependency (used in `server/scene_assets.py`).

## Approaches considered

- **A. HTTP, full size only.** Fixes the loop and gives caching; a grid
  on a phone still pulls 2–3 MB per image the first time.
- **B. HTTP plus previews (chosen).** Same as A, and lists ask for a
  ~400 px WebP of 30–60 KB, made once and kept on disk. A little more
  work than A; grids load roughly 50× faster on mobile.
- **C. Keep the WebSocket, warn the watchdog before big frames.**
  Smallest change; breaks the loop but every visit still pulls full
  base64 over the slow link. Doesn't meet "nice phone use".
- Dropped: chunking images over the WebSocket (complex, still no cache).

Picked: **B**, by the user, for phone use.

## Design

### HTTP endpoint (backend, port 5050)

`process_request` on the existing `websockets.serve`: requests to `/ws`
go on to the WebSocket handshake as now; `GET` to the image routes below
is answered directly; anything else is 404. (websockets 16 accepts only
GET, so no HEAD.)

- `GET /img/asset/<project>/<asset_id>[?w=<width>]` — a scene asset.
  `<project>` is the scene's folder name under `scenes_dir`; `<asset_id>`
  must be 64 hex chars and listed in that project's `library.json`; the
  file is `assets/<asset_id>.<file_type>`. A scene not yet named keeps its
  assets in `scenes/assets/`: its route is `/img/asset/_/<asset_id>`
  (`_` = no project folder). *Builder's call.*
- `GET /img/file?path=<path relative to scenes_dir>[&v=<mtime>][&w=<width>]`
  — an image file by path, for what is shown by path today
  (`request_file_image_data`: scene library thumbnails, character cards
  under `scenes/characters`).
- Path safety, both routes: resolve with `os.path.realpath` and require
  the result inside `realpath(scenes_dir)`; reject `..`, absolute paths,
  NUL; allow only png, jpg/jpeg, webp, gif by extension *and* by
  `get_media_type_from_file_path`. 404 on any failure, no detail.
- Caching: asset route → `Cache-Control: public, max-age=31536000,
  immutable`. File route → `ETag` (size+mtime) and `Cache-Control:
  no-cache` unless `v` is given, then the immutable header too.
- `Content-Type` from the file; `Access-Control-Allow-Origin: *` (the
  page is on another port; needed for `fetch`, harmless for `<img>`).

### Previews

- `w` is snapped to one of a fixed set (`256`, `512`, `1024`); any other
  value is rounded up to the next; above the original's width the
  original is served.
- Made with Pillow (aspect kept, `thumbnail()`), saved as WebP (quality
  ~80) to `<project>/assets/.previews/<asset_id>-<w>.webp` (file route:
  a cache dir keyed by path hash + mtime). Made on first request, in a
  thread (`asyncio.to_thread`) so the event loop isn't blocked; served
  from disk after.
- Deleting an asset deletes its previews (`asset_deleted` signal, or in
  the delete path). `.previews` is skipped by scene export/copy and by
  anything that lists `assets/`.

### Messages (server → page)

Every message that carries image bytes today carries a URL instead, plus
what it already carries (`asset_id`, `media_type`, …). The field names
the URL (`url`); the base64 field is removed, not left empty.

- `scene_asset` (`server/scene_assets_batching.py`).
- `assets` (`request_assets`, `websocket_server.py` ~1001): each entry
  `{url, media_type}`.
- `file_image_data` (`request_file_image_data`): for image files, `url`
  replaces `image_data`; keep `request_id`/`file_path`/`error`.
  `SceneLanding.vue` also uses this message to read `.json` cards and
  scenes picked in the scene browser: JSON stays inline as now (small),
  so the endpoint still serves images only. *Builder's call.*
- `scene_asset_character_avatar` / `_current_avatar` /
  `scene_asset_scene_cover_image` / character cover
  (`scene_assets.py` ~1943 and siblings).
- `image_generated`: when the image was saved (`response.saved`), the
  saved asset's URL and id; the base64 dropped. When it was *not* saved
  (the usual case: every plain Visual Library / Visual Queue generation,
  since `save_asset` is true only for cover, avatar, auto-attach/override
  and backdrop requests), the unsaved image's URL and id (below).
- Node/graph paths that hand base64 to the page
  (`game/engine/nodes/assets.py` ~246) follow the same rule if they reach
  the page; base64 used server-side (prompting, references) is untouched.

`SessionMemory` keeps replaying `image_generated` on resume; with URLs
the replay is small, so no change beyond the payload.

### Unsaved generated images

Decided with the user: on disk, so they survive a backend restart.

- Written to `<project>/assets/.unsaved/<sha256>.<ext>` when the
  generation finishes; the id is the content hash, like an asset's.
- Served at `GET /img/unsaved/<project>/<id>[?w=<width>]`, same path
  safety, immutable cache header and previews as assets.
- Kept: the newest 50 per project; anything older than 7 days goes.
  Pruned when a new one is written and when a scene loads.
- **Save** sends the unsaved id; the server moves the file into the
  library (as an asset with the meta the page sends), instead of the page
  uploading the image back as base64 (`VisualLibraryQueue.vue` ~345,
  `VisualAssetsMixin.saveGeneratedImage`). **Iterate** (~364) also
  passes the id, and the server reads the bytes; if a path needs the
  bytes in the page, it fetches the URL with `crossOrigin="anonymous"`.
- Discarding a queue entry deletes its unsaved file. `.unsaved` is skipped
  by scene export/copy and by anything that lists `assets/`.
- `SessionMemory` replays `image_generated` with these URLs, so a resume
  replays up to 20 small messages; an entry whose file was pruned shows a
  "no longer available" state, not a blank or broken image.

### Frontend

- One helper (`utils/imageUrl.js`): the backend HTTP base, and
  `assetUrl(project, id, {w})` / `fileUrl(path, {w, v})` for places that
  build a URL themselves.
- `VisualAssetsMixin.getAssetSrc(id, {preview})`: returns the URL (with
  `w` for previews) instead of a `data:` URL; `base64ById` becomes a
  url-by-id map or goes away. Grids pass `preview: true`; the image view
  and backdrop don't.
- `objectUrl.js` (`base64ToObjectUrl`, used for CSS backdrops over the
  2 MiB custom-property limit): a URL works in CSS directly, so callers
  use it; drop the helper if nothing else needs it.
- The 24 files that build `data:` URLs today (`grep -rln base64
  talemate_frontend/src`) switch to the URL; those that only *upload*
  base64 stay.
- `<img loading="lazy" decoding="async">` in grids.
- Where the page reads pixels back (`CoverImage.vue` crops on a canvas;
  the queue's Iterate needs the bytes), the image is loaded with
  `crossOrigin="anonymous"`, which the endpoint's
  `Access-Control-Allow-Origin: *` allows.

### Tests

- Backend (pytest, `tests/`): path safety (traversal, absolute, symlink
  out of scenes, non-image extension, unknown asset id) → 404; asset
  route returns bytes, `Content-Type`, immutable cache header; preview
  sizes snap, are WebP, are cached on disk and removed with the asset;
  `/ws` still upgrades.
- Message shapes: each message type above has `url` and no base64.
- Unsaved images: written, served, pruned (count and age), saved by id
  into the library, deleted on discard; a resume replay carries URLs.
- Frontend (existing vitest setup): the URL helper from each websocket
  URL form (env URL, `0.0.0.0`, default, `wss`).
- By hand, on the phone over Tailscale: open the Scene Card sub-tab of
  The White Stag, put the screen off and on, reconnect; the image shows
  and the server log shows no `request_assets` → disconnect loop.

## Left to the builder

- Exact preview widths per component, within the fixed set.
- Whether `/img/file` previews are worth it, or only assets get them.
- Order of the migration, as long as each message type switches in one
  step on both sides.
