import asyncio
import json
import traceback

import structlog
import websockets

import talemate.instance as instance
from talemate.client.base import (
    resolve_all_generation_errors,
    resolve_generation_error,
)
from talemate.config import get_config, commit_config
from talemate.server.config import app_config_message
from talemate.server.session import Session
from talemate.server.websocket_server import WebsocketHandler
from talemate.util.data import JSONEncoder
from talemate.context import ActiveScene, Interaction
from talemate.game.engine.nodes.registry import import_initial_node_definitions


log = structlog.get_logger("talemate")

WEBSOCKET_DISCONNECT_EXCEPTIONS = (
    websockets.exceptions.ConnectionClosed,
    RuntimeError,
)
CONNECTION_TASK_DRAIN_TIMEOUT = 1.0


def _is_task_failure(result):
    return isinstance(result, BaseException) and not isinstance(
        result, asyncio.CancelledError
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
    # the session's handler once a frontend made one, attached or not (a
    # generation it started carries on while the phone sleeps); `None`
    # before any frontend connected, as upstream - and without making one,
    # since a handler binds the global agents
    if _session is None:
        return None
    return _session.handler


async def send_queued_frames(
    websocket, message_queue: asyncio.Queue, is_current=lambda: True
) -> Exception | None:
    """Send the queued frames in order until the socket closes; return the
    exception that closed it. Returns `None` once `is_current()` turns false
    (another connection took the session over and reads the queue now)."""
    while is_current():
        # check if there are messages in the queue
        try:
            message = message_queue.get_nowait()
        except asyncio.QueueEmpty:
            await asyncio.sleep(0.01)
            continue

        try:
            payload = json.dumps(message, cls=JSONEncoder)
            await websocket.send(payload)
        except WEBSOCKET_DISCONNECT_EXCEPTIONS as exc:
            return exc
        except Exception as exc:
            # one bad message must not leave the connection open but mute
            log.error(
                "could not send frontend message, skipped",
                message_type=message.get("type") if isinstance(message, dict) else None,
                error=exc,
            )


async def client_status_loop(interval: float = 3.0):
    """Emit client and agent status while a frontend is connected."""
    steps = (instance.emit_clients_status, instance.agent_ready_checks, commit_config)
    # a step that keeps failing must neither end the loop - this connection
    # would get no further client or agent status until the page is reloaded -
    # nor starve the steps after it, since commit_config() runs last and a
    # settings change that never reaches disk is lost without a trace
    last_errors: dict[str, str] = {}
    while True:
        for step in steps:
            try:
                await step()
            except Exception:
                error = traceback.format_exc()
                if last_errors.get(step.__name__) == error:
                    log.debug("client status loop", step=step.__name__)
                else:
                    last_errors[step.__name__] = error
                    log.error("client status loop", step=step.__name__, error=error)
            else:
                last_errors.pop(step.__name__, None)
        await asyncio.sleep(interval)


async def websocket_endpoint(websocket):
    session = get_session()
    handler = session.handler
    message_queue = session.queue
    disconnect_exc = None

    import_initial_node_definitions()

    # attach on the first message: a `session.hello`, or for legacy clients
    # whatever they send first, taken over and then processed. A connection
    # that closes before saying anything (a readiness probe) never attaches.
    try:
        raw_first_message = await websocket.recv()
    except WEBSOCKET_DISCONNECT_EXCEPTIONS:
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

    async def frontend_disconnect(exc):
        log.warning(f"frontend disconnected: {exc}")
        # the scene and anything generating for it carry on (the handler is
        # not disconnected, the scene task not cancelled, pending generation
        # error dialogs stay open); only this connection's tasks end
        session.detach(websocket)

    # Create a task to send messages from the queue, for as long as this
    # connection is the session's
    async def send_messages():
        nonlocal disconnect_exc
        disconnect_exc = await send_queued_frames(
            websocket, message_queue, lambda: session.is_current(websocket)
        )

    # task to test connection
    async def test_connection():
        nonlocal disconnect_exc
        while True:
            try:
                await websocket.send(json.dumps({"type": "ping"}))
            except WEBSOCKET_DISCONNECT_EXCEPTIONS as exc:
                disconnect_exc = exc
                return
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
                            "request_id": data.get("request_id"),
                            "status": "loading",
                        }
                    )

                    async def scene_loading_done():
                        await message_queue.put(
                            {
                                "type": "system",
                                "id": "scene.loaded",
                                "request_id": data.get("request_id"),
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
                            request_id=data.get("request_id"),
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
                            handler.send_input(text, input_id=data.get("input_id"))

                elif action_type == "request_scenes_list":
                    query = data.get("query", "")
                    list_images = data.get("list_images", True)
                    handler.request_scenes_list(query, list_images)
                elif action_type == "request_scenes_tree":
                    handler.request_scenes_tree()
                elif action_type == "request_client_status":
                    await handler.request_client_status()
                elif action_type == "request_scene_assets":
                    log.debug("request_scene_assets", data=data)
                    handler.request_scene_assets(data.get("asset_ids"))
                elif action_type == "request_file_image_data":
                    log.info("request_file_image_data", data=data)
                    handler.request_file_image_data(
                        data.get("file_path"), data.get("request_id")
                    )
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

                    await message_queue.put(app_config_message(get_config()))
                else:
                    log.info("Routing to sub-handler", action_type=action_type)
                    await handler.route(data)

        except WEBSOCKET_DISCONNECT_EXCEPTIONS:
            raise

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
        nonlocal disconnect_exc
        try:
            if first_message is not None:
                await process_message(first_message)
            while True:
                data = await websocket.recv()
                data = json.loads(data)
                await process_message(data)

        # handle disconnects
        except WEBSOCKET_DISCONNECT_EXCEPTIONS as exc:
            disconnect_exc = exc
        except Exception as exc:
            # nothing reads this connection any more: close it so the
            # frontend reconnects instead of talking to a deaf socket
            log.error("frontend receive loop failed", error=exc)
            try:
                await asyncio.wait_for(websocket.close(), timeout=1)
            except Exception as close_exc:
                log.debug("could not close socket", error=close_exc)
            raise

    main_task = asyncio.create_task(handle_messages())
    send_messages_task = asyncio.create_task(send_messages())
    send_status_task = asyncio.create_task(client_status_loop())
    test_connection_task = asyncio.create_task(test_connection())

    connection_tasks = (
        main_task,
        send_messages_task,
        send_status_task,
        test_connection_task,
    )
    try:
        # Each task owns one connection-lifetime loop, so any return starts
        # teardown for the complete set.
        await asyncio.wait(connection_tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in connection_tasks:
            if not task.done():
                task.cancel()

        # Cancellation handlers can wait for scene release, which happens in
        # frontend_disconnect. Bound this first drain so they cannot keep the
        # active connection slot forever.
        done, _ = await asyncio.wait(
            connection_tasks,
            timeout=CONNECTION_TASK_DRAIN_TIMEOUT,
        )
        drained_results = await asyncio.gather(*done, return_exceptions=True)
        cleanup_exc = disconnect_exc or next(
            (result for result in drained_results if _is_task_failure(result)),
            None,
        )
        await frontend_disconnect(cleanup_exc)
        results = await asyncio.gather(*connection_tasks, return_exceptions=True)

    for result in results:
        if _is_task_failure(result):
            raise result
