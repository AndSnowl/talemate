# Persistent Session Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The loaded scene, its running generations and the panels around it survive a lost websocket, and any tab reattaches to them.

**Architecture:** One module-level `Session` in the backend owns the `WebsocketHandler`, its out-queue, the scene task and the owning tab's client id; connections come and go, attaching with a `session.hello`. Outgoing messages pass through a `SessionMemory` that keeps the few that must outlive a connection (pending UX elements, error dialogs, input prompt, generated images); on attach the queue is discarded and the handler resyncs from scene state plus that memory. The frontend keeps the scene on screen while disconnected and treats a `scene.loaded` with `resync: true` as "refresh", not "new scene".

**Tech Stack:** Python 3 / asyncio / `websockets`, pytest + pytest-asyncio (`asyncio_mode = "auto"`); Vue 3 + Vuetify + Pinia; node checks in `talemate_frontend/checks/`; Playwright e2e in `tests/e2e`.

**Spec:** `docs/superpowers/specs/2026-12-25-persistent-session-design.md`

## Global Constraints

- One owner at a time, by per-tab client id in `sessionStorage` key `talemate.clientId`.
- Hello: `{"type": "session.hello", "client_id": str, "mode": "resume" | "take"}`. Attach only on hello (or, for legacy clients, on their first non-hello message, as `take`); a bare handshake never attaches.
- `resume` from the owner id, or when there is no owner → attach. `resume` from another id while an owner exists (attached or not) → refuse. `take` → always attach.
- Displaced/refused socket gets `{"type": "system", "id": "session.taken_over", "data": {"hidden": true}}`, then is closed.
- On attach: `{"type": "system", "id": "session.attached", "data": {"hidden": true, "scene_active": bool}}`, then the resync.
- Resync starts with `{"type": "system", "id": "scene.loaded", "data": {"hidden": true, "environment": ..., "resync": true}}` when a scene is active.
- No session time limit. Backend restart still loses an unsaved scene (non-goal).
- Keep the fork's changes self-contained (upstream merges): new logic in `src/talemate/server/session.py` and `talemate_frontend/src/session.js`; existing files get the smallest hook-in edits.

## Review Focus

1. **Half-open socket on phone wake:** the same tab reconnects while the backend still thinks its old socket is live → it must attach silently (same id), the old socket closed without a `session.taken_over` reaching the new one. Test in Task 2 (`test_same_owner_replaces_its_own_stale_socket`).
2. **Waking desktop vs. phone:** desktop's auto-retry (`resume`, other id) after the phone took over → refused, phone undisturbed. Test in Task 2 (`test_resume_from_other_id_refused_while_detached_owner_exists`) and e2e `test_waking_tab_does_not_steal` in Task 7.
3. **Messages queued during the drain:** `queue_put` schedules via `call_soon_threadsafe`, so a message emitted just before attach can land after the drain and duplicate the resync. Test in Task 3 (`test_attach_drains_messages_scheduled_before_it`).
4. **Backend restarted while the tab was away:** reconnect gets `scene_active: false` → frontend clears its stale scene instead of showing a dead one. Check in Task 5 (`nextStateOnAttached`).
5. **Images generated while away appear exactly once,** both for a reconnecting tab that already had some and for a fresh page. Test in Task 1 (`test_replay_keeps_last_20_images`) and dedupe check in Task 6.

---

### Task 1: SessionMemory – the messages that outlive a connection

**Files:**
- Create: `src/talemate/server/session.py`
- Test: `tests/server/test_session.py`

**Interfaces:**
- Produces:
  - `class SessionMemory` with
    - `record(message: dict) -> None` – looks at `message["type"]`: `"ux"` with `data.action == "present"` stores by `id`, `"close"` removes `data.ux_id`; `"generation_error"` stores by `data.request_id`; `"image_generated"` appends (keep the newest `IMAGE_REPLAY_LIMIT = 20`); `"request_input"` stores as the last input prompt. Everything else ignored.
    - `replay(waiting_for_input: bool, pending_error_ids: set[str]) -> list[dict]` – order: images (oldest first), open UX elements (presentation order), error dialogs whose `request_id` is in `pending_error_ids`, then the input prompt if `waiting_for_input`. Each returned dict is a copy with `"resync": True` added at top level.
    - `clear_scene() -> None` – drops UX elements and the input prompt (scene load / close); keeps images and errors.

- [ ] **Step 1: Write the failing tests** in `tests/server/test_session.py`:
  - `test_ux_present_then_close_is_not_replayed` – record present id `u1`, close `ux_id u1` → `replay(False, set()) == []`.
  - `test_open_ux_is_replayed_with_resync_flag` – present `u1` → replay has one `type == "ux"` with `resync is True`.
  - `test_error_replayed_only_while_pending` – record error `r1` and `r2`; `replay(False, {"r2"})` → only `r2`.
  - `test_input_prompt_only_when_waiting` – record `request_input`; `replay(False, …)` excludes it, `replay(True, …)` ends with it.
  - `test_replay_keeps_last_20_images` – record 25 images with `data.request.id` `i0..i24` → replay has 20, first is `i5`, last `i24`.
  - `test_clear_scene_keeps_images` – one ux, one prompt, one image; `clear_scene()`; `replay(True, set())` → only the image.
  - `test_unrelated_messages_ignored` – `{"type": "narrator"}` → nothing replayed.

- [ ] **Step 2: Run** `uv run pytest tests/server/test_session.py -v` – Expected: FAIL (`ModuleNotFoundError: talemate.server.session`).
- [ ] **Step 3: Implement `SessionMemory`** in `src/talemate/server/session.py` (dicts keyed by id preserve insertion order; `collections.deque(maxlen=IMAGE_REPLAY_LIMIT)` for images).
- [ ] **Step 4: Run** the same command – Expected: 7 passed.
- [ ] **Step 5: Commit** `git add src/talemate/server/session.py tests/server/test_session.py && git commit -m "feat(session): remember the messages that outlive a connection"`

### Task 2: Session – who owns it, attach and detach

**Files:**
- Modify: `src/talemate/server/session.py`
- Test: `tests/server/test_session.py`

**Interfaces:**
- Consumes: `SessionMemory` (Task 1).
- Produces:
  - `TAKEN_OVER: dict` – the `session.taken_over` message (Global Constraints).
  - `class Session` with attributes `handler` (the `WebsocketHandler`, set by Task 3; tests pass a stub), `queue: asyncio.Queue`, `memory: SessionMemory`, `owner_id: str | None`, `socket: Any | None`, `scene_task: asyncio.Task | None`.
  - `def may_attach(self, client_id: str, mode: Literal["resume", "take"]) -> bool` – the rule in Global Constraints.
  - `async def attach(self, socket, client_id: str, mode) -> bool` – if `not may_attach`: send `TAKEN_OVER` to `socket` (json), close it, return `False`. Otherwise: if another socket is current, send it `TAKEN_OVER` **only when** its owner id differs from `client_id`, then close it (swallow send/close errors); set `socket`, `owner_id`; `await asyncio.sleep(0)` then drain `queue` (`get_nowait` until `QueueEmpty`) so callbacks scheduled by `call_soon_threadsafe` before attach are drained too; return `True`.
  - `def detach(self, socket) -> None` – clears `self.socket` only if `socket is self.socket`; keeps `owner_id`.
  - `def is_current(self, socket) -> bool`.

- [ ] **Step 1: Write the failing tests** (a `FakeSocket` with `sent: list[dict]`, `closed: bool`, async `send(str)` and `close()`):
  - `test_first_resume_attaches_when_no_owner`
  - `test_resume_from_owner_attaches`
  - `test_resume_from_other_id_refused_while_detached_owner_exists` – A takes, `detach(A)`, B resumes → `False`, B got `TAKEN_OVER`, B closed, `owner_id == "a"`.
  - `test_take_displaces_live_owner` – A takes, B takes → A got `TAKEN_OVER` and is closed; `socket is B`, `owner_id == "b"`.
  - `test_same_owner_replaces_its_own_stale_socket` – A1 attaches as `a`, A2 resumes as `a` → A1 closed, A1 got **no** `TAKEN_OVER`, `socket is A2`.
  - `test_attach_discards_queued_messages` – put 3 items, attach → `queue.empty()`.
  - `test_detach_of_old_socket_is_ignored` – A, then B takes, `detach(A)` → `socket is B`.

- [ ] **Step 2: Run** `uv run pytest tests/server/test_session.py -v` – Expected: the 7 new tests FAIL (`AttributeError`/`ImportError` on `Session`).
- [ ] **Step 3: Implement `Session`** in `src/talemate/server/session.py`.
- [ ] **Step 4: Run** – Expected: 14 passed.
- [ ] **Step 5: Commit** `git commit -am "feat(session): one owner tab, attach, take over, detach"` (add the files).

### Task 3: Backend wiring – the endpoint uses the session, the handler resyncs

**Files:**
- Modify: `src/talemate/server/api.py` (whole `websocket_endpoint`, `get_active_frontend_handler`)
- Modify: `src/talemate/server/websocket_server.py` (`__init__` socket param, `queue_put`, new `resync`, new `close_scene`, `load_scene` clears scene memory)
- Modify: `src/talemate/server/websocket_plugin.py` (`Plugin.resync`)
- Modify: `src/talemate/client/base.py` (`pending_generation_error_ids`)
- Test: `tests/server/test_session_endpoint.py`

**Interfaces:**
- Consumes: `Session`, `SessionMemory`, `TAKEN_OVER` (Tasks 1–2).
- Produces:
  - `api.get_session() -> Session` – lazily creates the module-level session with `WebsocketHandler(None, session.queue)` and `handler.memory = session.memory`; `get_active_frontend_handler()` returns `get_session().handler`.
  - `api.reset_session_for_tests() -> None` – drops the module-level session.
  - `client.base.pending_generation_error_ids() -> set[str]` – keys of `_generation_error_futures` whose future is not done.
  - `Plugin.resync(self) -> None` (async, default no-op) – called on every attach.
  - `WebsocketHandler.resync(self) -> Awaitable[None]` – queue_put `session.attached` (`scene_active = bool(self.scene and self.scene.active)`); if active: queue_put `scene.loaded` with `resync: True` and the scene's `environment`, `self.scene.emit_status()`, `await self.scene.emit_history()`, `self.scene.world_state.emit()`; always: `instance.emit_agents_status()`, `await instance.emit_clients_status()`, `await plugin.resync()` for every route, then queue_put each of `self.memory.replay(self.waiting_for_input, pending_generation_error_ids())` (these bypass `record`).
  - `WebsocketHandler.queue_put` calls `self.memory.record(data)` before scheduling the put (guard: `memory` may be absent in old tests → `getattr`).
  - `WebsocketHandler.close_scene(self) -> Awaitable[None]` – `resolve_all_generation_errors("cancel")`, same teardown `load_scene` does for the outgoing scene (close world scene, memory db, `scene.disconnect()`, `active = False`), `self.scene = self.init_scene()`, `self.memory.clear_scene()`, queue_put `{"type": "system", "id": "scene.closed", "data": {"hidden": True}}`. `load_scene` also calls `self.memory.clear_scene()` when it starts.
  - New frontend message handled in `process_message`: `{"type": "close_scene"}` → cancel `session.scene_task` (set `continue_scene = False` first, as the `load_scene` branch does), then `await handler.close_scene()`.

**Endpoint behaviour** (rewrite of `websocket_endpoint`):
- Drop the "Another Talemate frontend is already connected" refusal and the module globals it used.
- `scene_task` lives on the session (`session.scene_task`), not as a per-connection `nonlocal` – the `load_scene` and `interrupt` branches use it.
- Per connection: read the first message. `session.hello` → `attach(ws, client_id, mode)`; `False` → return. Any other first message (legacy clients such as `scripts/dev/talemate_ws.py`) → `attach(ws, f"legacy-{id(ws)}", "take")` and then process that message normally. A connection that closes before any message never attaches (dev readiness probe).
- After attach: `await handler.resync()`, then start the receive loop, a sender that returns as soon as `not session.is_current(ws)`, `send_status`, and the ping task – all per connection, as today.
- On connection loss (`frontend_disconnect`): cancel only this connection's four tasks and `session.detach(ws)`. **Remove** `resolve_all_generation_errors`, `handler.disconnect()`, `scene.active = False`, `continue_scene = False`, `scene_task.cancel()` from that path.
- A later `session.hello` on an already attached connection is ignored.

- [ ] **Step 1: Write the failing tests** in `tests/server/test_session_endpoint.py`. Fixture: `api.reset_session_for_tests()`; monkeypatch `api.WebsocketHandler` with a stub (records `resync` calls, `disconnect` calls, has `scene=None`, `memory`, `queue_put`), monkeypatch `instance.emit_clients_status`/`agent_ready_checks`/`commit_config`/`import_initial_node_definitions` to no-ops. `ScriptedSocket` yields given messages from `recv()` then raises `websockets.exceptions.ConnectionClosedOK(None, None)`.
  - `test_drop_does_not_disconnect_handler` – hello take then close → stub `disconnect` never called; `get_session().owner_id == "a"`; `get_session().socket is None`.
  - `test_bare_handshake_never_attaches` – socket that closes on first `recv` → `owner_id is None`.
  - `test_legacy_first_message_takes_over_and_is_processed` – first message `{"type": "request_scenes_tree"}` → owner starts with `legacy-`, and the stub's `request_scenes_tree` was called.
  - `test_attach_runs_resync` – hello → stub `resync` called once.
  - `test_attach_drains_messages_scheduled_before_it` (real `WebsocketHandler.queue_put` semantics: call `loop.call_soon_threadsafe(queue.put_nowait, {...})` just before `attach`) → after attach the queue is empty.
  - `test_pending_generation_error_ids_skips_done_futures` (in this file, against `client.base`).

- [ ] **Step 2: Run** `uv run pytest tests/server/test_session_endpoint.py -v` – Expected: FAIL.
- [ ] **Step 3: Implement** the edits listed above.
- [ ] **Step 4: Run** `uv run pytest tests/server -v` – Expected: all pass (existing server tests included).
- [ ] **Step 5: Run** `uv run pytest -q --ignore=tests/e2e` – Expected: no failures beyond those `main` already has (run the same command on `main` to compare if any fail).
- [ ] **Step 6: Commit** `git commit -m "feat(session): the scene outlives its connection; attach resyncs"`

### Task 4: Backend panel resyncs – the open world and director chat

**Files:**
- Modify: `src/talemate/server/worlds.py` (`WorldsPlugin.resync`, and `disconnect` is no longer reached on a drop – leave it)
- Modify: `src/talemate/agents/director/chat/websocket_handler.py` (`_running_chats`, `processing` in payload)
- Test: `tests/server/test_worlds_plugin.py` (add), `tests/agents/director/` or `tests/test_director_chat_processing.py` (new, use `tests/_director_test_helpers.py`)

**Interfaces:**
- Consumes: `Plugin.resync` (Task 3).
- Produces:
  - `WorldsPlugin.resync()` → `self._reply("session_world", self._world_info(world) if world else None)`, i.e. `{"type": "worlds", "action": "session_world", ...}` – match the shape `_reply` gives `open_world`.
  - Director chat: a `set[str]` of chat ids with a running task; add in the three places a task is made with `create_task_with_chat_context` (send, regenerate, generate-arc), remove in the done callback (success or error). `_chat_history_payload` gains `"processing": bool`.

- [ ] **Step 1: Write the failing tests:**
  - `test_resync_sends_open_world` – plugin with a world open (use the existing worlds plugin test helpers) → after `await plugin.resync()` the handler's queue holds `action == "session_world"` with the world's id.
  - `test_resync_sends_no_world` – no world → `session_world` with no world.
  - `test_chat_history_reports_processing_while_task_runs` – start a chat send whose generation awaits an `asyncio.Event`; `_chat_history_payload(chat)["processing"] is True`; set the event, let the task finish → `False`.
- [ ] **Step 2: Run** them – Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest tests/server/test_worlds_plugin.py tests/test_director_chat_processing.py -v` – Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "feat(session): resync the open world and running director chats"`

### Task 5: Frontend connection – hello, keep the scene, taken-over notice, Close scene

**Files:**
- Create: `talemate_frontend/src/session.js`
- Create: `talemate_frontend/checks/session.check.mjs`
- Modify: `tests/dev/test_frontend_checks.py` (add `test_session_checks`, same shape as `test_worlds_checks`)
- Modify: `talemate_frontend/src/components/TalemateApp.vue` (`connect`, `onopen`, `onclose`, `onerror`, `handleMessage` system branch, template)
- Modify: `talemate_frontend/src/stores/worlds.js` (`disconnected`, new `session_world` case)
- Modify: `talemate_frontend/src/components/SceneToolsSave.vue` (Close scene item)

**Interfaces:**
- Consumes: the messages in Global Constraints; `scene.closed`, `session_world` (Tasks 3–4).
- Produces (`session.js`, pure, no Vue):
  - `getClientId(storage = globalThis.sessionStorage) -> string` – reads/creates `talemate.clientId` (`crypto.randomUUID()`).
  - `helloMessage(clientId: string, mode: 'resume' | 'take') -> object`.
  - `modeAfterOpen(mode) -> 'resume'` – every automatic reconnect resumes.
  - `nextStateOnAttached(state: {sceneActive: boolean}, data: {scene_active: boolean}) -> {clearScene: boolean}` – `clearScene` when the frontend has a scene but the backend has none.

**TalemateApp behaviour:**
- `data`: `sessionMode: 'take'` (first connect of a page load), `takenOver: false`.
- `onopen`: send `helloMessage(getClientId(), this.sessionMode)` **first**, then set `sessionMode = modeAfterOpen(...)`, then the existing requests.
- `onclose`: set `connected = false`, `connecting = false`, `worldsStore.disconnected()`; **do not** clear `scene`, `sceneActive`, `loading` stays as is; retry only if `reconnect`.
- `onerror`: close the socket; `setNavigation('settings')` only when `!this.sceneActive`.
- `session.attached`: apply `nextStateOnAttached` (clear like `scene.load_failure` does when `clearScene`).
- `session.taken_over`: `reconnect = false`, `takenOver = true`.
- `scene.loaded` with `data.resync`: set `loading = false`, `sceneActive = true`, `showSceneView = true`, close UX interactions and error dialogs (replays follow), `requestAppConfig()`; skip `actAs = null`, the scroll reset, `newSceneNavigationPending`, `clearPrompts()` and the jump to the `main` tab.
- `scene.closed`: same as `scene.load_failure`, then show the scene landing.
- Template: while `!connected && reconnect && sceneActive`, a non-blocking chip/banner "Reconnecting…" in the app bar. While `takenOver`, a persistent overlay: "Open on another device" and a **Use here** button → `takenOver = false`, `reconnect = true`, `sessionMode = 'take'`, `connect()`.
- `SceneToolsSave.vue`: a "Close scene" item (`mdi-close-box-outline`, subtitle "Leave the scene and return to the start page") after the divider, sending `{type: 'close_scene'}`; when `saveRequired`, confirm first with the component's existing confirm-dialog pattern ("Unsaved changes will be lost.").
- `worlds.js`: `disconnected()` only drops the draft render and sets `connected = false` (keeps `currentWorld`); `session_world` sets `currentWorld` to the payload's world, or clears it to `worldState()` when none.

- [ ] **Step 1: Write the failing check** `checks/session.check.mjs` (same harness as `worlds.check.mjs`): client id created once and reused from a fake storage; `helloMessage('x','take')` deep-equals the Global Constraints shape; `modeAfterOpen('take') === 'resume'`; `nextStateOnAttached({sceneActive: true}, {scene_active: false}).clearScene === true`, and `false` for the other three combinations. Add `test_session_checks` to `tests/dev/test_frontend_checks.py`.
- [ ] **Step 2: Run** `uv run pytest tests/dev/test_frontend_checks.py::test_session_checks -v` – Expected: FAIL (module missing).
- [ ] **Step 3: Implement** `session.js`, then the Vue/store edits.
- [ ] **Step 4: Run** the check again – Expected: PASS. Run `uv run pytest tests/dev/test_frontend_checks.py -v` – all pass.
- [ ] **Step 5: Build** `cd talemate_frontend && npm run build` – Expected: build succeeds with no new errors.
- [ ] **Step 6: Commit** `git commit -m "feat(session): the page keeps its scene, says hello, can be taken over"`

### Task 6: Frontend panels – refresh on resync instead of reset

**Files:**
- Modify: `talemate_frontend/src/components/DirectorConsoleChats.vue`
- Modify: `talemate_frontend/src/components/DirectorConsoleSceneDirection.vue`
- Modify: `talemate_frontend/src/components/WorldStateManager.vue`
- Modify: `talemate_frontend/src/components/VisualQueue.vue`
- Modify: `talemate_frontend/src/session.js`, `talemate_frontend/checks/session.check.mjs`

**Interfaces:**
- Consumes: `scene.loaded` `data.resync`, chat payload `processing` (Task 4), replayed `image_generated` with `resync: true` (Task 1).
- Produces: `session.js` `isNewImage(images: object[], message: object) -> boolean` – false when an image with the same `data.request.id` is already in `images` (fall back to comparing `base64` when there is no request id).

**Behaviour:**
- Director chats: on `scene.loaded` with `resync` and an `activeChatId` → request the chat list and that chat's history (no reset of `chatInput`); without an `activeChatId` → `resetChatForNewScene()` as today. On `chat_history`, set `isProcessing = message.processing` when the key is present.
- Scene direction: resync keeps today's reset-and-refetch (it only refetches history) – add nothing but a comment if the reset path already covers it.
- World state manager: on resync call `refreshActiveTab()` instead of `reset()`, so unsaved edits in an open editor are kept and new character images appear.
- Visual queue: store the image's `request.id` with it; skip the message when `!isNewImage(this.images, message)`.

- [ ] **Step 1: Add failing checks** for `isNewImage` (same request id → false; new id → true; no id, same base64 → false).
- [ ] **Step 2: Run** `uv run pytest tests/dev/test_frontend_checks.py::test_session_checks -v` – Expected: FAIL.
- [ ] **Step 3: Implement** `isNewImage` and the four component edits.
- [ ] **Step 4: Run** the check – Expected: PASS; `cd talemate_frontend && npm run build` succeeds.
- [ ] **Step 5: Commit** `git commit -m "feat(session): panels refresh on resync instead of resetting"`

### Task 7: End-to-end – reload, takeover, close scene

**Files:**
- Modify: `tests/e2e/conftest.py` (`page` fixture teardown)
- Modify: `tests/e2e/seed.py` (`close_scene(page)` helper)
- Create: `tests/e2e/test_session_resume.py`

**Interfaces:**
- Consumes: `seed.seed_scene_without_world`, `seed.open_scene`, `seed.send_backend`, the `app`/`page`/`browser` fixtures.
- Produces: `seed.close_scene(page) -> None` – `send_backend(page, {"type": "close_scene"})`. The `page` fixture calls it in teardown inside `try/except Exception: pass`, so no test leaves a scene for the next one (the shared app now keeps scenes across pages).

- [ ] **Step 1: Write the tests** (`TIMEOUT_MS = 30_000`; seed a scene with two messages, e.g. narrator text "The lantern flickers."):
  - `test_reloaded_page_returns_to_the_scene` – open scene, `page.reload()`, dismiss onboarding if shown → the scene's title tab and "The lantern flickers." are visible.
  - `test_another_tab_takes_over_and_use_here_takes_back` – open scene in `page`; a second context page `p2` opens the app → `p2` shows the scene; `page` shows "Open on another device"; click **Use here** on `page` → `page` shows the scene, `p2` shows "Open on another device".
  - `test_waking_tab_does_not_steal` – open scene in `page`; `page.context.set_offline(True)` and close its backend socket via `window.__e2eSockets` (the tab is now "asleep", retrying); `p2` opens the app and shows the scene; `page.context.set_offline(False)` → within 10 s `page` shows "Open on another device" (its `resume` was refused) and `p2` still shows the scene and no notice.
  - `test_close_scene_returns_to_start` – open scene, Save menu → "Close scene" → scene title tab gone; reload → still no scene.
- [ ] **Step 2: Run** `guix shell -m manifest.scm -- uv run --no-sync pytest tests/e2e/test_session_resume.py -m e2e -v` – Expected: PASS (they exercise Tasks 3–6; if one fails, fix the owning task's code, not the test).
- [ ] **Step 3: Run the whole e2e suite** `guix shell -m manifest.scm -- uv run --no-sync pytest tests/e2e -m e2e -n 4 -v` – Expected: no new failures (the teardown keeps tests independent).
- [ ] **Step 4: Commit** `git commit -m "test(e2e): a scene survives reloads and moves between tabs"`

### Task 8: Manual check on the real thing

- [ ] **Step 1:** Run the app locally with a real client (`./start.sh` or the dev runner), load the simulation suite, send a message, close the tab while it generates, reopen → the reply is there and the input box is live.
- [ ] **Step 2:** Same with director chat: send, close, reopen → the reply is in the chat; while still generating the chat shows it is busy.
- [ ] **Step 3:** World editor: generate a character image, close the tab, reopen → the image is in the character's visuals and in the visual queue once.
- [ ] **Step 4:** Report results to the user; the phone test over Tailscale happens after merge + `gpu-server/talemate-deploy` (the user's call).
