"""
Session state that outlives a single websocket connection.
"""

import asyncio
import collections
import copy
import json
from typing import Any, Literal

__all__ = ["SessionMemory", "Session", "TAKEN_OVER", "IMAGE_REPLAY_LIMIT"]

TAKEN_OVER = {"type": "system", "id": "session.taken_over", "data": {"hidden": True}}

IMAGE_REPLAY_LIMIT = 20


class SessionMemory:
    """
    Remembers the outgoing messages a reconnecting client needs to see again.

    Messages are recorded as they are sent and replayed (flagged with
    ``resync``) to a client that attaches to an existing session.
    """

    def __init__(self):
        self._ux: dict[str, dict] = {}
        self._errors: dict[str, dict] = {}
        self._images: collections.deque[dict] = collections.deque(
            maxlen=IMAGE_REPLAY_LIMIT
        )
        self._input_prompt: dict | None = None

    def record(self, message: dict) -> None:
        try:
            self._record(message)
        except Exception:
            # memory is best effort, it must never break message delivery
            pass

    def _record(self, message: dict) -> None:
        message_type = message.get("type")
        data = message.get("data")
        if not isinstance(data, dict):
            data = {}

        if message_type == "ux":
            action = data.get("action")
            if action == "present":
                ux_id = message.get("id")
                if ux_id is not None:
                    self._ux[ux_id] = message
            elif action == "close":
                self._ux.pop(data.get("ux_id"), None)
        elif message_type == "generation_error":
            request_id = data.get("request_id")
            if request_id is not None:
                self._errors[request_id] = message
        elif message_type == "image_generated":
            self._images.append(message)
        elif message_type == "request_input":
            self._input_prompt = message

    def replay(
        self, waiting_for_input: bool, pending_error_ids: set[str]
    ) -> list[dict]:
        messages = [
            *self._images,
            *self._ux.values(),
            *(
                message
                for request_id, message in self._errors.items()
                if request_id in pending_error_ids
            ),
        ]
        if waiting_for_input and self._input_prompt is not None:
            messages.append(self._input_prompt)
        return [{**copy.copy(message), "resync": True} for message in messages]

    def clear_scene(self) -> None:
        """Drop scene-bound state (scene load / close); images and errors stay."""
        self._ux.clear()
        self._input_prompt = None


class Session:
    """
    The one loaded scene and its handler, owned by one client tab at a time.

    The websocket connection comes and goes; the session stays.
    """

    def __init__(self):
        self.handler = None
        self.queue: asyncio.Queue = asyncio.Queue()
        self.memory = SessionMemory()
        self.owner_id: str | None = None
        self.socket: Any | None = None
        self.scene_task: asyncio.Task | None = None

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

        previous = self.socket
        if previous is not None and previous is not socket:
            if self.owner_id != client_id:
                await self._send_taken_over_and_close(previous)
            else:
                await self._close(previous)

        self.socket = socket
        self.owner_id = client_id

        # let callbacks scheduled with call_soon_threadsafe land, then drop
        # everything queued for the previous connection
        await asyncio.sleep(0)
        while True:
            try:
                self.queue.get_nowait()
            except asyncio.QueueEmpty:
                break
        return True

    def detach(self, socket) -> None:
        if socket is self.socket:
            self.socket = None

    def is_current(self, socket) -> bool:
        return socket is not None and socket is self.socket

    async def _send_taken_over_and_close(self, socket) -> None:
        try:
            await socket.send(json.dumps(TAKEN_OVER))
        except Exception:
            pass
        await self._close(socket)

    async def _close(self, socket) -> None:
        try:
            await socket.close()
        except Exception:
            pass
