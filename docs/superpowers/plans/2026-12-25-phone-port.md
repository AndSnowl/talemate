# Phone branch port: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Branch `phone` (from upstream release 0.40.1, worktree `~/Projects/fantasymate/talemate-phone`) gets the fork's dev/test tooling , the persistent session and the user's `@`/`~` input change, without any of the fork's fantasymate/worlds/cultures/languages work.

**Architecture:** The fork (`~/Projects/fantasymate/talemate`, branch `main`) has both pieces, built on 0.39.0. Tooling is copied file by file and stripped of fantasymate dependencies; the persistent session is ported commit by commit (cherry-pick, resolving against 0.40.1), dropping everything that exists only for fantasymate worlds.

**Tech Stack:** Python 3.11 asyncio websockets backend, Vue 3 + Vuetify + Pinia frontend, pytest (+ pytest-asyncio auto mode), Playwright e2e, node checks; tooling runs inside `guix shell -m manifest.scm -- uv run --no-sync <cmd>`.

**Spec:** `docs/superpowers/specs/2026-12-25-persistent-session-design.md` (approved by the user; its plan `docs/superpowers/plans/2026-12-25-persistent-session.md` describes the original build). The worlds-plugin resync in the spec does not apply here: upstream has no worlds plugin.

## Global Constraints

- Base is upstream tag `0.40.1`. Upstream app behaviour stays as 0.40.1 except for what the persistent session spec changes.
- Nothing from the fork's fantasymate work comes across: no `src/talemate/world/`, `server/worlds.py`, worlds/cultures/languages/names components or stores, fantasymate branding (`FmWordmark`, theme engine changes), probes (`scripts/dev/probe_*`), mypy config for `talemate.world`.
- No change to how upstream builds or runs (`install.sh`, `start*.sh`, Docker files) beyond adding dev-only files and the `playwright` dev dependency.
- New upstream 0.40 features (playthrough mode, settings-page clients/agents, etc.) must keep working with the session: a resync must restore them the way it restores the rest of the scene where the spec's lists apply.
- Commits end with the attribution lines in the session's reminder.

## Review Focus

1. **Playthrough mode** (new in 0.40, `playthroughActive` in TalemateApp): reloading the page mid-playthrough must come back into the same playthrough state, not the normal scene view. Test in Task 2 (`test_reload_keeps_playthrough` if playthrough can be started without a model; otherwise a note in the report saying how it was checked).
2. **Upstream message types added in 0.40** that the frontend expects on scene load: a resync must send them like a load does (`scene.loaded` resync path). Covered by Task 2's e2e reload test comparing panels before/after.
3. **Director chat / scene direction changed upstream** (`agents/director/chat/websocket_handler.py`): the "reply finishes while no tab is attached" behaviour must still hold. Test in Task 2 (port of the director chat resync tests).
4. **Visual assets changed upstream** (`scene_assets.py`, `wsh-visualize.json`, `AssetAttachmentContext`): the backend auto-save of cover/scene-asset images while detached must use 0.40's asset API. Test in Task 2 (port of `tests/test_scene_assets.py` additions).
5. **Legacy client** (a tab that never sends `session.hello`): still works as a take. Test in Task 2 (port of the endpoint tests).

---

### Task 1: Dev and test tooling

**Files (copy from the fork's `main`, then edit):**
- `manifest.scm`
- `scripts/dev/talemate_app.py`, `scripts/dev/talemate_ws.py`, `scripts/dev/browser.py`, `scripts/dev/look.py`, `scripts/dev/test_config.example.yaml` (and `ai_helpers.py` only if one of these imports it)
- `tests/e2e/__init__.py`, `tests/e2e/conftest.py`, `tests/e2e/seed.py`, `tests/e2e/test_browser_smoke.py`, `tests/e2e/test_fixtures.py`, `tests/e2e/test_runner.py`
- `tests/dev/test_frontend_checks.py` (keep only checks whose module exists upstream; `sceneTextParser.check.mjs` if `sceneTextParser` exists in 0.40.1)
- `pyproject.toml`: add `playwright>=1.40` where the fork has it; pytest config (markers `e2e`, asyncio mode) as the fork has it — nothing else from the fork's pyproject.
- `.gitignore`: add `.test-artifacts/`, `.superpowers/`, `.mypy_cache/`.

**Interfaces:**
- Produces: `talemate_app.py start [--ai] [--root DIR]` / `stop --root DIR` working against this tree; e2e fixtures `app`, `page`; seed helpers `seed_scene_without_world(...)`, `open_scene(page, scene_path)` (drop `seed_world`, `seed_fm_world` and anything else that needs fantasymate code).

- [ ] **Step 1:** Copy the files; remove fantasymate-only imports, fixtures and seeds; make `talemate_app.py` start this tree's backend and frontend.
- [ ] **Step 2:** `guix shell -m manifest.scm -- uv sync` (plus `playwright install chromium` if the browser is missing), `npm ci` in `talemate_frontend`.
- [ ] **Step 3: Run** `guix shell -m manifest.scm -- uv run --no-sync pytest tests/e2e -m e2e -v` — Expected: smoke/fixtures/runner tests PASS.
- [ ] **Step 4: Run** `guix shell -m manifest.scm -- uv run --no-sync pytest -q --ignore=tests/e2e -n 8` — Expected: same pass/fail as plain 0.40.1 (record the baseline count in the report; failures that exist on untouched 0.40.1 are not this task's).
- [ ] **Step 5: Commit** `chore(dev): Guix shell, dev runner and Playwright e2e harness`

### Task 2: Persistent session

**Source commits** (fork, in order): `4f448ad0 6dd9278a 83a026a8 ae89ef20 7c3f2844 cb40e3de cd0dfb05 57ecff1c 7ca2d270 b95a8794 78585c25 21530d0c 9aa97457 af50b268 962cf36f af027763 5c4fbb7b`.

**Files:** whatever those commits touch, minus fantasymate-only files (`src/talemate/server/worlds.py`, `talemate_frontend/src/stores/worlds.js`, `talemate_frontend/checks/worlds.check.mjs`, `tests/server/test_worlds_plugin.py`, `tests/e2e/worlds/*`) and minus the worlds parts of shared files (e.g. `WorldsPlugin.resync`, worlds store resets in `TalemateApp.vue`, the take-only jump to the Worlds tab).

**Interfaces:**
- Consumes: Task 1's e2e harness.
- Produces (unchanged from the fork): `session.hello {client_id, mode: resume|take}`, `session.taken_over`, `session.attached {scene_active}`, resync with `resync: true` flags, `close_scene` → `scene.closed`; frontend `session.js` (`draftKey/loadDraft/saveDraft/draftAfterKeyChange`, client id), Close scene in the Save menu.

- [ ] **Step 1:** Cherry-pick each commit in order onto `phone`; resolve each conflict against 0.40.1's code (keep upstream's new behaviour, add the session's), drop the fantasymate parts; one commit per source commit, same subject line.
- [ ] **Step 2: Run** after each commit that touches tests: the tests it touches. After the last: `guix shell -m manifest.scm -- uv run --no-sync pytest tests/server/test_session.py tests/server/test_session_endpoint.py tests/test_director_chat_processing.py tests/test_scene_assets.py -v`, `pytest tests/dev/test_frontend_checks.py -v`, `pytest tests/e2e/test_session_resume.py -m e2e -v` — Expected: PASS.
- [ ] **Step 3:** Add the Review Focus tests 1–5 above where the ported tests don't already cover them.
- [ ] **Step 4: Run** full backend suite (`-n 8`), full e2e, `npm run build` — Expected: no failures beyond Task 1's recorded baseline.
- [ ] **Step 5:** Commits are already made per source commit; add a final `test(session): ...` commit for Step 3's tests.

### Task 3: `@` writes out the described action; old `@` moves to `~`

The user's live deploy carries this as user-template overrides built by `~/Projects/talemate-tweaks` (not a git repo; read-only source for this task). Design: `~/Projects/talemate-tweaks/docs/specs/2026-12-23-at-action-design.md` (read it, including the Amendment — the Amendment's routing is the one to build). Ledger with review findings and rulings: `~/Projects/talemate-tweaks/progress.md`.

**Files:**
- Modify: `src/talemate/game/engine/nodes/modules/scene/process-input.json` — make it equal to what `~/Projects/talemate-tweaks/modules/build_override.py` produces from the 0.40.1 stock file (run the builder on this tree's stock file; the result must match `~/Projects/talemate-tweaks/modules/process-input.json` when the stock input is the same).
- Modify: `src/talemate/prompts/templates/conversation/dialogue.jinja2` — the `[render]` switch from `~/Projects/talemate-tweaks/prompts/conversation/dialogue.jinja2` written directly into the stock template (no masked copy).
- Create: `src/talemate/prompts/templates/conversation/render-action.jinja2` (copy from the tweaks).
- Modify: the frontend input hint chips (find the "Text after '@' is the directive" text): `@` hint describes the new behaviour ("Text after '@' is written out as the character's action"), new `~` hint ("Text after '~' directs the character's next turn").
- Test: `tests/test_at_action.py` — port `~/Projects/talemate-tweaks/tests/check_render_action.py`, `check_converse_render.py`, `check_graph.py` to pytest (same cases: render template sections; `[render]` marker selects render-action; empty `@` falls back to stock prompt; regenerate keeps the marker; `~` checked on raw text and gives stock `@` behaviour; graph loads with talemate's loader).

**Interfaces:** none consumed or produced for other tasks.

- [ ] **Step 1:** Write `tests/test_at_action.py` from the check scripts; run it — Expected: FAIL on stock 0.40.1 (the check scripts' RED cases).
- [ ] **Step 2:** Apply the three source changes and the hint text.
- [ ] **Step 3: Run** `guix shell -m manifest.scm -- uv run --no-sync pytest tests/test_at_action.py -v` and the backend suite — Expected: PASS, no new failures.
- [ ] **Step 4: Commit** `feat(input): @ writes out the described action, ~ keeps the old @`
- [ ] **Deploy note (controller, not this task):** once the server runs this branch, the user-template copies `templates/modules/process-input.json` and `templates/prompts/conversation/{dialogue,render-action}.jinja2` in `/home/ai/Frontends/talemate` must be removed, or they mask the built-in files.
