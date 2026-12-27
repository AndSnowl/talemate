"""Seed a running isolated app's root with scenes, for e2e tests.

The scene files are built by Talemate's own classes (``Scene.save``), in a
subprocess that runs the *copy's* code (``backend_env(root)``, cwd = root),
so the files match exactly what the running app reads and writes.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
RESULT_PREFIX = "SEED_RESULT "
SCENE_TITLE_TIMEOUT_MS = 60_000


# Same import-by-path as conftest._load_script, duplicated because conftest
# imports this module (importing conftest from here would be circular).
def _load_talemate_app():
    if "talemate_app" in sys.modules:
        return sys.modules["talemate_app"]
    spec = importlib.util.spec_from_file_location(
        "talemate_app", _REPO_ROOT / "scripts" / "dev" / "talemate_app.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["talemate_app"] = module
    spec.loader.exec_module(module)
    return module


# Runs inside the copy (PYTHONPATH=<root>/src). argv[1] is a JSON spec; the
# last stdout line is RESULT_PREFIX + JSON.
_SCENE_SCRIPT = """
import asyncio, json, sys
from pathlib import Path

import talemate.instance as instance
from talemate.character import Character
from talemate.scene_message import CharacterMessage, NarratorMessage
from talemate.tale_mate import Scene
from talemate.world_state import WorldState


async def main(spec):
    scene = Scene()
    scene.name = spec["title"]
    scene.title = spec["title"]
    scene.project_name = spec["project"]
    scene.filename = spec["project"] + ".json"
    scene.intro = spec.get("intro") or ""

    player_names = {
        item["name"] for item in spec.get("characters") or [] if item.get("is_player")
    }
    for message in spec.get("messages") or []:
        speaker = message.get("character")
        if speaker:
            scene.history.append(
                CharacterMessage(
                    message=CharacterMessage.with_name_prefix(speaker, message["text"]),
                    source="player" if speaker in player_names else "ai",
                )
            )
        else:
            scene.history.append(NarratorMessage(message=message["text"]))

    ws = dict(spec.get("world_state") or {})
    ws.setdefault("anchor_message_ids", [m.id for m in scene.history])
    if spec.get("location") is not None:
        ws.setdefault("location", spec["location"])
    scene.world_state = WorldState(**ws)

    # Inline, rather than tests._director_test_helpers.add_character_to_scene:
    # that module isn't importable here (this script runs under the
    # isolated copy's own PYTHONPATH, which has no tests/ on it).
    # `Scene.add_actor` always looks up the memory agent (even when
    # `commit_to_memory=False` it only skips *using* it), and a config save
    # right after also probes every registered agent's status, so a
    # placeholder with just enough surface is registered in this bare
    # subprocess, which never starts the real agent manager.
    if any(item.get("active", True) for item in spec.get("characters") or []):
        class _PlaceholderMemoryAgent:
            async def emit_status(self):
                return None

        instance.AGENTS.setdefault("memory", _PlaceholderMemoryAgent())

    for item in spec.get("characters") or []:
        character = Character(
            name=item["name"],
            description=item.get("description", ""),
            base_attributes={},
            details={},
            color="#fff",
            shared=item.get("shared", False),
            is_player=item.get("is_player", False),
        )
        if item.get("active", True):
            actor_cls = scene.Player if character.is_player else scene.Actor
            actor = actor_cls(character, None)
            await scene.add_actor(actor, commit_to_memory=False)
            if character.name not in scene.active_characters:
                scene.active_characters.append(character.name)
        else:
            scene.character_data[character.name] = character

    result = {}
    await scene.save(force=True)
    result["scene_path"] = scene.full_path
    print(RESULT_PREFIX + json.dumps(result))


asyncio.run(main(json.loads(sys.argv[1])))
"""

_WORKER_SRC = r"""
import contextlib, io, json, sys, traceback
for line in sys.stdin:
    req = json.loads(line)
    buf = io.StringIO()
    ok = True
    try:
        sys.argv = ["-c", req["spec"]]
        # A fresh process started message ids at 1; keep that per seed.
        if "talemate.scene_message" in sys.modules:
            sys.modules["talemate.scene_message"].reset_message_id()
        with contextlib.redirect_stdout(buf):
            exec(compile(req["script"], "<seed>", "exec"), {"__name__": "__seed__", "RESULT_PREFIX": req["prefix"]})
    except BaseException:
        ok = False
        buf.write(traceback.format_exc())
    sys.__stdout__.write(json.dumps({"ok": ok, "out": buf.getvalue()}) + "\n")
    sys.__stdout__.flush()
"""

_WORKERS: dict = {}


def _worker(root: Path):
    key = str(Path(root).resolve())
    proc = _WORKERS.get(key)
    if proc is None or proc.poll() is not None:
        env = _load_talemate_app().backend_env(Path(root))
        proc = subprocess.Popen(
            [sys.executable, "-c", _WORKER_SRC],
            cwd=root,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        _WORKERS[key] = proc
    return proc


def _run_in_copy(root: Path, script: str, spec: dict) -> dict:
    """Run ``script`` with the copy's code in ``root``; return its result JSON."""
    root = Path(root)
    proc = _worker(root)
    proc.stdin.write(
        json.dumps(
            {"script": script, "spec": json.dumps(spec), "prefix": RESULT_PREFIX}
        )
        + "\n"
    )
    proc.stdin.flush()
    reply = json.loads(proc.stdout.readline())
    lines = [ln for ln in reply["out"].splitlines() if ln.startswith(RESULT_PREFIX)]
    if not reply["ok"] or not lines:
        raise RuntimeError(f"seeding in {root} failed:\n{reply['out']}")
    return json.loads(lines[-1][len(RESULT_PREFIX) :])


def seed_scene_without_world(
    root: Path,
    project: str = "e2e-plain",
    *,
    intro: str = "",
    location: str | None = None,
    messages: list[dict] = (),
    characters: list[dict] = (),
    world_state: dict | None = None,
) -> Path:
    """Create a minimal scene in ``<root>/scenes/<project>/``; return its path.

    ``messages`` items are ``{"text": str, "character": str|None}``, appended
    to the scene's history as a ``CharacterMessage`` (``"Name: text"``) when
    ``character`` is given, else as a ``NarratorMessage``. ``characters``
    items are ``{"name", "description"="", "active": bool=True,
    "is_player": bool=False}``: active ones are added via a real ``Actor``
    (``Player`` when ``is_player``, ``commit_to_memory=False``), inactive
    ones go only into ``scene.character_data``.

    ``world_state`` is passed straight to ``WorldState(**world_state)``, with
    ``anchor_message_ids`` defaulted to every seeded message's id.
    """
    result = _run_in_copy(
        root,
        _SCENE_SCRIPT,
        {
            "project": project,
            "title": project,
            "intro": intro,
            "location": location,
            "messages": list(messages),
            "characters": list(characters),
            "world_state": world_state,
        },
    )
    return Path(result["scene_path"])


# Installed by the ``page`` fixture (context.add_init_script) before the app's
# code runs: records every WebSocket the page opens, so ``open_scene`` can
# send on the app's own backend connection (the scene is per connection).
SOCKET_HOOK_JS = """
(() => {
    const Native = window.WebSocket;
    const sockets = [];
    window.__e2eSockets = sockets;
    window.WebSocket = class extends Native {
        constructor(...args) {
            super(...args);
            sockets.push(this);
        }
    };
})();
"""

# The app's backend socket: open, and not vite's HMR socket.
_BACKEND_SOCKET_JS = """
() => (window.__e2eSockets || []).filter(
    (s) => s.readyState === WebSocket.OPEN && s.protocol !== "vite-hmr"
).pop()
"""


def dismiss_onboarding(page, timeout_ms: float = 60_000) -> None:
    """Close the first-run onboarding wizard, if it opens.

    The app opens it when its config has no AI client (a run started
    without ``--ai``), and remembers a dismissal only per page. With a
    client configured it never opens. The app bar alone can't tell those
    apart (it shows before the config arrives), so wait for whichever comes
    first: the wizard's Skip button, or a configured client listed in the
    Clients drawer (``data-testid="ai-client"``), which means the config has
    a client and the wizard won't open.
    """
    skip = page.get_by_role("button", name="Skip setup for now")
    client = page.get_by_test_id("ai-client")
    skip.or_(client).first.wait_for(state="visible", timeout=timeout_ms)
    if skip.is_visible():
        skip.click()
        skip.wait_for(state="hidden", timeout=10_000)


_WATCH_READY_JS = """
() => {
    window.__e2eReady = false;
    for (const s of window.__e2eSockets.filter((s) => s.protocol !== 'vite-hmr')) {
        s.addEventListener('message', (e) => {
            try {
                if (JSON.parse(e.data).type === 'request_input') window.__e2eReady = true;
            } catch (err) { /* not json */ }
        });
    }
}
"""


def open_scene(page, scene_path: Path) -> None:
    """Load ``scene_path`` in the UI the way Load Scene does, wait for its title.

    Sends ``{"type": "load_scene", "file_path": ...}`` on the app's websocket
    (what ``SceneLanding.vue`` sends) and waits until the scene's title shows
    in the story view's scene header (``scene_title``). Needs a page from the
    ``page`` fixture, which installs ``SOCKET_HOOK_JS``.
    """
    scene_path = Path(scene_path)
    data = json.loads(scene_path.read_text())
    title = data.get("title") or data.get("name")
    if page.evaluate("() => window.__e2eSockets === undefined"):
        raise RuntimeError("open_scene needs a page with seed.SOCKET_HOOK_JS installed")
    page.wait_for_function(f"!!({_BACKEND_SOCKET_JS})()", timeout=60_000)
    page.evaluate(_WATCH_READY_JS)
    page.evaluate(
        f"(path) => ({_BACKEND_SOCKET_JS})().send("
        "JSON.stringify({type: 'load_scene', file_path: path}))",
        str(scene_path),
    )
    scene_title(page, title).wait_for(state="visible", timeout=SCENE_TITLE_TIMEOUT_MS)
    # the end of the scene's start-up: the backend's first request_input (the
    # app has handled it by then). A message a test injects earlier can be
    # dropped by the start-up's own messages (a scene message removes a
    # pending player choice, history replaces the list).
    page.wait_for_function("() => window.__e2eReady", timeout=SCENE_TITLE_TIMEOUT_MS)


def scene_title(page, title: str):
    """The loaded scene's title in the story view's scene header."""
    return page.locator("h1.scene-header__title", has_text=title)


def send_backend(page, payload: dict, *, timeout_ms: float = 60_000) -> None:
    """Send ``payload`` on the page's backend socket, the way the app itself does.

    Needs a page with a scene already open (``open_scene``), on the same
    backend connection the app's own UI sends on; waits up to
    ``timeout_ms`` for that socket to be open.
    """
    page.wait_for_function(f"!!({_BACKEND_SOCKET_JS})()", timeout=timeout_ms)
    page.evaluate(
        f"(data) => ({_BACKEND_SOCKET_JS})().send(JSON.stringify(data))",
        payload,
    )


def inject_frontend_message(page, payload: dict, *, timeout_ms: float = 60_000) -> None:
    """Hand ``payload`` to the app as if the backend had sent it.

    Dispatches a ``message`` event on the app's backend socket (so its own
    ``onmessage`` handler runs), to render suggestions, UX prompts or chat
    history without a model.
    """
    page.wait_for_function(f"!!({_BACKEND_SOCKET_JS})()", timeout=timeout_ms)
    page.evaluate(
        f"(data) => ({_BACKEND_SOCKET_JS})().dispatchEvent("
        "new MessageEvent('message', {data: JSON.stringify(data)}))",
        payload,
    )


def close_scene(page, *, timeout_ms: float = 60_000) -> None:
    """Close the backend's scene (what Save menu -> "Close scene" sends).

    The app keeps its scene across pages now, so a test that opened one
    closes it, and the next test starts with no scene. ``timeout_ms`` as
    in ``send_backend``.
    """
    send_backend(page, {"type": "close_scene"}, timeout_ms=timeout_ms)
