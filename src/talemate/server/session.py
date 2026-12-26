"""
Session state that outlives a single websocket connection.
"""

import asyncio
import collections
import copy
import json
import math
import time
from typing import Any, Callable, Literal

import structlog

log = structlog.get_logger("talemate.server.session")

__all__ = [
    "SessionMemory",
    "Session",
    "TAKEN_OVER",
    "IMAGE_REPLAY_LIMIT",
    "RESUME_IMAGE_WINDOW",
]

TAKEN_OVER = {"type": "system", "id": "session.taken_over", "data": {"hidden": True}}

IMAGE_REPLAY_LIMIT = 20

# how many recent input acknowledgements a resync replays
INPUT_ACK_REPLAY_LIMIT = 5

# a resume replays the images from this long before the old connection
# stopped being current (seconds): what that tab may not have received
RESUME_IMAGE_WINDOW = 60.0

# UX element kinds that wait for an answer and end with a `close`; the
# others (notices) are shown once and never closed, so they aren't kept
AWAITED_UX_KINDS = ("choice", "text_input")


class SessionMemory:
    """
    Remembers the outgoing messages a reconnecting client needs to see again.

    Messages are recorded as they are sent and replayed (flagged with
    ``resync``) to a client that attaches to an existing session.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._ux: dict[str, dict] = {}
        self._errors: dict[str, dict] = {}
        # director chat action confirmations by id: (recorded at, message)
        self._confirmations: dict[str, tuple[float, dict]] = {}
        # (recorded at, message)
        self._images: collections.deque[tuple[float, dict]] = collections.deque(
            maxlen=IMAGE_REPLAY_LIMIT
        )
        self._input_prompt: dict | None = None
        # the latest `processing_input`s that answer a page's own `interact`
        # (they carry the page's `input_id`); a page whose socket died before
        # its ack arrived still learns its text was taken, even if the turn
        # has already ended. Several, so another device's ack doesn't push
        # out this one's; pages match them by id.
        self._input_acks: collections.deque[dict] = collections.deque(
            maxlen=INPUT_ACK_REPLAY_LIMIT
        )

    def record(self, message: dict) -> None:
        try:
            self._record(message)
        except Exception as exc:
            # memory is best effort, it must never break message delivery
            log.debug("session memory record failed", error=exc)

    def _record(self, message: dict) -> None:
        message_type = message.get("type")
        data = message.get("data")
        if not isinstance(data, dict):
            data = {}

        if message_type == "ux":
            action = data.get("action")
            if action == "present":
                ux_id = message.get("id")
                element = data.get("element")
                kind = element.get("kind") if isinstance(element, dict) else None
                if ux_id is not None and kind in AWAITED_UX_KINDS:
                    self._ux[ux_id] = message
            elif action == "close":
                self._ux.pop(data.get("ux_id"), None)
        elif message_type == "generation_error":
            request_id = data.get("request_id")
            if request_id is not None:
                self._errors[request_id] = message
        elif message_type == "image_generated":
            self._images.append((self._clock(), message))
        elif message_type == "request_input":
            self._input_prompt = message
        elif message_type == "processing_input":
            if message.get("input_id") is not None:
                self._input_acks.append(message)
        elif message_type == "request_action_confirmation":
            confirm_id = data.get("id")
            if confirm_id is not None:
                self._confirmations[confirm_id] = (self._clock(), message)
        elif message_type == "director":
            action = message.get("action")
            if action == "confirm_action_processed":
                self._confirmations.pop(message.get("id"), None)
            elif action == "chat_done":
                chat_id = message.get("chat_id")
                for confirm_id, (_, stored) in list(self._confirmations.items()):
                    if stored.get("data", {}).get("chat_id") == chat_id:
                        del self._confirmations[confirm_id]

    def _pending_confirmations(self) -> list[dict]:
        """The confirmations still open, their timers set to the time left."""
        now = self._clock()
        messages = []
        for confirm_id, (recorded_at, message) in list(self._confirmations.items()):
            data = dict(message.get("data") or {})
            timer = data.get("timer")
            if timer:
                remaining = timer - (now - recorded_at)
                if remaining <= 0:
                    # the confirm node gave up waiting
                    del self._confirmations[confirm_id]
                    continue
                data["timer"] = math.ceil(remaining)
            messages.append({**message, "data": data})
        return messages

    def replay(
        self,
        waiting_for_input: bool,
        pending_error_ids: set[str],
        images_since: float | None = None,
    ) -> list[dict]:
        """
        The messages to send a client that attaches, flagged ``resync``.

        Images come last (they are the heavy part); ``images_since`` keeps
        only those recorded at or after that time, otherwise all kept ones.
        """
        # errors that are no longer pending were answered or cancelled
        self._errors = {
            request_id: message
            for request_id, message in self._errors.items()
            if request_id in pending_error_ids
        }
        messages = [
            *self._ux.values(),
            *self._errors.values(),
            *self._pending_confirmations(),
        ]
        messages.extend(self._input_acks)
        if waiting_for_input and self._input_prompt is not None:
            messages.append(self._input_prompt)
        messages.extend(
            message
            for recorded_at, message in self._images
            if images_since is None or recorded_at >= images_since
        )
        return [{**copy.copy(message), "resync": True} for message in messages]

    def clear_scene(self) -> None:
        """Drop scene-bound state (scene load / close); images and errors stay."""
        self._ux.clear()
        self._confirmations.clear()
        self._input_prompt = None
        self._input_acks.clear()


class Session:
    """
    The one loaded scene and its handler, owned by one client tab at a time.

    The websocket connection comes and goes; the session stays.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self.handler = None
        self.queue: asyncio.Queue = asyncio.Queue()
        self.memory = SessionMemory(clock=clock)
        self.owner_id: str | None = None
        self.socket: Any | None = None
        self.scene_task: asyncio.Task | None = None
        # when the last current socket stopped being current
        self.detached_at: float | None = None
        # for the resync of the latest attach: replay images recorded since
        # then (`SessionMemory.replay`), `None` for the last ones kept
        self.replay_images_since: float | None = None
        # closes of displaced sockets still running (kept so they aren't
        # garbage collected mid-close)
        self._closing: set[asyncio.Task] = set()

    def may_attach(self, client_id: str, mode: Literal["resume", "take"]) -> bool:
        if mode == "take":
            return True
        return self.owner_id is None or self.owner_id == client_id

    async def attach(
        self, socket, client_id: str, mode: Literal["resume", "take"]
    ) -> bool:
        if not self.may_attach(client_id, mode):
            await self._send_taken_over_and_close(socket)
            return False

        # claim the session synchronously, before any await, so overlapping
        # attaches each see a consistent current socket and owner
        now = self._clock()
        previous, self.socket = self.socket, socket
        previous_owner, self.owner_id = self.owner_id, client_id

        if mode == "take":
            # a fresh page: it has none of the images
            self.replay_images_since = None
        else:
            stopped = now if previous is not None else self.detached_at
            self.replay_images_since = (
                None if stopped is None else stopped - RESUME_IMAGE_WINDOW
            )

        if previous is not None and previous is not socket:
            # a half-open socket's close can take seconds: never wait for it
            if previous_owner != client_id:
                closing = self._send_taken_over_and_close(previous)
            else:
                closing = self._close(previous)
            task = asyncio.create_task(closing)
            self._closing.add(task)
            task.add_done_callback(self._closing.discard)

        # let callbacks scheduled with call_soon_threadsafe land, then drop
        # everything queued for the previous connection
        await asyncio.sleep(0)
        if self.socket is not socket:
            # a later attach took over meanwhile: the queue is its now
            return False
        while True:
            try:
                self.queue.get_nowait()
            except asyncio.QueueEmpty:
                break
        self._set_frontend_attached(True)
        return True

    def detach(self, socket) -> None:
        if socket is self.socket:
            self.socket = None
            self.detached_at = self._clock()
            self._set_frontend_attached(False)

    def is_current(self, socket) -> bool:
        return socket is not None and socket is self.socket

    def _set_frontend_attached(self, attached: bool) -> None:
        # while nothing is attached the handler only records into memory,
        # so the queue doesn't grow with messages nobody will read
        if self.handler is not None:
            self.handler.frontend_attached = attached

    async def _send_taken_over_and_close(self, socket) -> None:
        try:
            await socket.send(json.dumps(TAKEN_OVER))
        except Exception as exc:
            log.debug("could not notify socket", error=exc)
        await self._close(socket)

    async def _close(self, socket) -> None:
        try:
            await socket.close()
        except Exception as exc:
            log.debug("could not close socket", error=exc)
