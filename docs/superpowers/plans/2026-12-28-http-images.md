# Images over HTTP, with Previews — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** No image travels inside a server→page WebSocket message; the page loads images (and small WebP previews) over HTTP from the backend port, cached by the browser.

**Architecture:** A `process_request` hook on the existing `websockets.serve` (port 5050) answers `GET /img/...` before the `/ws` handshake. Messages that carried base64 now carry a server-relative `url` path; the page resolves it against the backend's HTTP base and adds `w=` for previews. Generated images that aren't saved go to an on-disk `assets/.unsaved/` store with its own route, and Save/Iterate refer to them by id.

**Tech Stack:** Python 3.11, websockets 16.1.1, Pillow, pytest (asyncio_mode=auto); Vue 3, vitest 4.

**Spec:** `docs/superpowers/specs/2026-12-28-http-images-design.md`

## Global Constraints

- Routes: `/img/asset/<project>/<asset_id>`, `/img/unsaved/<project>/<id>`, `/img/file?path=<relative to scenes_dir>[&v=<mtime>]`; all accept `w`. Unnamed scene: `<project>` = `_` (assets in `scenes/assets/`).
- GET only (websockets 16 rejects other methods). Any failure → 404 with an empty body, no detail.
- Ids: exactly 64 lowercase hex chars. Allowed extensions: `png`, `jpg`, `jpeg`, `webp`, `gif` — checked by extension *and* `get_media_type_from_file_path`.
- Every resolved path: `os.path.realpath(p)` must be inside `os.path.realpath(Scene.scenes_dir())`. Reject `..`, absolute, NUL.
- Headers: asset, unsaved, and `file` with `v` → `Cache-Control: public, max-age=31536000, immutable`; `file` without `v` → `Cache-Control: no-cache` + `ETag: "<size>-<mtime_ns>"` (answer `If-None-Match` with 304). Always `Access-Control-Allow-Origin: *` and the file's `Content-Type`.
- Preview widths: `256`, `512`, `1024`; other `w` rounds up to the next; above 1024 or ≥ the original's width → original. WebP, quality 80, aspect kept.
- Preview files: `<project>/assets/.previews/<id>-<w>.webp`; for `/img/file`: `<scenes_dir>/.previews/<sha256(relpath)>-<mtime_ns>-<w>.webp`.
- Unsaved store: `<project>/assets/.unsaved/<sha256>.<ext>`; keep newest 50 per project; delete older than 7 days; prune on write and on scene load.
- `.previews` and `.unsaved` are never copied by export or scene copy and never listed as assets.
- Server→page messages: the image field is removed (not emptied) and replaced by `url` (a path starting `/img/`). Page→server uploads stay base64, except Save/Iterate of generated images, which send ids.
- JSON files read through `request_file_image_data` stay inline (`image_data`, `media_type: application/json`).
- Each message type switches on server and page in the same task.

## Review Focus

1. A scene renamed or copied after its images were shown → old URLs 404; the page must re-request (a fresh `scene_asset` gives a new URL) rather than show a broken image forever. Test in Task 3: `<img>` error handler re-requests the asset once.
2. A replayed `image_generated` whose unsaved file was pruned → shows "no longer available", Save disabled. Test in Task 5.
3. Symlink inside `scenes/` pointing outside (the deployed `scenes/` is itself a bind mount) → 404, while the bind-mounted real path still serves. Test in Task 1 (`test_symlink_escape_is_404`, `test_scenes_dir_itself_a_symlink_serves`).
4. Two preview requests for the same image at once → one file, no half-written WebP served. Test in Task 2 (`test_concurrent_preview_writes_atomic`: write to temp name then `os.replace`).
5. Backend behind a different host/port than the page (`VITE_TALEMATE_BACKEND_WEBSOCKET_URL`, `0.0.0.0`, `wss`) → images resolve to the backend, not the page's origin. Test in Task 1 (`imageUrl.spec.js`).

---

### Task 1: HTTP image endpoint and URL helpers

**Files:**
- Create: `src/talemate/server/image_http.py`
- Modify: `src/talemate/server/run.py:200-206` (pass `process_request`)
- Create: `talemate_frontend/src/utils/imageUrl.js`
- Modify: `talemate_frontend/src/components/TalemateApp.vue:~1475-1495` (expose the resolved websocket URL to the helper)
- Test: `tests/server/test_image_http.py`, `talemate_frontend/tests/unit/imageUrl.spec.js`

**Interfaces:**
- Produces (Python, `talemate.server.image_http`):
  - `asset_url(project: str, asset_id: str) -> str` → `/img/asset/<project or _>/<id>`
  - `unsaved_url(project: str, image_id: str) -> str` → `/img/unsaved/<project or _>/<id>`
  - `file_url(path: str) -> str | None` → `/img/file?path=<urlquoted relpath>&v=<mtime_ns>`; `None` if outside scenes_dir or not an image
  - `resolve_request(path_and_query: str, headers: Mapping[str, str]) -> ImageResult | None` — pure; `ImageResult(status: int, headers: dict[str, str], body_path: str | None)`
  - `async def process_request(connection, request)` — the websockets hook: `/ws` → `None` (continue handshake); `/img/...` → `connection.respond`-style `Response`; else 404.
  - `project_dir(project: str) -> str` (`_` → `scenes_dir`)
- Produces (JS, `utils/imageUrl.js`): `setBackendWebsocketUrl(wsUrl: string)`, `imageBaseUrl(): string`, `resolveImageUrl(path: string | null, { w } = {}): string | null`.

- [ ] **Step 1: Write the failing backend tests** in `tests/server/test_image_http.py`, using a `tmp_path` scenes dir monkeypatched into `Scene.scenes_dir`, with a project `demo/assets/library.json` listing one 64-hex id and its PNG:
  - `test_asset_route_serves_png`: status 200, body is the file, `Content-Type: image/png`, cache header immutable, `Access-Control-Allow-Origin: *`.
  - `test_unknown_asset_id_is_404` (valid hex, not in library), `test_bad_id_is_404` (`abc`, 63 chars, uppercase).
  - `test_traversal_is_404` for `path=../x.png`, `path=/etc/passwd`, `path=a%00.png`, asset project `..`.
  - `test_non_image_is_404` (`path=demo/demo.json`).
  - `test_symlink_escape_is_404` (symlink in scenes → tmp file outside) and `test_scenes_dir_itself_a_symlink_serves`.
  - `test_file_route_etag_and_304`: no `v` → `no-cache` + ETag; same ETag in `If-None-Match` → 304.
  - `test_unnamed_scene_project_underscore` serves from `scenes/assets/`.
  - `test_ws_path_continues_handshake`: `process_request` returns `None` for `/ws`.
  - `test_url_helpers` for `asset_url("", id) == f"/img/asset/_/{id}"` and `file_url` round-tripping through `resolve_request`.

- [ ] **Step 2: Run** `uv run pytest tests/server/test_image_http.py -v` — Expected: FAIL (module missing).

- [ ] **Step 3: Implement `image_http.py`** — `resolve_request` does all checks from Global Constraints; `process_request` reads the file (`asyncio.to_thread`) and builds `websockets.http11.Response(status, reason, Headers, body)`. Wire into `websockets.serve(..., process_request=process_request)` in `run.py`. `w` is parsed here but previews come in Task 2 (until then, serve the original).

- [ ] **Step 4: Run** `uv run pytest tests/server/test_image_http.py -v` — Expected: PASS.

- [ ] **Step 5: Write the failing frontend test** `talemate_frontend/tests/unit/imageUrl.spec.js`:
  - `ws://host:5050/ws` → base `http://host:5050`; `wss://h/ws` → `https://h`; `ws://0.0.0.0:5050/ws` with page host `phone.tail` → `http://phone.tail:5050`.
  - `resolveImageUrl('/img/asset/_/x', { w: 512 })` → `http://host:5050/img/asset/_/x?w=512`; with an existing `?path=…&v=1` → appends `&w=512`; `resolveImageUrl(null)` → `null`; a `data:` string passes through unchanged (for still-inline JSON/uploads).

- [ ] **Step 6: Run** `cd talemate_frontend && npx vitest run tests/unit/imageUrl.spec.js` — Expected: FAIL.

- [ ] **Step 7: Implement `imageUrl.js`** and call `setBackendWebsocketUrl(websocketUrl)` in `TalemateApp.vue` where the final `websocketUrl` is computed.

- [ ] **Step 8: Run** both test files — Expected: PASS. Then `curl -si 'http://127.0.0.1:5050/img/asset/_/0000…'` against a local backend → `404`.

- [ ] **Step 9: Commit** `feat(images): HTTP image endpoint on the backend port, URL helpers`

---

### Task 2: Previews

**Files:**
- Create: `src/talemate/server/image_previews.py`
- Modify: `src/talemate/server/image_http.py` (use previews when `w` given)
- Modify: `src/talemate/scene_assets.py:1409-1440` (`remove_asset` deletes previews)
- Modify: `src/talemate/export.py:146`, `src/talemate/load/__init__.py:703` (`shutil.copytree(..., ignore=shutil.ignore_patterns(".previews", ".unsaved"))`)
- Test: `tests/server/test_image_previews.py`

**Interfaces:**
- Consumes: `project_dir`, `ImageResult` (Task 1).
- Produces: `snap_width(w: int, original_width: int) -> int | None` (`None` = serve original); `preview_path_for_asset(project_dir: str, asset_id: str, w: int) -> str`; `preview_path_for_file(relpath: str, mtime_ns: int, w: int) -> str`; `ensure_preview(src: str, dest: str, w: int) -> str` (sync; caller wraps in `to_thread`); `delete_asset_previews(assets_dir: str, asset_id: str) -> None`.

- [ ] **Step 1: Write failing tests** in `tests/server/test_image_previews.py`:
  - `test_snap_width`: `(100,2000)→256`, `(256,2000)→256`, `(300,2000)→512`, `(1500,2000)→None`, `(512,400)→None`.
  - `test_preview_is_webp_and_sized`: 832×1216 PNG, `w=512` → WebP, width 512, height 749 (±1).
  - `test_preview_cached_on_disk`: second call doesn't rewrite (mtime unchanged).
  - `test_concurrent_preview_writes_atomic`: 8 threads `ensure_preview` same dest → one valid WebP, no temp files left.
  - `test_remove_asset_deletes_previews` (via `SceneAssets.remove_asset` on a fixture scene).
  - `test_export_skips_previews_and_unsaved` (copytree of an assets dir with both subdirs → neither copied).
  - `test_route_serves_preview`: `/img/asset/demo/<id>?w=512` → `image/webp`, immutable.

- [ ] **Step 2: Run** `uv run pytest tests/server/test_image_previews.py -v` — Expected: FAIL.

- [ ] **Step 3: Implement** with `PIL.Image.thumbnail((w, huge))`, `save(tmp, "WEBP", quality=80)`, then `os.replace(tmp, dest)`; hook into `image_http`, `remove_asset`, both `copytree` calls.

- [ ] **Step 4: Run** — Expected: PASS; also `uv run pytest tests/test_asset_reference_deletion.py tests/test_asset_replace.py -v` still PASS.

- [ ] **Step 5: Commit** `feat(images): WebP previews made once, removed with the asset`

---

### Task 3: Scene asset messages carry URLs

Switches together, server and page: `scene_asset`, `scene_asset_character_avatar`, `scene_asset_character_current_avatar`, `scene_asset_character_cover_image`, `scene_asset_scene_cover_image`.

**Files:**
- Modify: `src/talemate/server/scene_assets_batching.py:29-46` (`"url": asset_url(...)` replaces `"asset"`)
- Modify: `src/talemate/scene_assets.py:~1930-1950` and the sibling cover emits (same replacement)
- Modify (page): `components/VisualAssetsMixin.js` (`base64ById` → `urlById`; `getAssetSrc(id, { preview } = {})` returns `resolveImageUrl(url, { w: preview ? 512 : undefined })`), `CoverImage.vue`, `SceneMessages.vue` (`assetCache` entries `{url, mediaType}`; drop `base64ToObjectUrl` at ~2889 — a URL works in CSS), `MessageAssetImage.vue`, `WorldState.vue`, `DirectorConsoleChatMessageAssetView.vue`, `VisualImageView.vue`, `VisualReferenceCarousel.vue`, `VisualReferenceImages.vue`, `VisualLibraryScene.vue`, `VisualAssetGenerateDialog.vue`, `WorldStateManagerSceneVisualsAssets.vue`, `WorldStateManagerCharacterVisualsCover.vue`, `WorldStateManagerCharacterVisualsAvatar.vue` (prop `base64-by-id` → `url-by-id`)
- Delete if unused afterwards: `talemate_frontend/src/utils/objectUrl.js`
- Test: `tests/server/test_image_messages.py`; update `talemate_frontend/tests/unit/{backdropAssetMenu,portraitReplaceMenu,sceneBackdropMessage,messageAssetReference,sceneHeaderWidgets,characterKnowledgeOptIn,creationKnowledgeEffort}.spec.js` fixtures from `asset:` base64 to `url:`.

**Interfaces:**
- Consumes: `asset_url` (Task 1), `resolveImageUrl` (Task 1).
- Produces: message shape `{type, asset_id, url, media_type, ...}` (no `asset`); `VisualAssetsMixin.getAssetSrc(assetId, { preview })`; `urlById` prop name.

- [ ] **Step 1: Write failing backend test** `tests/server/test_image_messages.py::test_scene_asset_messages_have_url` — for each of the five message types, the queued message has `url` starting `/img/asset/` and no `asset` key.
- [ ] **Step 2: Run** `uv run pytest tests/server/test_image_messages.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement** the backend replacements.
- [ ] **Step 4: Run** — Expected: PASS.
- [ ] **Step 5: Write failing page test** `talemate_frontend/tests/unit/visualAssetsUrl.spec.js`: a component using `VisualAssetsMixin` receiving `{type:'scene_asset', asset_id, url:'/img/asset/p/<id>'}` renders `<img src="http://host:5050/img/asset/p/<id>?w=512" loading="lazy">` in a grid and the full URL in `VisualImageView`; on `<img>` `error` it re-sends `request_scene_assets` once for that id (Review Focus 1).
- [ ] **Step 6: Run** `cd talemate_frontend && npx vitest run tests/unit/visualAssetsUrl.spec.js` — Expected: FAIL.
- [ ] **Step 7: Migrate the listed components.** Grids/lists (`VisualLibraryScene`, scene/character visuals tabs, reference pickers, avatar select dialogs) use `preview: true`; the image view, backdrop, and message image shown large use the full URL. `CoverImage.vue`'s canvas crop loads with `crossOrigin = "anonymous"`.
- [ ] **Step 8: Run** `cd talemate_frontend && npx vitest run` — Expected: all PASS. Then `grep -rnE "\.asset\b|base64ById|data:\\$\{" talemate_frontend/src` → no hits for `scene_asset*` consumers.
- [ ] **Step 9: Commit** `feat(images): scene asset messages carry URLs; grids use previews`

---

### Task 4: Asset lists and file images by path carry URLs

Switches together: `assets` (`request_assets`) and `file_image_data` for image files.

**Files:**
- Modify: `src/talemate/server/websocket_server.py:936-1034` (`request_file_image_data`: images → `url: file_url(path)`; `.json` stays `image_data`; path outside scenes_dir → `error`, which also closes today's unchecked read; `_asset` → `{"url": asset_url(project, id), "media_type": ...}` with project from the path relative to scenes_dir)
- Modify (page): `IntroRecentScenes.vue`, `SceneBrowser.vue`, `SceneLanding.vue` (keeps JSON path), `CharacterCardImport.vue`
- Test: `tests/server/test_image_messages.py` (extend)

**Interfaces:**
- Consumes: `asset_url`, `file_url` (Task 1).
- Produces: `assets` entries `{url, media_type}`; `file_image_data` `{request_id, file_path, url, media_type}` for images, `{..., image_data, media_type: 'application/json'}` for JSON.

- [ ] **Step 1: Write failing tests** `test_request_assets_urls`, `test_file_image_data_image_is_url`, `test_file_image_data_json_stays_inline`, `test_file_image_data_outside_scenes_is_error`.
- [ ] **Step 2: Run** `uv run pytest tests/server/test_image_messages.py -v` — Expected: FAIL on the new tests.
- [ ] **Step 3: Implement** the backend changes.
- [ ] **Step 4: Run** — Expected: PASS.
- [ ] **Step 5: Migrate the four components**; Scene Library cover cards and recent scenes use `resolveImageUrl(url, { w: 512 })`.
- [ ] **Step 6: Run** `cd talemate_frontend && npx vitest run` — Expected: PASS.
- [ ] **Step 7: Commit** `feat(images): scene library and file images over HTTP`

---

### Task 5: Unsaved generated images on disk; generated images carry URLs

**Files:**
- Create: `src/talemate/unsaved_images.py`
- Modify: `src/talemate/agents/visual/schema.py:437-455` (`GenerationResponse`: add `url: str | None`, `asset_id: str | None`, `unsaved_id: str | None`; `base64` computed field excluded from the page emission)
- Modify: `src/talemate/agents/visual/generation.py:104-135, 311-327` (saved → `asset_id`/`url`; not saved → `unsaved_images.write`, `unsaved_id`/`url`; emit `response.model_dump(exclude={"base64"})`)
- Modify: `src/talemate/agents/visual/websocket_handler.py:39-44, 94-127` (`SaveImagePayload`: `base64: str | None = None`, `unsaved_id: str | None = None`, exactly one required; new action `discard_unsaved {unsaved_id}`)
- Modify: `src/talemate/agents/visual/schema.py:389-411` (`GenerationRequest.inline_reference_unsaved_id: str | None`; resolved to bytes from the store where `inline_reference` is)
- Modify: `src/talemate/server/image_http.py` (`/img/unsaved/` route, previews included)
- Modify: scene load path in `src/talemate/load/__init__.py` (call `unsaved_images.prune(project_dir)`)
- Modify (page): `session.js:245-252` (`isNewImage` compares `unsaved_id || asset_id` instead of `base64`), `VisualLibrary.vue`, `VisualLibraryQueue.vue` (Save → `{action:'save_image', unsaved_id, generation_request, name}`; Iterate → `inline_reference_unsaved_id`; Discard → `discard_unsaved`), `VisualQueue.vue`, `VisualAssetsMixin.saveGeneratedImage(image, request, ...)` (sends `unsaved_id` when present), `WorldStateManagerSceneVisualsAssets.vue:464`, `WorldStateManagerCharacterVisualsCover.vue:436`, `WorldStateManagerCharacterVisualsAvatar.vue:509`, `WorldStateManagerCharacter.vue`
- Test: `tests/test_unsaved_images.py`, `tests/server/test_image_messages.py` (extend), `talemate_frontend/tests/unit/generatedImageUrl.spec.js`

**Interfaces:**
- Consumes: `unsaved_url`, `project_dir`, previews (Tasks 1–2); `SceneAssets.add_asset_from_file_path` (`scene_assets.py:1000`).
- Produces (`talemate.unsaved_images`): `write(project_dir: str, data: bytes, ext: str = "png") -> str` (id; calls `prune` after writing); `path_for(project_dir: str, image_id: str) -> str | None`; `prune(project_dir: str, keep: int = 50, max_age_days: int = 7) -> int`; `discard(project_dir: str, image_id: str) -> bool`; `async promote(scene, image_id: str, meta) -> Asset` (adds to the library, then deletes the unsaved file and its previews).

- [ ] **Step 1: Write failing tests** in `tests/test_unsaved_images.py`: `test_write_is_content_hashed` (same bytes → same id, one file), `test_prune_keeps_newest_50`, `test_write_prunes` (51st write leaves 50), `test_prune_drops_older_than_7_days`, `test_discard_removes_file_and_previews`, `test_promote_moves_into_library` (asset id equals unsaved id; unsaved file gone), `test_path_for_rejects_bad_id`.
- [ ] **Step 2: Run** `uv run pytest tests/test_unsaved_images.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement `unsaved_images.py`.**
- [ ] **Step 4: Run** — Expected: PASS.
- [ ] **Step 5: Write failing message tests**: `test_image_generated_unsaved_has_url` (data has `url` `/img/unsaved/...`, `unsaved_id`, no `base64`), `test_image_generated_saved_has_asset_url`, `test_save_image_by_unsaved_id`, `test_iterate_inline_reference_unsaved_id_resolves_bytes`, `test_resume_replay_carries_urls` (SessionMemory replay of 20 messages: none has `base64`, total JSON < 64 KB).
- [ ] **Step 6: Run** `uv run pytest tests/server/test_image_messages.py -v` — Expected: FAIL on new tests.
- [ ] **Step 7: Implement** schema, generation, handler, route, and prune-on-load changes.
- [ ] **Step 8: Run** — Expected: PASS; plus `uv run pytest tests/server/test_session.py -v` PASS.
- [ ] **Step 9: Write failing page test** `generatedImageUrl.spec.js`: `isNewImage` dedupes by `unsaved_id`; the queue shows the preview URL; Save sends `unsaved_id` and no `base64`; a replayed entry whose image 404s shows "no longer available" with Save disabled (Review Focus 2).
- [ ] **Step 10: Run** `cd talemate_frontend && npx vitest run tests/unit/generatedImageUrl.spec.js` — Expected: FAIL.
- [ ] **Step 11: Migrate the listed page files.**
- [ ] **Step 12: Run** `cd talemate_frontend && npx vitest run` and `uv run pytest -q` — Expected: all PASS.
- [ ] **Step 13: Commit** `feat(images): unsaved generations on disk; generated images by URL and id`

---

### Task 6: Sweep and phone check

**Files:**
- Modify: any remaining server→page emitter found by the sweep (candidates: `agents/visual/nodes.py:1059`, `game/engine/nodes/assets.py:147` — change only if the value reaches the page via `emit(..., websocket_passthrough=True)`; server-side base64 for prompting stays).
- Modify: `CHANGELOG.yaml` (fork entry, in the file's existing style)

- [ ] **Step 1: Sweep** — `grep -rnE "get_asset_bytes_as_base64|to_base64\(|\"image_data\"|base64=" src/talemate` and `grep -rnE "base64" talemate_frontend/src`; every remaining hit is server-side, an upload, or the JSON path. List them in the commit message.
- [ ] **Step 2: Run** `uv run pytest -q` and `cd talemate_frontend && npx vitest run && npm run build` — Expected: all PASS, build succeeds.
- [ ] **Step 3: Commit** `chore(images): sweep remaining inline images; changelog`
- [ ] **Step 4: Phone check (after the user deploys):** on the phone over Tailscale, open The White Stag → World Editor → Scene → Visuals → Scene Card: the card shows. Screen off 1 min, on: still shows, no reload of images (browser devtools or server log shows no `/img/` re-requests beyond 304/none). Server log shows no `request_assets` → `frontend disconnected` loop. Generate one image from the Visual Library, lock the phone during generation, unlock: the image appears in the queue; Save puts it in the library.
