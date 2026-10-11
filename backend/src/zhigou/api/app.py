"""Native FastAPI endpoints; business behavior preserved from the original API.

The database, inference protocols and hardware runtime are shared domain services.
All web pages are owned by frontend/. No Flask or template renderer is used here.
"""

import logging
import hashlib
import os
import threading
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse

from zhigou.core.access_control import allowed_roles
from zhigou.core.settings import Settings
from zhigou.api.http import Response, g, jsonify, request, request_context, status_response
from zhigou.api.browser_session import authentication_token
from zhigou.application.runtime import (
    APP_BUILD_ID,
    VIDEO_CONTROL_COMMANDS,
    VIDEO_TARGET_FPS_VALUES,
    CartRuntime,
    SerialSnapshotReader,
    _activate_serial_reader,
    apply_no_cache,
    build_video_config,
)
from zhigou.infrastructure.camera_frames import CameraFrameStore
from zhigou.infrastructure.database import DEFAULT_USER_ID, Database
from zhigou.domain.knowledge_base import initialize_knowledge
from zhigou.domain.food_catalog import initialize_demo_foods
from zhigou.domain.store_map import initialize_layout_store
from zhigou.infrastructure.wifi_video import WiFiVideoReceiver


def create_app(
    database_path=None,
    start_serial=False,
    camera_store=None,
    video_receiver=None,
    start_video=None,
    require_user_auth=True,
):
    settings = Settings.from_environment()
    if database_path is None:
        database_path = Path.cwd() / "smart_cart.db"
    database = Database(database_path)
    database.initialize()
    try:
        initialize_layout_store(database)
        initialize_demo_foods(database)
    except (OSError, ValueError) as exc:
        logging.getLogger("smartcart.api").warning("Store navigation unavailable; shopping remains enabled: %s", exc)
    initialize_knowledge(database)
    runtime = CartRuntime(database)
    runtime.require_device_binding = True
    from zhigou.application.shopping_tasks import ShoppingTaskService
    tasks = ShoppingTaskService(database, runtime)
    runtime.shopping_tasks = tasks
    camera_store = camera_store or CameraFrameStore()
    if video_receiver is None:
        video_receiver = WiFiVideoReceiver(
            host=settings.video_bind_host,
            port=settings.video_port,
        )
    if start_video is None:
        start_video = False
    video_config = build_video_config(settings.video_stream_url, settings.video_stream_kind)

    @asynccontextmanager
    async def lifespan(application):
        if start_serial:
            reader = SerialSnapshotReader(
                runtime,
                port=settings.serial_port,
                baudrate=settings.serial_baudrate,
                camera_store=camera_store,
            )
            _activate_serial_reader(reader)
            app.extensions["serial_reader"] = reader
        if start_video:
            try:
                video_receiver.start()
            except (OSError, RuntimeError) as exc:
                app.extensions["video_start_error"] = str(exc)
                app.logger.error("WiFi video receiver failed to start: %s", exc)
        try:
            yield
        finally:
            cleanup_video_receiver()
            reader = app.extensions.get("serial_reader")
            if reader:
                reader.stop()

    def require_access(req: Request):
        user = authenticated_user()
        origin = req.headers.get("origin", "").rstrip("/")
        if req.method not in {"GET", "HEAD", "OPTIONS"}:
            trusted = {str(req.base_url).rstrip("/"), *origins}
            if origin and origin not in trusted:
                raise HTTPException(
                    403, {"error": "不允许跨站提交操作", "error_code": "CSRF_REJECTED"}
                )
            if not origin and req.headers.get("sec-fetch-site") == "cross-site":
                raise HTTPException(
                    403, {"error": "不允许跨站提交操作", "error_code": "CSRF_REJECTED"}
                )
        roles = allowed_roles(req.url.path, req.method)
        if roles is not None:
            if user is None:
                raise HTTPException(
                    401, {"error": "请先登录后再继续", "error_code": "AUTH_REQUIRED"}
                )
            if user["role"] not in roles:
                raise HTTPException(
                    403, {"error": "当前账号没有此操作权限", "error_code": "FORBIDDEN"}
                )

    origins = list(settings.frontend_origins)
    app = FastAPI(
        title="智购视界 API",
        version="2.0.0",
        dependencies=[Depends(request_context), Depends(require_access)],
        lifespan=lifespan,
    )
    app.extensions = {}
    app.logger = logging.getLogger("smartcart.api")
    app.extensions["database"] = database
    app.extensions["cart_runtime"] = runtime
    app.extensions["shopping_tasks"] = tasks
    app.extensions["camera_store"] = camera_store
    app.extensions["serial_reader"] = None
    app.extensions["video_receiver"] = video_receiver
    app.extensions["video_start_error"] = None
    app.extensions["video_config"] = video_config
    app.extensions["server_started_at"] = datetime.now().isoformat(timespec="seconds")
    video_cleanup_lock = threading.Lock()
    video_cleanup_done = False

    def get_browser_video_config():
        config = dict(video_config)
        if config["enabled"] or config["error"]:
            return config
        try:
            status = video_receiver.status()
        except Exception:
            return config
        if (
            status.get("running")
            and status.get("connected")
            and status.get("available")
            and (status.get("stage") == "streaming")
            and (not status.get("stale"))
        ):
            config.update(enabled=True, kind="mjpeg", url="/api/video/stream")
        return config

    def cleanup_video_receiver():
        nonlocal video_cleanup_done
        with video_cleanup_lock:
            if video_cleanup_done:
                return
            video_cleanup_done = True
        try:
            video_receiver.stop()
        except RuntimeError:
            pass

    app.extensions["cleanup_video_receiver"] = cleanup_video_receiver

    def add_server_identity(payload):
        reader = app.extensions["serial_reader"]
        payload["server"] = {
            "build_id": APP_BUILD_ID,
            "app_path": str(Path(__file__).resolve()),
            "process_id": os.getpid(),
            "started_at": app.extensions["server_started_at"],
            "serial_reader": reader.status()
            if reader
            else {
                "enabled": False,
                "configured_port": None,
                "baudrate": None,
                "running": False,
                "active_port": None,
            },
        }
        payload["camera"] = camera_store.status()
        payload["video"] = get_browser_video_config()
        return payload

    def api_error(message, error_code, status_code):
        payload = {"error": message}
        if error_code:
            payload["error_code"] = error_code
        return status_response(jsonify(payload), status_code)

    def voice_api_error(message, error_code, status_code):
        response = api_error(message, error_code, status_code)
        response.headers["X-Voice-Error-Code"] = error_code
        return response

    def build_video_frame_response(jpeg_bytes, sequence, width, height):
        response = Response(jpeg_bytes, mimetype="image/jpeg")
        response.headers["X-Video-Sequence"] = str(sequence)
        if width is not None:
            response.headers["X-Video-Width"] = str(width)
        if height is not None:
            response.headers["X-Video-Height"] = str(height)
        return apply_no_cache(response)

    def get_current_video_frame():
        return video_receiver.get_frame_snapshot()

    def get_video_status():
        status = dict(video_receiver.status())
        start_error = app.extensions["video_start_error"]
        if start_error:
            status.update(stage="error", running=False, start_error=start_error)
        return status

    def video_receiver_is_running():
        status = get_video_status()
        running = status.get("running")
        if running is not None:
            return bool(running)
        return status.get("stage") not in {"stopped", "error"}

    def parse_video_control_payload(payload):
        if not isinstance(payload, dict):
            raise ValueError("request body must be an object")
        command = payload.get("command")
        if not isinstance(command, str) or command not in VIDEO_CONTROL_COMMANDS:
            raise ValueError("command must be one of START, STOP, or TARGET_FPS")
        has_target_fps = "target_fps" in payload
        target_fps = payload.get("target_fps")
        if command == "TARGET_FPS":
            if (
                not has_target_fps
                or isinstance(target_fps, bool)
                or (not isinstance(target_fps, int))
                or (target_fps not in VIDEO_TARGET_FPS_VALUES)
            ):
                raise ValueError("target_fps must be one of 10, 11, 12, 15, or 20")
        elif has_target_fps:
            raise ValueError("target_fps is only allowed for TARGET_FPS")
        return (command, target_fps if command == "TARGET_FPS" else None)

    def authenticated_user():
        if hasattr(g, "authenticated_user"):
            return g.authenticated_user
        token = authentication_token()
        g.device_client_id = hashlib.sha256(token.encode("utf-8")).hexdigest() if token else None
        g.authenticated_user = database.get_user_by_token(token) if token else None
        return g.authenticated_user

    def current_user():
        user = authenticated_user()
        if user is None:
            user = database.get_user(DEFAULT_USER_ID)
        runtime.set_active_user(user["id"])
        return user

    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"],
        allow_headers=["Content-Type", "Authorization", "X-User-Token", "X-Browser-Session"],
        expose_headers=["X-Video-Sequence", "X-Video-Width", "X-Video-Height"],
    )

    @app.exception_handler(HTTPException)
    async def http_error(req, exc):
        return JSONResponse(
            exc.detail if isinstance(exc.detail, dict) else {"error": str(exc.detail)},
            status_code=exc.status_code,
        )

    @app.exception_handler(Exception)
    async def internal_error(req, exc):
        app.logger.exception("API request failed", exc_info=exc)
        return JSONResponse(
            {"error": "服务暂时不可用，请稍后重试", "error_code": "INTERNAL_ERROR"},
            status_code=500,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(req, exc):
        from fastapi.exception_handlers import request_validation_exception_handler
        if req.url.path.startswith(("/api/shopping/tasks", "/api/shopping/check-rounds/", "/api/shopping/check-events/")) or req.url.path.endswith(("/purchase-profile", "/recognition-bindings")):
            from zhigou.domain.task_inputs import API_VERSION
            return JSONResponse({"error": "请求路径或参数类型无效", "error_code": "INVALID_REQUEST", "api_version": API_VERSION}, status_code=400)
        return await request_validation_exception_handler(req, exc)

    from zhigou.api.routes.auth import register_routes as register_auth

    register_auth(
        app,
        add_server_identity=add_server_identity,
        api_error=api_error,
        authenticated_user=authenticated_user,
        current_user=current_user,
        database=database,
        runtime=runtime,
    )
    from zhigou.api.routes.membership import register_routes as register_membership

    register_membership(
        app, api_error=api_error, current_user=current_user, database=database
    )
    from zhigou.api.routes.shopping import register_routes as register_shopping

    register_shopping(
        app,
        add_server_identity=add_server_identity,
        api_error=api_error,
        app=app,
        current_user=current_user,
        database=database,
        runtime=runtime,
    )
    from zhigou.api.routes.devices import register_routes as register_devices

    register_devices(
        app,
        api_error=api_error,
        current_user=current_user,
        runtime=runtime,
        build_video_frame_response=build_video_frame_response,
        camera_store=camera_store,
        get_browser_video_config=get_browser_video_config,
        get_current_video_frame=get_current_video_frame,
        get_video_status=get_video_status,
        parse_video_control_payload=parse_video_control_payload,
        video_receiver=video_receiver,
        video_receiver_is_running=video_receiver_is_running,
    )
    from zhigou.api.routes.assistant import register_routes as register_assistant

    register_assistant(
        app,
        add_server_identity=add_server_identity,
        api_error=api_error,
        current_user=current_user,
        database=database,
        runtime=runtime,
        voice_api_error=voice_api_error,
    )
    from zhigou.api.routes.store import register_routes as register_store

    register_store(app, api_error=api_error, database=database)
    from zhigou.api.routes.operations import register_routes as register_operations

    register_operations(
        app,
        api_error=api_error,
        database=database,
        get_video_status=get_video_status,
        runtime=runtime,
    )
    from zhigou.api.routes.accounts import register_routes as register_accounts

    register_accounts(
        app,
        api_error=api_error,
        authenticated_user=authenticated_user,
        database=database,
    )
    from zhigou.api.routes.inventory import register_routes as register_inventory

    register_inventory(app, api_error=api_error, database=database)
    from zhigou.api.routes.tasks import register_routes as register_tasks
    register_tasks(app, current_user=current_user, tasks=tasks, database=database)
    from zhigou.api.openapi import install_openapi

    install_openapi(app)
    return app
