import asyncio
import json
import traceback

import starlette.websockets
import structlog
import websockets

import talemate.instance as instance
from talemate import VERSION
from talemate.client.base import (
    resolve_all_generation_errors,
    resolve_generation_error,
)
from talemate.config import get_config, Config, commit_config, update_config
from talemate.client.system_prompts import RENDER_CACHE as SYSTEM_PROMPTS_CACHE
from talemate.server.session import Session
from talemate.server.websocket_server import WebsocketHandler
from talemate.util.data import JSONEncoder
from talemate.context import ActiveScene, Interaction
from talemate.game.engine.nodes.registry import import_initial_node_definitions


log = structlog.get_logger("talemate")

CONNECTION_CLOSED = (
    websockets.exceptions.ConnectionClosed,
    starlette.websockets.WebSocketDisconnect,
    RuntimeError,
)

# The loaded scene and its handler live here, not on a connection: a
# frontend that drops (phone asleep, tab killed) reattaches to the same
# session. One frontend tab owns it at a time.
_session: Session | None = None


def get_session() -> Session:
    global _session
    if _session is None:
        session = Session()
        handler = WebsocketHandler(None, session.queue)
        handler.memory = session.memory
        handler.frontend_attached = False
        session.handler = handler
        _session = session
    return _session


def reset_session_for_tests() -> None:
    global _session
    _session = None


def get_active_frontend_handler():
    return get_session().handler


async def websocket_endpoint(websocket):
    session = get_session()
    handler = session.handler
    message_queue = session.queue

    import_initial_node_definitions()

    # attach on the first message: a `session.hello`, or for legacy clients
    # whatever they send first, taken over and then processed. A connection
    # that closes before saying anything (a readiness probe) never attaches.
    try:
        raw_first_message = await websocket.recv()
    except CONNECTION_CLOSED:
        return
    try:
        first_message = json.loads(raw_first_message)
    except (TypeError, ValueError) as exc:
        log.error("frontend first message is not JSON", error=exc)
        return
    if not isinstance(first_message, dict):
        log.error("frontend first message is not an object")
        return

    if first_message.get("type") == "session.hello":
        client_id = first_message.get("client_id") or f"legacy-{id(websocket)}"
        mode = first_message.get("mode", "resume")
        first_message = None
    else:
        client_id = f"legacy-{id(websocket)}"
        mode = "take"

    if not await session.attach(websocket, client_id, mode):
        return
    # a later take may already have displaced this connection
    if not session.is_current(websocket):
        return

    log.info("frontend attached", client_id=client_id, mode=mode)

    await handler.resync(images_since=session.replay_images_since)

    disconnected = False

    async def frontend_disconnect(exc):
        nonlocal disconnected
        if disconnected:
            return
        disconnected = True
        log.warning(f"frontend disconnected: {exc}")

        # the scene and anything generating for it carry on; only this
        # connection's tasks end
        main_task.cancel()
        send_messages_task.cancel()
        send_status_task.cancel()
        test_connection_task.cancel()
        session.detach(websocket)

    # Create a task to send messages from the queue, for as long as this
    # connection is the session's
    async def send_messages():
        while session.is_current(websocket):
            try:
                message = message_queue.get_nowait()
            except asyncio.QueueEmpty:
                await asyncio.sleep(0.01)
                continue

            try:
                await websocket.send(json.dumps(message, cls=JSONEncoder))
            except CONNECTION_CLOSED as exc:
                await frontend_disconnect(exc)
            except Exception as exc:
                # one bad message must not leave the connection open but mute
                log.error(
                    "could not send frontend message, skipped",
                    message_type=message.get("type")
                    if isinstance(message, dict)
                    else None,
                    error=exc,
                )

    # Create a task to send regular client status updates
    async def send_status():
        while True:
            await instance.emit_clients_status()
            await instance.agent_ready_checks()
            await commit_config()
            await asyncio.sleep(3)

    # task to test connection
    async def test_connection():
        while True:
            try:
                await websocket.send(json.dumps({"type": "ping"}))
            except Exception as e:
                await frontend_disconnect(e)
            await asyncio.sleep(1)

    async def cancel_scene_task():
        # let the cancelled task unwind (its `finally` touches
        # `handler.scene`) before the scene is torn down or swapped
        task = session.scene_task
        task.cancel()
        await asyncio.wait({task}, timeout=2)

    # process a message from the frontend
    async def process_message(data: dict):
        # a connection that was displaced but is still being read from
        if not session.is_current(websocket):
            log.debug("message from a displaced connection ignored")
            return
        try:
            action_type = data.get("type")

            scene_data = None

            log.debug("frontend message", action_type=action_type)

            with ActiveScene(handler.scene):
                if action_type == "session.hello":
                    # this connection is already attached
                    pass

                elif action_type == "load_scene":
                    if session.scene_task:
                        log.info("Unloading current scene")
                        handler.scene.continue_scene = False
                        await cancel_scene_task()

                    # pending error dialogs belong to the outgoing scene's
                    # generations - cancel them so their coroutines don't hang
                    resolve_all_generation_errors("cancel")

                    file_path = data.get("file_path")
                    scene_data = data.get("scene_data")
                    filename = data.get("filename")
                    reset = data.get("reset", False)
                    scene_initialization = data.get("scene_initialization")

                    await message_queue.put(
                        {
                            "type": "system",
                            "id": "scene.loading",
                            "status": "loading",
                        }
                    )

                    async def scene_loading_done():
                        await message_queue.put(
                            {
                                "type": "system",
                                "id": "scene.loaded",
                                "status": "success",
                                "data": {
                                    "hidden": True,
                                    "environment": handler.scene.environment,
                                },
                            }
                        )
                        instance.emit_agents_status()

                    if scene_data and filename:
                        file_path = handler.handle_character_card_upload(
                            scene_data, filename
                        )

                    log.info("load_scene", file_path=file_path, reset=reset)

                    # Create a task to load the scene in the background
                    session.scene_task = asyncio.create_task(
                        handler.load_scene(
                            file_path,
                            reset=reset,
                            callback=scene_loading_done,
                            scene_initialization=scene_initialization,
                        )
                    )

                elif action_type == "close_scene":
                    log.info("close_scene")
                    if session.scene_task:
                        handler.scene.continue_scene = False
                        await cancel_scene_task()
                        session.scene_task = None
                    await handler.close_scene()

                elif action_type == "interact":
                    log.debug("interact", data=data)
                    text = data.get("text")
                    with Interaction(act_as=data.get("act_as")):
                        if handler.waiting_for_input:
                            handler.send_input(text)

                elif action_type == "request_scenes_list":
                    query = data.get("query", "")
                    list_images = data.get("list_images", True)
                    handler.request_scenes_list(query, list_images)
                elif action_type == "request_scenes_tree":
                    handler.request_scenes_tree()
                elif action_type == "configure_clients":
                    await update_config({"clients": data.get("clients")})
                    await instance.instantiate_clients()
                    await instance.purge_clients()
                    await instance.emit_clients_status(wait_for_status=True)
                    await instance.ensure_agent_llm_client()
                elif action_type == "configure_agents":
                    await update_config({"agents": data.get("agents")})
                    await instance.configure_agents()
                elif action_type == "request_client_status":
                    await handler.request_client_status()
                elif action_type == "request_scene_assets":
                    log.debug("request_scene_assets", data=data)
                    handler.request_scene_assets(data.get("asset_ids"))
                elif action_type == "request_file_image_data":
                    log.info("request_file_image_data", data=data)
                    handler.request_file_image_data(data.get("file_path"))
                elif action_type == "upload_scene_asset":
                    log.info("upload_scene_asset")
                    await handler.add_scene_asset(data=data)
                elif action_type == "request_scene_history":
                    log.info("request_scene_history")
                    handler.request_scene_history()
                elif action_type == "request_assets":
                    log.info("request_assets")
                    handler.request_assets(data.get("assets"))
                elif action_type == "generation_error_response":
                    request_id = data.get("request_id")
                    action = data.get("action")
                    log.info(
                        "generation_error_response",
                        request_id=request_id,
                        action=action,
                    )
                    if request_id and action:
                        resolve_generation_error(request_id, action)
                elif action_type == "interrupt":
                    log.info("interrupt")
                    handler.scene.interrupt()
                    if handler.scene.loading and session.scene_task:
                        session.scene_task.cancel()
                        session.scene_task = None
                elif action_type == "auto_retry_abort":
                    client_name = data.get("client")
                    generation_id = data.get("generation_id")
                    log.info(
                        "auto_retry_abort",
                        client=client_name,
                        generation_id=generation_id,
                    )
                    if generation_id:
                        try:
                            instance.get_client(client_name).request_auto_retry_abort(
                                generation_id
                            )
                        except KeyError:
                            pass
                elif action_type == "request_app_config":
                    log.info("request_app_config")

                    config: Config = get_config().model_dump()
                    config.update(system_prompt_defaults=SYSTEM_PROMPTS_CACHE)

                    await message_queue.put(
                        {
                            "type": "app_config",
                            "data": config,
                            "version": VERSION,
                        }
                    )
                else:
                    log.info("Routing to sub-handler", action_type=action_type)
                    await handler.route(data)

        except CONNECTION_CLOSED as exc:
            raise exc

        except Exception as e:
            log.error("Unhandled error", error=e, traceback=traceback.format_exc())
            await message_queue.put(
                {
                    "type": "status",
                    "status": "error",
                    "message": f"Unhandled error: {e}",
                }
            )

    # main loop task
    async def handle_messages():
        try:
            if first_message is not None:
                await process_message(first_message)
            while True:
                data = await websocket.recv()
                data = json.loads(data)
                await process_message(data)

        # handle disconnects
        except CONNECTION_CLOSED as exc:
            await frontend_disconnect(exc)
        except Exception as exc:
            # nothing reads this connection any more: close it so the
            # frontend reconnects instead of talking to a deaf socket
            log.error("frontend receive loop failed", error=exc)
            try:
                await asyncio.wait_for(websocket.close(), timeout=1)
            except Exception as close_exc:
                log.debug("could not close socket", error=close_exc)
            await frontend_disconnect(exc)

    main_task = asyncio.create_task(handle_messages())
    send_messages_task = asyncio.create_task(send_messages())
    send_status_task = asyncio.create_task(send_status())
    test_connection_task = asyncio.create_task(test_connection())

    # the tasks end by being cancelled (`frontend_disconnect`), or the
    # sender by returning once another connection has taken over
    results = await asyncio.gather(
        main_task,
        send_messages_task,
        send_status_task,
        test_connection_task,
        return_exceptions=True,
    )
    for result in results:
        if isinstance(result, Exception):
            log.error("frontend connection task failed", error=result)
