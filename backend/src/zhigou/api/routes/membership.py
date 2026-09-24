"""Native FastAPI endpoints; business behavior preserved from the original API.

The database, inference protocols and hardware runtime are shared domain services.
All web pages are owned by frontend/. No Flask or template renderer is used here.
"""

from fastapi import APIRouter

from zhigou.api.http import jsonify, request


def register_routes(main_app, *, api_error, current_user, database):
    router = APIRouter(tags=["membership"])

    @router.get("/api/member/summary")
    def api_member_summary():
        user = current_user()
        return jsonify(database.get_member_summary(user["id"]))

    @router.post("/api/member/redeem")
    def api_member_redeem():
        user = current_user()
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return api_error("request body must be an object", "INVALID_REQUEST", 400)
        try:
            gift_id = payload.get("gift_id")
            if isinstance(gift_id, bool):
                raise ValueError("礼品编号无效")
            gift_id = int(gift_id)
            summary = database.redeem_gift(user["id"], gift_id)
        except (TypeError, ValueError) as exc:
            return api_error(str(exc), "MEMBER_CONFLICT", 409)
        return jsonify(summary)

    @router.get("/api/gifts")
    def api_gifts():
        return jsonify({"gifts": database.list_gifts()})

    main_app.include_router(router)
