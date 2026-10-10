"""Native FastAPI endpoints; business behavior preserved from the original API.

The database, inference protocols and hardware runtime are shared domain services.
All web pages are owned by frontend/. No Flask or template renderer is used here.
"""

from fastapi import APIRouter

from zhigou.api.http import g, jsonify, request, status_response
from zhigou.api.browser_session import authentication_token, browser_cookie_name
from zhigou.infrastructure.database import DEFAULT_USER_ID, AccountDisabledError, InvalidCredentialsError


def register_routes(
    main_app,
    *,
    add_server_identity,
    api_error,
    authenticated_user,
    current_user,
    database,
    runtime,
):
    router = APIRouter(tags=["auth"])

    @router.post("/api/auth/logout")
    def api_logout():
        user = authenticated_user()
        with runtime.lock:
            tasks = getattr(runtime, "shopping_tasks", None)
            if tasks and user:
                tasks.close_rounds("logout", uid=user["id"], session=getattr(g, "device_client_id", None))
            if (
                user
                and runtime._device_bound
                and (runtime._active_user_id == user["id"])
                and runtime.device_binding_for(user["id"], getattr(g, "device_client_id", None)) == "mine"
            ):
                runtime._device_bound = False
                runtime._active_user_id = DEFAULT_USER_ID
                runtime._device_owner_session = None
        token = authentication_token()
        if token:
            database.revoke_session(token)
        response = jsonify({"ok": True})
        response.delete_cookie(browser_cookie_name(), path="/")
        return response

    @router.post("/api/auth/login")
    def api_auth_login():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return api_error("request body must be an object", "INVALID_REQUEST", 400)
        try:
            if (
                payload.get("identifier") is not None
                or payload.get("password") is not None
            ):
                result = database.authenticate_user(
                    payload.get("identifier"), payload.get("password")
                )
            else:
                return api_error("请输入账号和密码", "INVALID_CREDENTIALS", 400)
        except AccountDisabledError as exc:
            return status_response(
                jsonify(
                    {
                        "error": str(exc),
                        "error_code": "ACCOUNT_DISABLED",
                        "can_re_register": True,
                        "user": exc.user,
                    }
                ),
                403,
            )
        except InvalidCredentialsError:
            return api_error("账号或密码错误", "INVALID_CREDENTIALS", 401)
        except ValueError as exc:
            return api_error(str(exc), "INVALID_USER", 400)
        previous_user = authenticated_user()
        with runtime.lock:
            if previous_user:
                tasks = getattr(runtime, "shopping_tasks", None)
                previous_session = getattr(g, "device_client_id", None)
                if tasks:
                    tasks.close_rounds("login_session_changed", uid=previous_user["id"], session=previous_session)
                if runtime._device_bound and runtime.device_binding_for(previous_user["id"], previous_session) == "mine":
                    runtime._device_bound = False
                    runtime._device_owner_session = None
                    runtime._active_user_id = DEFAULT_USER_ID
        runtime.set_active_user(result["user"]["id"])
        state = add_server_identity(runtime.get_state())
        response = jsonify(
            {"token": result["token"], "user": result["user"], "state": state}
        )
        if payload.get("browser_session") is True:
            response.set_cookie(
                browser_cookie_name(),
                result["token"],
                httponly=True,
                secure=request.is_secure,
                samesite="Strict",
                max_age=7 * 24 * 3600,
                path="/",
            )
        return response

    @router.post("/api/auth/register")
    def api_auth_register():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return api_error("request body must be an object", "INVALID_REQUEST", 400)
        if payload.get("role", "user") != "user":
            return api_error(
                "自行注册仅能创建普通用户，商户需管理员授权", "FORBIDDEN", 403
            )
        try:
            result = database.register_user(
                payload.get("username"),
                payload.get("nickname"),
                payload.get("password"),
                payload.get("phone"),
            )
        except ValueError as exc:
            return api_error(str(exc), "REGISTRATION_FAILED", 409)
        runtime.set_active_user(result["user"]["id"])
        return status_response(
            jsonify({"token": result["token"], "user": result["user"]}), 201
        )

    @router.get("/api/auth/me")
    def api_auth_me():
        user = authenticated_user()
        return jsonify({"user": user})

    @router.put("/api/auth/profile")
    def api_auth_profile():
        user = current_user()
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return api_error("request body must be an object", "INVALID_REQUEST", 400)
        if set(payload) - {"nickname", "phone", "avatar_url"}:
            return api_error(
                "不能通过个人资料修改角色、积分或账号状态", "INVALID_USER", 400
            )
        try:
            user = database.update_user(
                user["id"],
                payload.get("nickname"),
                payload.get("phone"),
                payload.get("avatar_url"),
            )
        except ValueError as exc:
            return api_error(str(exc), "INVALID_USER", 400)
        return jsonify({"user": user})

    @router.put("/api/auth/password")
    def api_auth_password():
        user = current_user()
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return api_error("request body must be an object", "INVALID_REQUEST", 400)
        try:
            updated = database.change_password(
                user["id"], payload.get("old_password"), payload.get("new_password")
            )
        except InvalidCredentialsError as exc:
            return api_error(str(exc), "INVALID_CREDENTIALS", 401)
        except ValueError as exc:
            return api_error(str(exc), "INVALID_PASSWORD", 400)
        return jsonify({"user": updated})

    @router.delete("/api/auth/account")
    def api_auth_account():
        user = current_user()
        try:
            disabled = database.deactivate_user(user["id"])
        except ValueError as exc:
            return api_error(str(exc), "ACCOUNT_CONFLICT", 409)
        runtime.set_active_user(DEFAULT_USER_ID)
        return jsonify({"user": disabled, "message": "账号已注销，历史记录已保留"})

    main_app.include_router(router)
