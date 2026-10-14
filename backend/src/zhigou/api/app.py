"""Pure software FastAPI application shared by Web and native WeChat clients."""
import hashlib
import logging
import os
from datetime import datetime
from pathlib import Path
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse
from zhigou.core.access_control import allowed_roles
from zhigou.core.settings import Settings
from zhigou.api.http import g, jsonify, request_context, status_response
from zhigou.api.browser_session import authentication_token
from zhigou.application.runtime import APP_BUILD_ID, CartRuntime
from zhigou.infrastructure.database import DEFAULT_USER_ID, Database
from zhigou.domain.knowledge_base import initialize_knowledge
from zhigou.domain.food_catalog import initialize_demo_foods
from zhigou.domain.store_map import initialize_layout_store

def create_app(database_path=None):
    settings=Settings.from_environment()
    database=Database(database_path or Path.cwd()/'smart_cart.db');database.initialize()
    try:
        initialize_layout_store(database);initialize_demo_foods(database)
    except (OSError,ValueError) as exc:
        logging.getLogger('zhigou.api').warning('空间资料不可用，目录仍可选购：%s',exc)
    initialize_knowledge(database)
    runtime=CartRuntime(database)
    from zhigou.application.shopping_tasks import ShoppingTaskService
    tasks=ShoppingTaskService(database,runtime);runtime.shopping_tasks=tasks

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
        version="3.0.0",
        dependencies=[Depends(request_context), Depends(require_access)],
    )
    app.extensions={'database':database,'cart_runtime':runtime,'shopping_tasks':tasks,
                    'server_started_at':datetime.now().isoformat(timespec='seconds')}
    app.logger=logging.getLogger('zhigou.api')

    @app.middleware('http')
    async def retired_hardware(req,call_next):
        path=req.url.path
        if path in {'/api/snapshot','/api/scan-event'} or path.startswith(('/api/video/','/api/camera/','/api/cart/device/','/api/admin/device')) or path.endswith('/recognition-bindings') or path.startswith('/api/shopping/check-events/'):
            return JSONResponse({'api_version':'1.0.2','error':'设备接口已退役，请更新客户端并使用商品目录或商品核对。','error_code':'FEATURE_RETIRED'},status_code=410)
        return await call_next(req)

    def add_server_identity(payload):
        payload['server']={'build_id':APP_BUILD_ID,'process_id':os.getpid(),'started_at':app.extensions['server_started_at'],'edition':'software'}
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

    def authenticated_user():
        if hasattr(g, "authenticated_user"):
            return g.authenticated_user
        token = authentication_token()
        g.session_digest = hashlib.sha256(token.encode("utf-8")).hexdigest() if token else None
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
