# Persistent session: the scene survives a lost connection

## Why

Talemate is now used from a phone over Tailscale. When the phone sleeps, the
browser drops (or kills) the websocket, the backend sees the failed ping
within a second and tears the scene down: the scene task is cancelled, the
memory DB and the open world are closed, pending generation-error dialogs are
cancelled. The frontend wipes its scene state too. Anything not yet saved is
gone, and a scene that has no file yet (the simulation suite start) cannot be
auto-saved at all.

The goal, in the user's words: send a message, lock the phone while it
generates, come back to it, even on the very first turn before there is a save
button.

## Goals

- A dropped connection changes nothing on the backend. The loaded scene, a
  running generation, the scene loop waiting for input, the open world, a
  pending generation-error dialog all carry on.
- A new connection (same tab reconnecting, or a freshly opened page after the
  mobile browser killed the tab) attaches to the live session and is brought
  fully up to date: scene status, the full message history, world state,
  agent/client status, the pending input prompt, open generation-error
  dialogs.
- While disconnected the frontend keeps the scene on screen with a
  "Reconnecting…" indicator instead of clearing it.
- One owner at a time, identified per browser tab (a client id kept in
  page memory; not `sessionStorage`, which a duplicated tab copies):
  - the same tab reconnecting (phone waking) silently resumes, even if the
    backend still holds its old half-open socket;
  - a different tab's *automatic* reconnect while another tab owns the
    session is refused: it shows "Open on another device" and stops
    retrying, so a waking desktop never steals the session from the phone;
  - a fresh page load or the **Use here** button takes the session over on
    purpose; the displaced tab is told (`session.taken_over`), shows the
    same notice, and stops retrying.

## Non-goals

- Surviving a backend restart. An unsaved scene is still lost then.
- Several devices viewing the same session at once.
- Restoring the node editor and the prompts view: they load fresh when
  opened.
- Mobile UI work (the director recommended-actions wrapping is a separate
  change).

## Anti-goals

- Duplicated or reordered messages after a resync.
- A generation finishing while disconnected and its result never appearing.

## Approaches considered

1. **Save on disconnect, reload on reconnect.** Small, but a running
   generation is still cancelled and the user sees a reload. Rejected: does
   not meet "close while it gens".
2. **Session outlives the connection (chosen).** The backend keeps the
   `WebsocketHandler`, its scene and its out-queue alive across connections;
   a new socket is attached to it and receives a resync.
3. **Detach the scene into a separate session object** owned by the server
   instead of the handler. Cleaner in theory, but every plugin and agent
   websocket handler is built around `WebsocketHandler`; a large refactor
   that makes upstream merges harder. Rejected.

## Design

### Backend (`src/talemate/server/api.py`, `websocket_server.py`)

- A connection is only attached once it sends a hello message
  (`{"type": "session.hello", "client_id": ..., "mode": "resume" | "take"}`),
  not on the bare handshake, so readiness probes (e.g.
  `scripts/dev/talemate_app.py` `_ws_handshake`) never displace anyone.
  The backend remembers the owner's client id even while no socket is
  attached. `resume` from the owner id, or from anyone when there is no
  owner, attaches; `resume` from another id while an owner exists is refused
  with `session.taken_over`; `take` always attaches and displaces.
- Module-level session: one `WebsocketHandler` plus its `message_queue`,
  created on the first connection and reused by later ones. The handler stops
  holding a fixed socket; the per-connection tasks (receive loop, sender,
  ping) belong to the connection.
- On connection loss: cancel only that connection's tasks. Do **not** call
  `handler.disconnect()`, cancel the scene task, deactivate the scene or
  resolve pending generation errors. `send_status` (client status / config
  commit) may keep running or be per-connection; builder's call.
- On attach while another socket is still open: if it belongs to a
  different client id, send it `{"type": "system", "id":
  "session.taken_over"}` first; close it, then attach the new one. This
  replaces the current "Another Talemate frontend is already connected"
  refusal.
- Messages queued while no socket is attached are discarded on attach,
  immediately before the resync, so the resync is the single source of truth
  and nothing is duplicated. Messages produced after attach (e.g. a
  generation still running) flow normally.
- Resync on attach, when a scene is loaded and active: send `scene.loaded`
  (the frontend and several components already refresh on it), emit scene
  status, `emit_history()`, world state, agent and client status; re-send
  the last `request_input` payload if `handler.waiting_for_input`; re-send
  open generation-error dialogs (keep the emitted payload alongside each
  future in `_generation_error_futures`); re-send the worlds store's state
  for the open world. When no scene is loaded, attach is just a plain
  connect.
- Panels the user works with from the phone are restored too, through a
  resync hook on the plugin / agent websocket handlers that need it:
  - **director chat**, including a reply that was generating while away;
  - **director scene-direction** actions;
  - **UX choice prompts** pending in the scene;
  - **world-state editor**, in particular character images: the user adds
    them and wants to lock the phone while they generate, then find them
    there. Images or other visual generations that finished while away must
    appear (as scene assets / in the editor) after resync.
- The resync must not reset scene-side state (it only emits).

### Frontend (`talemate_frontend/src/components/TalemateApp.vue`, worlds store)

- `onclose`: keep `scene`, `sceneActive` and the views; set `connected =
  false` and show a non-blocking "Reconnecting…" indicator. Keep the
  existing retry loop.
- `scene.loaded` arriving without a pending `load_scene` request must behave
  like a resync: re-render the scene without the one-time new-scene
  navigation jumps where they would be disruptive. Builder's call on how to
  tell the two apart (a `resync: true` flag in the payload is suggested).
- Generate a client id per page in page memory; send `session.hello`
  on open with `mode: "take"` on the first connect of a page load or after
  **Use here**, and `mode: "resume"` on automatic reconnects.
- `session.taken_over`: set `reconnect = false`, show "Open on another
  device" with a **Use here** button that reconnects (and so takes the
  session back).
- Worlds store: `disconnected()` must no longer assume the backend closed
  the world.

## Left to the builder

- Exact message shapes, the resync flag, and whether `send_status` is
  per-connection.
- Tests: backend tests for attach/detach/takeover/resync with a fake socket;
  verify by hand with the real app (load the simulation suite, send, kill the
  tab mid-generation, reopen).
