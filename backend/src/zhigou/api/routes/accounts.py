"""Native FastAPI endpoints; business behavior preserved from the original API.

The database, inference protocols and hardware runtime are shared domain services.
All web pages are owned by frontend/. No Flask or template renderer is used here.
"""

from fastapi import APIRouter

from zhigou.api.http import jsonify, request, status_response


def register_routes(main_app, *, api_error, authenticated_user, database):
    router = APIRouter(tags=["accounts"])

    @router.get("/api/admin/users")
    def api_admin_users():
        try:
            limit = int(request.args.get("limit", 100))
        except (TypeError, ValueError):
            return api_error("limit must be an integer", "INVALID_REQUEST", 400)
        return jsonify({"users": database.list_users(limit, request.args.get("q"))})

    @router.post("/api/admin/users")
    def api_admin_create_user():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return api_error("请提交账号资料", "INVALID_USER", 400)
        role = payload.get("role", "user")
        if role not in ("user", "merchant", "admin"):
            return api_error("角色无效", "INVALID_ROLE", 400)
        try:
            result = database.register_user(
                payload.get("username"),
                payload.get("nickname"),
                payload.get("password"),
                payload.get("phone"),
            )
            user = database.set_user_role(result["user"]["id"], role)
            database.revoke_user_sessions(user["id"])
            return status_response(jsonify({"user": user}), 201)
        except ValueError as exc:
            return api_error(str(exc), "INVALID_USER", 400)

    @router.put("/api/admin/users/{user_id}/role")
    def api_admin_user_role(user_id: int):
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return api_error("请提交角色", "INVALID_ROLE", 400)
        if user_id == authenticated_user()["id"]:
            return api_error(
                "不能修改自己的角色，请由另一位管理员操作", "ROLE_CONFLICT", 409
            )
        try:
            user = database.set_user_role(user_id, payload.get("role"))
            return jsonify({"user": user})
        except ValueError as exc:
            return api_error(str(exc), "ROLE_CONFLICT", 409)

    @router.get("/api/admin/users/{user_id}")
    def api_admin_user_detail(user_id: int):
        user = database.get_user_any(user_id)
        if user is None:
            return api_error("用户不存在", "USER_NOT_FOUND", 404)
        return jsonify(
            {
                "user": user,
                "orders": database.list_orders(20, user_id=user_id),
                "redemptions": database.list_user_redemptions(user_id, 20),
                "points_ledger": database.list_points_ledger(user_id, 20),
            }
        )

    @router.post("/api/admin/users/{user_id}/deactivate")
    def api_admin_deactivate_user(user_id: int):
        try:
            user = database.deactivate_user(user_id)
        except ValueError as exc:
            return api_error(str(exc), "ACCOUNT_CONFLICT", 409)
        return jsonify({"user": user})

    @router.post("/api/admin/users/{user_id}/activate")
    def api_admin_activate_user(user_id: int):
        try:
            user = database.activate_user(user_id)
        except ValueError as exc:
            return api_error(str(exc), "ACCOUNT_CONFLICT", 409)
        return jsonify({"user": user})

    @router.get("/api/admin/members/overview")
    def api_admin_members_overview():
        users = database.list_users(500)
        return jsonify(
            {
                "summary": {
                    "user_count": len(users),
                    "member_count": sum((user["active"] for user in users)),
                    "points_total": sum((user["points"] for user in users)),
                },
                "users": users if authenticated_user()["role"] == "admin" else [],
                "gifts": database.list_gifts(include_inactive=True),
            }
        )

    main_app.include_router(router)
