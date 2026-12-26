"""
Session state that outlives a single websocket connection.
"""

import collections
import copy

__all__ = ["SessionMemory", "IMAGE_REPLAY_LIMIT"]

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
