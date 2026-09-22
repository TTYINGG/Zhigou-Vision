"""Native FastAPI endpoints; business behavior preserved from the original API.

The database, inference protocols and hardware runtime are shared domain services.
All web pages are owned by frontend/. No Flask or template renderer is used here.
"""

from fastapi import APIRouter

from backend.http import jsonify, request, status_response


def register_routes(main_app, *, api_error, database):
    router = APIRouter(tags=["inventory"])

    @router.get("/api/admin/gifts")
    def api_admin_list_gifts():
        return jsonify({"gifts": database.list_gifts(include_inactive=True)})

    @router.post("/api/admin/gifts")
    def api_admin_create_gift():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return api_error("request body must be an object", "INVALID_REQUEST", 400)
        try:
            gift = database.create_gift(
                payload.get("gift_code"),
                payload.get("name"),
                payload.get("description"),
                payload.get("points_cost"),
                payload.get("stock_quantity", 0),
            )
        except ValueError as exc:
            return api_error(str(exc), "INVALID_GIFT", 400)
        return status_response(jsonify({"gift": gift}), 201)

    @router.put("/api/admin/gifts/{gift_id}")
    def api_admin_update_gift(gift_id: int):
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return api_error("request body must be an object", "INVALID_REQUEST", 400)
        try:
            gift = database.update_gift(gift_id, **payload)
        except ValueError as exc:
            status = 404 if str(exc) == "礼品不存在" else 400
            return api_error(
                str(exc), "GIFT_NOT_FOUND" if status == 404 else "INVALID_GIFT", status
            )
        return jsonify({"gift": gift})

    @router.post("/api/admin/gifts/{gift_id}/{action}")
    def api_admin_set_gift_active(gift_id: int, action: str):
        if action not in {"disable", "enable"}:
            return api_error("礼品状态操作无效", "INVALID_REQUEST", 400)
        try:
            gift = database.set_gift_active(gift_id, action == "enable")
        except ValueError as exc:
            return api_error(str(exc), "GIFT_NOT_FOUND", 404)
        return jsonify({"gift": gift})

    @router.post("/api/admin/gifts/{gift_id}/stock")
    def api_admin_adjust_gift_stock(gift_id: int):
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return api_error("request body must be an object", "INVALID_REQUEST", 400)
        try:
            gift = database.adjust_gift_stock(gift_id, payload.get("change_quantity"))
        except (TypeError, ValueError) as exc:
            return api_error(str(exc), "INVENTORY_CONFLICT", 409)
        return jsonify({"gift": gift})

    @router.get("/api/admin/products")
    def api_admin_products():
        include_inactive = request.args.get("include_inactive", "1") not in {
            "0",
            "false",
        }
        return jsonify({"products": database.list_admin_products(include_inactive)})

    @router.post("/api/admin/products")
    def api_admin_create_product():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return api_error("request body must be an object", "INVALID_REQUEST", 400)
        try:
            product = database.create_product(
                payload.get("sku"),
                payload.get("recognition_label"),
                payload.get("recognition_mode", "vision"),
                payload.get("name"),
                payload.get("price_cents"),
                payload.get("stock_quantity", 0),
                payload.get("stock_warning", 10),
                **{
                    field: payload[field]
                    for field in (
                        "category",
                        "unit",
                        "purpose_tags",
                        "description",
                        "zone",
                        "shelf",
                        "level",
                    )
                    if field in payload
                },
            )
        except ValueError as exc:
            return api_error(str(exc), "INVALID_PRODUCT", 400)
        return status_response(jsonify({"product": product}), 201)

    @router.put("/api/admin/products/{product_id}")
    def api_admin_update_product(product_id: int):
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return api_error("request body must be an object", "INVALID_REQUEST", 400)
        try:
            product = database.update_product(product_id, **payload)
        except ValueError as exc:
            status = 404 if str(exc) == "商品不存在" else 400
            return api_error(
                str(exc),
                "PRODUCT_NOT_FOUND" if status == 404 else "INVALID_PRODUCT",
                status,
            )
        return jsonify({"product": product})

    @router.post("/api/admin/products/{product_id}/disable")
    def api_admin_disable_product(product_id: int):
        try:
            product = database.set_product_active(product_id, False)
        except ValueError as exc:
            return api_error(str(exc), "PRODUCT_NOT_FOUND", 404)
        return jsonify({"product": product})

    @router.post("/api/admin/products/{product_id}/enable")
    def api_admin_enable_product(product_id: int):
        try:
            product = database.set_product_active(product_id, True)
        except ValueError as exc:
            return api_error(str(exc), "PRODUCT_NOT_FOUND", 404)
        return jsonify({"product": product})

    @router.get("/api/admin/inventory")
    def api_admin_inventory():
        try:
            limit = int(request.args.get("limit", 100))
            product_id = request.args.get("product_id")
            product_id = int(product_id) if product_id not in {None, ""} else None
            source = request.args.get("source") or None
            logs = database.list_all_inventory_logs(limit, product_id, source)
        except (TypeError, ValueError):
            return api_error("库存流水筛选参数无效", "INVALID_REQUEST", 400)
        return jsonify(
            {
                "products": database.list_admin_products(include_inactive=False),
                "logs": logs,
            }
        )

    @router.post("/api/admin/inventory/{product_id}/adjust")
    def api_admin_adjust_inventory(product_id: int):
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return api_error("request body must be an object", "INVALID_REQUEST", 400)
        try:
            product = database.adjust_stock(
                product_id,
                payload.get("change_quantity"),
                payload.get("reason", "手动调整"),
            )
        except (TypeError, ValueError) as exc:
            return api_error(str(exc), "INVENTORY_CONFLICT", 409)
        return jsonify({"product": product})

    @router.get("/api/admin/inventory/logs")
    def api_admin_inventory_logs():
        try:
            limit = int(request.args.get("limit", 100))
            product_id = request.args.get("product_id")
            product_id = int(product_id) if product_id not in {None, ""} else None
            source = request.args.get("source") or None
            logs = database.list_all_inventory_logs(limit, product_id, source)
        except (TypeError, ValueError):
            return api_error("库存流水筛选参数无效", "INVALID_REQUEST", 400)
        return jsonify({"logs": logs})

    main_app.include_router(router)
