import asyncio
import base64
import uuid
import os
import traceback

from talemate.knowledge.transitions import transition_payload

import structlog

import talemate.instance as instance
from talemate import Scene
from talemate.client.base import (
    pending_generation_error_ids,
    resolve_all_generation_errors,
)
from talemate.config.schema import SceneAssetUpload
from talemate.config import get_config, Config
from talemate.context import ActiveScene
from talemate.decisions import decision_service
from talemate.decisions.slot import emit_decision_model_status
from talemate.emit import Emission, Receiver, abort_wait_for_input, emit
import talemate.emit.async_signals as async_signals
from talemate.exceptions import ControlFlowException
from talemate.files import list_scenes_directory, list_scenes_tree
from talemate.game.engine.nodes.run import stop_test_module
from talemate.load import load_scene, SceneInitialization
from talemate.server.image_http import asset_url, file_url
from talemate.scene_assets import (
    Asset,
    CharacterCoverTarget,
    SceneCoverTarget,
    get_media_type_from_file_path,
    VIS_TYPE,
)
from talemate.scene_message import versions_payload_for
from talemate.server import (
    agent_config,
    assistant,
    character_importer,
    config,
    decisions,
    devtools,
    quick_settings,
    scene_message as scene_message_plugin,
    time_passage,
    scene_revisions,
    ux,
    world_state_manager,
    node_editor,
    package_manager,
    playthrough,
    prompts,
    scene_assets as scene_assets_plugin,
    scene_commands,
)
from talemate.server.scene_assets_batching import SceneAssetsBatchingMixin
from talemate.server.session import SessionMemory

__all__ = [
    "WebsocketHandler",
]

log = structlog.get_logger("talemate.server.websocket_server")

AGENT_INSTANCES = {}


class WebsocketHandler(SceneAssetsBatchingMixin, Receiver):
    def __init__(self, socket, out_queue, llm_clients=dict()):
        # `None` for the session's handler: it outlives any one connection
        # and only ever sends through `out_queue`
        self.socket = socket
        self.waiting_for_input = False
        self.input = None
        self.scene = Scene()
        self.out_queue = out_queue
        # the outgoing messages a reattaching frontend needs again; the
        # session replaces it with its own (`talemate.server.api.get_session`)
        self.memory = SessionMemory()
        # whether a frontend connection reads `out_queue`; the session turns
        # it off while none is attached (then messages are only recorded)
        self.frontend_attached = True

        # Initialize scene assets batching
        self._init_scene_assets_batching()

        self.routes = {
            assistant.AssistantPlugin.router: assistant.AssistantPlugin(self),
            character_importer.CharacterImporterServerPlugin.router: character_importer.CharacterImporterServerPlugin(
                self
            ),
            config.ConfigPlugin.router: config.ConfigPlugin(self),
            agent_config.AgentConfigPlugin.router: agent_config.AgentConfigPlugin(self),
            world_state_manager.WorldStateManagerPlugin.router: world_state_manager.WorldStateManagerPlugin(
                self
            ),
            quick_settings.QuickSettingsPlugin.router: quick_settings.QuickSettingsPlugin(
                self
            ),
            decisions.DecisionsPlugin.router: decisions.DecisionsPlugin(self),
            devtools.DevToolsPlugin.router: devtools.DevToolsPlugin(self),
            node_editor.NodeEditorPlugin.router: node_editor.NodeEditorPlugin(self),
            package_manager.PackageManagerPlugin.router: package_manager.PackageManagerPlugin(
                self
            ),
            prompts.PromptsPlugin.router: prompts.PromptsPlugin(self),
            scene_assets_plugin.SceneAssetsPlugin.router: scene_assets_plugin.SceneAssetsPlugin(
                self
            ),
            scene_commands.SceneCommandsPlugin.router: scene_commands.SceneCommandsPlugin(
                self
            ),
            ux.UxPlugin.router: ux.UxPlugin(self),
            time_passage.TimePassagePlugin.router: time_passage.TimePassagePlugin(self),
            scene_message_plugin.SceneMessagePlugin.router: scene_message_plugin.SceneMessagePlugin(
                self
            ),
            scene_revisions.SceneRevisionsPlugin.router: scene_revisions.SceneRevisionsPlugin(
                self
            ),
            playthrough.PlaythroughPlugin.router: playthrough.PlaythroughPlugin(self),
        }

        # unconveniently named function, this `connect` method is called
        # to connect signals handlers to the websocket handler
        self.connect()

        self.set_agent_routers()

        instance.emit_agents_status()
        emit_decision_model_status()

    @property
    def config(self) -> Config:
        return get_config()

    def set_agent_routers(self):
        for agent_type, agent in instance.AGENTS.items():
            handler_cls = getattr(agent, "websocket_handler", None)
            if not handler_cls or handler_cls.router in self.routes:
                continue

            log.info(
                "Setting agent router", agent_type=agent_type, router=handler_cls.router
            )
            self.routes[handler_cls.router] = handler_cls(self)

    def disconnect(self):
        try:
            super().disconnect()
            async_signals.get("config.changed").disconnect(self.on_config_changed)

            for route, plugin in self.routes.items():
                if not hasattr(plugin, "disconnect"):
                    continue
                try:
                    plugin.disconnect()
                except ControlFlowException:
                    raise
                except Exception:
                    # one plugin's teardown must not skip the others
                    log.error(
                        "disconnect: plugin teardown failed",
                        plugin=route,
                        error=traceback.format_exc(),
                    )

            abort_wait_for_input()

            # Cleanup scene assets batching
            self._cleanup_scene_assets_batching()
        finally:
            # a failure above must not leave the agents bound to the scene of
            # this connection
            self.release_scene()

    def connect(self):
        super().connect()
        self.bind_agents(self.scene)
        async_signals.get("config.changed").connect(self.on_config_changed)

    def init_scene(self):
        scene = Scene()
        self.bind_agents(scene)
        return scene

    def bind_agents(self, scene: Scene):
        """Point the global agents at `scene`.

        A scene is otherwise only handed to them when one is loaded or
        released, which leaves them without one until the first scene load of
        the process - and scene-free flows (the help chat's template tools)
        have nothing to read the world state templates from.
        """
        for agent_typ in instance.agent_types():
            agent = instance.get_agent(agent_typ)
            agent.connect(scene)
            agent.scene = scene
            if agent_typ == "memory":
                continue
            log.debug("init agent", agent_typ=agent_typ)

    def release_scene(self) -> Scene:
        """Tear down the current scene and detach it from the global agents.

        Rebinds to a fresh (inactive) placeholder rather than dropping the
        scene, so scene-free generation keeps working and the next connection
        does not inherit the released scene's per-scene overrides.
        """
        if self.scene:
            self.scene.interrupt()
            # before the fallible close: `active` is the abort gate in-flight
            # work polls, so it must drop even when the teardown fails
            self.scene.active = False
            self._stop_scene_test_module(self.scene)
            try:
                instance.get_agent("memory").close_db(self.scene)
                self.scene.disconnect()
            except Exception:
                # the rebind is the invariant - a failed teardown must not
                # leave the agents on the released scene
                log.error(
                    "release_scene: outgoing scene teardown failed",
                    error=traceback.format_exc(),
                )

        self.scene = self.init_scene()
        return self.scene

    def _stop_scene_test_module(self, scene: Scene) -> None:
        """Cancel a node-editor test module still tracked on the outgoing scene
        and tell the frontend, which never learns about it otherwise.
        """
        graph_state = scene.nodegraph_state
        if graph_state is None:
            return

        if not stop_test_module(graph_state):
            return

        self.queue_put(
            {
                "type": "node_editor",
                "action": "test_stopped",
                "data": {},
            }
        )

    async def load_scene(
        self,
        path_or_data,
        reset=False,
        callback=None,
        file_name=None,
        scene_initialization: dict | None = None,
        request_id: str | None = None,
    ):
        memory = getattr(self, "memory", None)
        if memory is not None:
            memory.clear_scene()

        owned_scene = None
        try:
            scene = owned_scene = self.release_scene()

            scene.active = True

            def is_current():
                task = asyncio.current_task()
                return self.scene is owned_scene and not task.cancelling()

            async def show_loaded_history(loaded_scene):
                if not is_current():
                    raise asyncio.CancelledError()
                # a frontend attaching while the rest still loads gets the
                # history again (`resync`)
                self.history_shown_for = loaded_scene
                loaded_scene.emit_status()
                self.queue_put(
                    {
                        "type": "system",
                        "id": "scene.history_ready",
                        "data": {"hidden": True},
                    }
                )
                await loaded_scene.emit_history()

            with ActiveScene(scene):
                try:
                    # Use input path directly
                    scene_path = path_or_data
                    scene = await load_scene(
                        scene,
                        scene_path,
                        reset=reset,
                        scene_initialization=SceneInitialization(**scene_initialization)
                        if scene_initialization
                        else None,
                        before_memory=show_loaded_history,
                        is_current=is_current,
                    )
                except Exception as e:
                    if not is_current():
                        return
                    self.release_scene()
                    return await self.load_scene_failure(e, request_id)

            if not is_current():
                return

            if not scene:
                # if scene is None at this point then load scene failed, likely with
                # a warning. This usually happens when generation cancel was triggered.
                # TODO: more explicit handling
                self.release_scene()
                return await self.load_scene_failure(
                    Exception("Scene loading interrupted"), request_id
                )

            # the log belongs to the scene that made it; anything still running
            # was cancelled with the outgoing scene and is kept until it ends
            decision_service.log.clear_finished()

            if callback:
                await callback()
            if not is_current():
                return

            with ActiveScene(scene):
                await scene.start(history_visible=True)
        except Exception:
            log.error("load_scene", error=traceback.format_exc())
        finally:
            # a newer load_scene frame may already own `self.scene` by the time
            # a cancelled frame unwinds here - only deactivate this frame's scene
            if owned_scene is not None and self.scene is owned_scene:
                if (
                    owned_scene.agent_overrides is not None
                    and owned_scene.agent_overrides.pending
                ):
                    self.release_scene()
                else:
                    owned_scene.active = False

    async def load_scene_failure(self, error: Exception, request_id: str | None = None):
        emit("status", message=str(error), status="error")
        await self.out_queue.put(
            {
                "type": "system",
                "id": "scene.load_failure",
                "request_id": request_id,
                "data": {
                    "hidden": True,
                },
            }
        )

    async def close_scene(self):
        """Unload the scene, leaving an empty one in its place."""
        # pending error dialogs belong to the closed scene's generations
        resolve_all_generation_errors("cancel")
        self.release_scene()
        self.memory.clear_scene()
        self.queue_put(
            {"type": "system", "id": "scene.closed", "data": {"hidden": True}}
        )

    async def resync(self, images_since: float | None = None):
        """
        Bring a frontend that just attached up to date with the session.

        `images_since`: replay only the images recorded since then (a
        resume), `None` for all the ones kept (a fresh page).
        """
        scene_active = bool(self.scene and self.scene.active)
        self.queue_put(
            {
                "type": "system",
                "id": "session.attached",
                "data": {"hidden": True, "scene_active": scene_active},
            }
        )

        with ActiveScene(self.scene):
            if scene_active and getattr(self.scene, "loading", False):
                # the load's own `scene.loaded` follows when it is done
                self.queue_put(
                    {"type": "system", "id": "scene.loading", "status": "loading"}
                )
                if getattr(self, "history_shown_for", None) is self.scene:
                    # the load already showed the history (it indexes
                    # memory now); the frontend shows it again as the load
                    # did, nothing re-emits it before the scene starts
                    self.scene.emit_status()
                    self.queue_put(
                        {
                            "type": "system",
                            "id": "scene.history_ready",
                            "data": {"hidden": True, "resync": True},
                        }
                    )
                    await self.scene.emit_history()
            elif scene_active:
                self.queue_put(
                    {
                        "type": "system",
                        "id": "scene.loaded",
                        "status": "success",
                        "data": {
                            "hidden": True,
                            "environment": self.scene.environment,
                            "resync": True,
                        },
                    }
                )
                self.scene.emit_status()
                await self.scene.emit_history()
                self.scene.world_state.emit()

            instance.emit_agents_status()
            await instance.emit_clients_status()
            # sent once when the handler is made: a page that attaches later
            # needs it too
            emit_decision_model_status()

            for plugin in self.routes.values():
                resync = getattr(plugin, "resync", None)
                if resync is None:
                    continue
                try:
                    await resync()
                except Exception:
                    # one plugin failing must not keep the rest from the client
                    log.error("plugin resync", error=traceback.format_exc())

        for message in self.memory.replay(
            self.waiting_for_input,
            pending_generation_error_ids(),
            images_since=images_since,
        ):
            self.queue_put(message, record=False)

    def queue_put(self, data, record: bool = True):
        memory = getattr(self, "memory", None)
        if record and memory is not None:
            memory.record(data)
        if not getattr(self, "frontend_attached", True):
            # nobody reads the queue; an attach resyncs from the scene and
            # the memory instead
            return
        # Get the current event loop
        loop = asyncio.get_event_loop()
        # Schedule the put coroutine to run as soon as possible
        loop.call_soon_threadsafe(lambda: self.out_queue.put_nowait(data))

    def handle(self, emission: Emission):
        called = super().handle(emission)

        if called is False and emission.websocket_passthrough:
            log.debug(
                "emission passthrough", emission=emission.message, typ=emission.typ
            )
            try:
                self.queue_put(
                    {
                        "type": emission.typ,
                        "message": emission.message,
                        "data": emission.data,
                        "meta": emission.meta,
                        **emission.kwargs,
                    }
                )
            except Exception:
                log.error("emission passthrough", error=traceback.format_exc())

    def handle_system(self, emission: Emission):
        # Generate UUID for system messages if they don't have an id
        message_id = emission.id if emission.id else str(uuid.uuid4())
        self.queue_put(
            {
                "type": "system",
                "message": emission.message,
                "id": message_id,
                "status": emission.status,
                "meta": emission.meta,
                "character": emission.character.name if emission.character else "",
            }
        )

    def handle_status(self, emission: Emission):
        self.queue_put(
            {
                "type": "status",
                "message": emission.message,
                "id": emission.id,
                "status": emission.status,
                "data": emission.data,
            }
        )

    def handle_narrator(self, emission: Emission):
        message_obj = emission.message_object
        asset_id = None
        asset_type = None
        if message_obj and hasattr(message_obj, "asset_id"):
            asset_id = message_obj.asset_id
            asset_type = message_obj.asset_type

        self.queue_put(
            {
                "type": "narrator",
                "message": emission.message,
                "id": emission.id,
                "character": emission.character.name if emission.character else "",
                "asset_id": asset_id,
                "asset_type": asset_type,
                "flags": (
                    int(emission.message_object.flags) if emission.message_object else 0
                ),
                "rev": (emission.message_object.rev if emission.message_object else 0),
                **versions_payload_for(message_obj),
            }
        )

    def handle_director(self, emission: Emission):
        director = instance.get_agent("director")
        direction_mode = director.actor_direction_mode

        # Scene direction protocol
        if (
            emission.data
            and emission.data.get("scene_direction_protocol")
            and emission.data.get("action")
        ):
            self.queue_put(
                {
                    "type": "director",
                    "action": emission.data.get("action"),
                    **emission.data,
                }
            )
            return

        # Director chat protocol
        if emission.data and "chat_id" in emission.data:
            self.queue_put(
                {
                    "type": "director",
                    "action": emission.data.get("action"),
                    "chat_id": emission.data.get("chat_id"),
                    **emission.data,
                }
            )
            return

        # Nothing more we can do without a proper DirectorMessage payload
        if emission.message_object is None:
            return

        character = emission.message_object.character_name

        self.queue_put(
            {
                "type": "director",
                "message": emission.message_object.instructions.strip(),
                "id": emission.id,
                "character": character,
                "action": emission.message_object.action,
                "direction_mode": direction_mode,
                "subtype": emission.message_object.subtype,
                "data": emission.data,
                "flags": (
                    int(emission.message_object.flags) if emission.message_object else 0
                ),
                "rev": (emission.message_object.rev if emission.message_object else 0),
            }
        )

    def handle_character(self, emission: Emission):
        message_obj = emission.message_object
        asset_id = None
        asset_type = None
        if message_obj and hasattr(message_obj, "asset_id"):
            asset_id = message_obj.asset_id
            asset_type = message_obj.asset_type

        self.queue_put(
            {
                "type": "character",
                "message": emission.message,
                "character": emission.character.name if emission.character else "",
                "id": emission.id,
                "color": emission.character.color if emission.character else None,
                "asset_id": asset_id,
                "asset_type": asset_type,
                "flags": (
                    int(emission.message_object.flags) if emission.message_object else 0
                ),
                "rev": (emission.message_object.rev if emission.message_object else 0),
                **versions_payload_for(message_obj),
            }
        )

    def handle_time(self, emission: Emission):
        self.queue_put(
            {
                "type": "time",
                "message": emission.message,
                "id": emission.id,
                "ts": emission.message_object.ts,
                "title": emission.message_object.title,
                "flags": (
                    int(emission.message_object.flags) if emission.message_object else 0
                ),
            }
        )

    def handle_character_transition(self, emission: Emission):
        self.queue_put(transition_payload(self.scene, emission.message_object))

    def handle_scene_backdrop(self, emission: Emission):
        message = emission.message_object
        self.queue_put(
            {
                "type": "scene_backdrop",
                "id": message.id,
                "backdrop": message.backdrop,
                "previous_backdrop": message.previous_backdrop,
                "pending": message.pending,
                "flags": int(message.flags),
            }
        )

    def handle_reinforcement(self, emission: Emission):
        message = emission.message_object
        self.queue_put(
            {
                "type": "reinforcement",
                "id": message.id,
                "message": message.message,
                "question": message.question,
                "character": message.source_arguments.get("character"),
                "flags": int(message.flags),
            }
        )

    def handle_context_investigation(self, emission: Emission):
        message_obj = emission.message_object
        asset_id = None
        asset_type = None
        if message_obj and hasattr(message_obj, "asset_id"):
            asset_id = message_obj.asset_id
            asset_type = message_obj.asset_type

        self.queue_put(
            {
                "type": "context_investigation",
                "sub_type": message_obj.sub_type if message_obj else None,
                "source_agent": message_obj.source_agent if message_obj else None,
                "source_function": message_obj.source_function if message_obj else None,
                "source_arguments": message_obj.source_arguments
                if message_obj
                else None,
                "message": emission.message,
                "id": emission.id,
                "asset_id": asset_id,
                "asset_type": asset_type,
                "flags": (int(message_obj.flags) if message_obj else 0),
                **versions_payload_for(message_obj),
            }
        )

    def handle_prompt_sent(self, emission: Emission):
        self.queue_put(
            {
                "type": "prompt_sent",
                "data": emission.data,
            }
        )

    def handle_agent_actions_observed(self, emission: Emission):
        self.queue_put(
            {
                "type": "config",
                "action": "agent_actions",
                "data": emission.data,
            }
        )

    def handle_decision_models_changed(self, emission: Emission):
        self.queue_put(
            {
                "type": "config",
                "action": "decision_models",
                "data": emission.data,
            }
        )

    def handle_clear_screen(self, emission: Emission):
        self.queue_put(
            {
                "type": "clear_screen",
            }
        )

    def handle_remove_message(self, emission: Emission):
        reason = (emission.data or {}).get("reason")
        payload = {
            "type": "remove_message",
            "id": emission.id,
        }
        if reason:
            payload["reason"] = reason
        self.queue_put(payload)

    def handle_scene_status(self, emission: Emission):
        transitions = (
            [
                transition_payload(self.scene, message)
                for message in self.scene.history
                if message.typ == "character_transition"
            ]
            if self.scene
            else []
        )
        self.queue_put(
            {
                "type": "scene_status",
                "name": emission.message,
                "status": emission.status,
                "data": {**(emission.data or {}), "character_transitions": transitions},
            }
        )

    def handle_world_state(self, emission: Emission):
        self.queue_put(
            {
                "type": "world_state",
                "data": emission.data,
                "status": emission.status,
            }
        )

    async def on_config_changed(self, app_config: Config):
        self.queue_put(config.app_config_message(app_config))

    def handle_archived_history(self, emission: Emission):
        self.queue_put(
            {
                "type": "scene_history",
                "history": emission.data.get("history", []),
            }
        )

    def handle_command_status(self, emission: Emission):
        self.queue_put(
            {
                "type": "command_status",
                "name": emission.message,
                "status": emission.status,
                "data": emission.data,
            }
        )

    def handle_client_status(self, emission: Emission):
        try:
            client = instance.get_client(emission.id)
        except KeyError:
            return

        enable_api_auth = client.Meta().enable_api_auth if client else False
        self.queue_put(
            {
                "type": "client_status",
                "message": emission.message,
                "model_name": emission.details,
                "name": emission.id,
                "status": emission.status,
                "data": emission.data,
                "max_token_length": client.max_token_length if client else 16384,
                "api_url": getattr(client, "api_url", None) if client else None,
                "api_key": getattr(client, "api_key", None)
                if enable_api_auth
                else None,
            }
        )

    def handle_decision_model_status(self, emission: Emission):
        self.queue_put({"type": "decision_model_status", "data": emission.data})

    def handle_agent_status(self, emission: Emission):
        self.queue_put(
            {
                "type": "agent_status",
                "message": emission.message,
                "client": emission.details,
                "name": emission.id,
                "status": emission.status,
                "data": emission.data,
                "meta": emission.meta,
            }
        )

    def handle_message_edited(self, emission: Emission):
        # All edit paths (plain edit, version append, active-version swap)
        # carry the message's current state — the frontend just mirrors
        # `versions` + `active_version` onto its local revision stack
        # rather than reconstructing append/replace semantics from a
        # per-edit reason.
        payload = {
            "type": "message_edited",
            "message": emission.message,
            "id": emission.id,
            "character": emission.character.name if emission.character else "",
            **versions_payload_for(emission.message_object),
        }
        self.queue_put(payload)

    def handle_autocomplete_suggestion(self, emission: Emission):
        self.queue_put(
            {
                "type": "autocomplete_suggestion",
                "message": emission.message,
            }
        )

    def handle_audio_queue(self, emission: Emission):
        self.queue_put(
            {
                "type": "audio_queue",
                "data": emission.data,
            }
        )

    def handle_request_input(self, emission: Emission):
        self.waiting_for_input = True

        if emission.character and emission.character.is_player:
            message = None
        else:
            message = emission.message

        self.queue_put(
            {
                "type": "request_input",
                "message": message,
                "character": emission.character.name if emission.character else "",
                "data": emission.data,
                "reason": emission.data.get("reason", "") if emission.data else None,
            }
        )

    def send_input(self, message, input_id=None):
        if not self.waiting_for_input:
            return
        self.waiting_for_input = False
        emit(
            typ="receive_input",
            message=message,
        )

        if (
            self.scene.commands.processing_command
            or not message
            or message.startswith("!")
            or self.scene.environment == "creative"
        ):
            self.queue_put({"type": "processing_input", "input_id": input_id})
            return

        self.queue_put(
            {
                "type": "processing_input",
                "input_id": input_id,
            }
        )

    async def handle_base64(self, b64data):
        """
        Handle file upload from the client.

        The file data is expected to be a base64 encoded string.

        :param file_data: base64 encoded string representing the file data
        """
        # Decode the base64 string back into bytes
        file_bytes = base64.b64decode(b64data)
        await asyncio.sleep(0.1)

        return file_bytes

    def request_scenes_list(self, query: str = "", list_images: bool = True):
        scenes_list = list_scenes_directory(list_images=list_images)

        if query:
            filtered_list = [
                scene for scene in scenes_list if query.lower() in scene.lower()
            ]
        else:
            filtered_list = scenes_list

        self.queue_put(
            {
                "type": "scenes_list",
                "data": [
                    {
                        "path": scene,
                        "label": "/".join(scene.split("/")[-2:]),
                    }
                    for scene in filtered_list
                    if not os.path.isdir(scene)
                ],
            }
        )

    def request_scenes_tree(self):
        self.queue_put(
            {
                "type": "scenes_tree",
                "data": list_scenes_tree(),
            }
        )

    def request_scene_history(self):
        history = [archived_history for archived_history in self.scene.archived_history]

        self.queue_put(
            {
                "type": "scene_history",
                "history": history,
            }
        )

    async def request_client_status(self):
        await instance.emit_clients_status()

    def request_file_image_data(self, file_path: str, request_id: str | None = None):
        """
        Answer for a file under the scenes directory. Images are returned as a
        URL to the image endpoint; JSON files (character cards, scenes) are
        returned inline as a base64 data URL.
        """

        def reply(**extra):
            self.queue_put(
                {
                    "type": "file_image_data",
                    "request_id": request_id,
                    "file_path": file_path,
                    **extra,
                }
            )

        try:
            # containment first: a path outside gets the same answer whether
            # or not it exists
            real_path = os.path.realpath(file_path)
            scenes_root = os.path.realpath(Scene.scenes_dir())
            if os.path.commonpath([scenes_root, real_path]) != scenes_root:
                reply(error=f"Path is outside the scenes directory: {file_path}")
                return

            if not os.path.exists(real_path):
                reply(error=f"File not found: {file_path}")
                return

            try:
                media_type = get_media_type_from_file_path(file_path)
            except ValueError as e:
                reply(error=str(e))
                return

            if media_type.startswith("image/"):
                url = file_url(real_path)
                if url is None:
                    reply(error=f"Not an available image: {file_path}")
                    return
                reply(url=url, media_type=media_type)
                return

            with open(real_path, "rb") as f:
                base64_data = base64.b64encode(f.read()).decode("utf-8")
            reply(
                image_data=f"data:{media_type};base64,{base64_data}",
                media_type=media_type,
            )
        except Exception:
            log.error("request_file_image_data", error=traceback.format_exc())
            reply(error=traceback.format_exc())

    def request_assets(self, assets: list[dict]):
        # way to request scene assets without loading the scene
        #
        # assets is a list of dicts with keys:
        # path must be turned into absolute path
        # path must be inside Scene.scenes_dir()

        _assets = {}

        for asset_dict in assets:
            try:
                result = self._asset(**asset_dict)
            except Exception:
                log.error("request_assets", error=traceback.format_exc(), **asset_dict)
                continue
            if result is None:
                continue
            asset_id, asset = result
            _assets[asset_id] = asset

        self.queue_put(
            {
                "type": "assets",
                "assets": _assets,
            }
        )

    def _asset(self, path: str, **asset):
        real_path = os.path.realpath(path)
        scenes_root = os.path.realpath(Scene.scenes_dir())

        if os.path.commonpath([scenes_root, real_path]) != scenes_root:
            log.error(
                "_asset",
                error="Invalid path",
                path=real_path,
                scenes_dir=scenes_root,
            )
            return None

        asset_dir = os.path.dirname(real_path)
        project = os.path.relpath(asset_dir, scenes_root).split(os.sep)[0]
        if project == os.curdir:
            project = ""

        asset = Asset(**asset)
        if not os.path.isfile(
            os.path.join(asset_dir, "assets", f"{asset.id}.{asset.file_type}")
        ):
            log.warning("_asset", error="Asset file not found", asset_id=asset.id)
            return None

        return asset.id, {
            "url": asset_url(project, asset.id),
            "media_type": asset.media_type,
        }

    async def add_scene_asset(self, data: dict):
        asset_upload = SceneAssetUpload(**data)
        asset = await self.scene.assets.add_asset_from_image_data(asset_upload.content)

        asset.meta.vis_type = asset_upload.vis_type or VIS_TYPE.UNSPECIFIED
        asset.meta.character_name = asset_upload.character_name

        targets = []
        if asset_upload.scene_cover_image:
            targets.append(SceneCoverTarget())
        if asset_upload.character_cover_image:
            character = self.scene.get_character(asset_upload.character_cover_image)
            targets.append(CharacterCoverTarget.of(character))
            # the scene cover follows the character cover it still shows
            if self.scene.assets.cover_image in (None, character.cover_image):
                targets.append(SceneCoverTarget())
        for target in targets:
            await self.scene.assets.set_asset(target, asset.id)
        if targets:
            self.scene.saved = False
            self.scene.emit_status()
            self.request_scene_assets([asset.id])

    def handle_character_card_upload(self, image_data_url: str, filename: str) -> str:
        image_data = base64.b64decode(image_data_url.split(",")[1])
        characters_path = os.path.join("./scenes", "characters")

        filepath = os.path.join(characters_path, filename)

        with open(filepath, "wb") as f:
            f.write(image_data)

        return filepath

    async def route(self, data: dict):
        route = data["type"]

        if route not in self.routes:
            return

        plugin = self.routes[route]
        try:
            await plugin.handle(data)
        except Exception as e:
            log.error("route", error=traceback.format_exc())
            self.queue_put(
                {
                    "plugin": plugin.router,
                    "type": "error",
                    "error": str(e),
                }
            )
