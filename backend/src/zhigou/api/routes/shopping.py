"""Native FastAPI endpoints; business behavior preserved from the original API.

The database, inference protocols and hardware runtime are shared domain services.
All web pages are owned by frontend/. No Flask or template renderer is used here.
"""

import os
from pathlib import Path

from fastapi import APIRouter

from zhigou.api.http import g, jsonify, request, status_response
from zhigou.api.pagination import order_list_parameters
from zhigou.application.runtime import (
    APP_BUILD_ID,
    CHECKOUT_TOKEN_PATTERN,
    normalize_scan_event_payload,
)
from zhigou.infrastructure.database import DEFAULT_USER_ID, PAYMENT_METHODS


def register_routes(
    main_app, *, add_server_identity, api_error, app, current_user, database, runtime
):
    router = APIRouter(tags=["shopping"])

    @router.get("/api/health")
    def api_health():
        """Expose service and transport metadata, never shopper data or frames."""
        with runtime.lock:
            device = {key: runtime.device.get(key) for key in (
                "connected", "port", "inference_ok", "wifi_connected", "wifi_ip", "error"
            )}
            last_heartbeat = runtime._last_heartbeat_monotonic
            device["responsive"] = bool(device["connected"] and last_heartbeat is not None
                                        and runtime.clock() - last_heartbeat <= 6)
        def metadata(extension, fields):
            service = app.extensions.get(extension)
            status = service.status() if service is not None else {}
            return {key: status[key] for key in fields if key in status}

        return jsonify(
            {
                "ok": True,
                "hardware": {
                    "device": device,
                    "serial_reader": metadata("serial_reader", (
                        "enabled", "configured_port", "active_port",
                    )),
                    "camera": metadata("camera_store", (
                        "available", "stale", "width", "height", "sequence", "byte_size", "fps",
                    )),
                    "video": metadata("video_receiver", (
                        "connected", "available", "stale", "stage", "width", "height",
                        "sequence", "byte_size", "actual_fps", "enabled", "target_fps",
                        "dropped_frames", "protocol_errors", "crc_errors",
                        "jpeg_content_errors", "jpeg_marker_errors",
                    )),
                },
                "server": {
                    "build_id": APP_BUILD_ID,
                    "app_path": str(Path(__file__).resolve()),
                    "process_id": os.getpid(),
                    "started_at": app.extensions["server_started_at"],
                },
            }
        )

    @router.get("/api/state")
    def api_state():
        current_user()
        return jsonify(add_server_identity(runtime.get_state()))

    @router.post("/api/snapshot")
    def api_snapshot():
        current_user()
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or "items" not in payload:
            return api_error(
                "request body must be an object with an items member",
                "INVALID_REQUEST",
                400,
            )
        try:
            result = runtime.process_snapshot(payload["items"], source="http")
        except ValueError as exc:
            return api_error(str(exc), "INVALID_REQUEST", 400)
        return jsonify(add_server_identity(result))

    @router.post("/api/scan-event")
    def api_scan_event():
        current_user()
        payload = request.get_json(silent=True)
        try:
            event = normalize_scan_event_payload(payload)
        except ValueError as exc:
            return api_error(str(exc), "INVALID_REQUEST", 400)
        try:
            result = runtime.process_scan_event(event, source="http")
        except ValueError as exc:
            return api_error(str(exc), "CART_CONFLICT", 409)
        return jsonify(add_server_identity(result))

    @router.post("/api/cart/clear")
    def api_clear_cart():
        current_user()
        return jsonify(add_server_identity(runtime.clear_cart()))

    @router.post("/api/cart/items/{product_id}/remove-qr")
    def api_remove_qr_item(product_id: int):
        current_user()
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return api_error("request body must be an object", "INVALID_REQUEST", 400)
        quantity = payload.get("quantity", 1)
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
            return api_error(
                "quantity must be a positive integer", "INVALID_REQUEST", 400
            )
        try:
            result = runtime.remove_qr_item(product_id, quantity)
        except ValueError as exc:
            return api_error(str(exc), "CART_CONFLICT", 409)
        return jsonify(add_server_identity(result))

    @router.post("/api/cart/items/{product_id}/decrement")
    def api_decrement_cart_item(product_id: int):
        current_user()
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return api_error("request body must be an object", "INVALID_REQUEST", 400)
        quantity = payload.get("quantity", 1)
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
            return api_error(
                "quantity must be a positive integer", "INVALID_REQUEST", 400
            )
        try:
            result = runtime.decrement_cart_item(product_id, quantity)
        except ValueError as exc:
            return api_error(str(exc), "CART_CONFLICT", 409)
        return jsonify(add_server_identity(result))

    @router.post("/api/cart/items/{product_id}/remove")
    def api_remove_cart_item(product_id: int):
        current_user()
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return api_error("request body must be an object", "INVALID_REQUEST", 400)
        try:
            result = runtime.remove_cart_item(product_id)
        except ValueError as exc:
            return api_error(str(exc), "CART_CONFLICT", 409)
        return jsonify(add_server_identity(result))

    @router.post("/api/checkout")
    def api_checkout():
        user = current_user()
        tasks = getattr(runtime, "shopping_tasks", None)
        if tasks and tasks.current(user["id"])["task"]:
            return api_error("请先完成任务核对并通过任务入口下单", "RECONCILE_REQUIRED", 409)
        payload = request.get_json(silent=True)
        if payload is None:
            payload = {}
        if not isinstance(payload, dict):
            return api_error("request body must be an object", "INVALID_REQUEST", 400)
        checkout_token = payload.get("checkout_token")
        if checkout_token is not None and (
            not isinstance(checkout_token, str)
            or not CHECKOUT_TOKEN_PATTERN.fullmatch(checkout_token)
        ):
            return api_error("checkout token is invalid", "INVALID_REQUEST", 400)
        try:
            result = runtime.checkout(checkout_token)
        except ValueError as exc:
            return api_error(str(exc), "CART_CONFLICT", 409)
        return status_response(jsonify(add_server_identity(result)), 201)

    @router.post("/api/orders/{order_number}/pay")
    def api_pay_order(order_number: str):
        current_user()
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return api_error("request body must be an object", "INVALID_REQUEST", 400)
        payment_method = payload.get("payment_method")
        if payment_method not in PAYMENT_METHODS:
            return api_error("invalid payment method", "INVALID_PAYMENT_METHOD", 400)
        try:
            result = runtime.pay_order(order_number, payment_method)
        except LookupError:
            return api_error("order not found", "ORDER_NOT_FOUND", 404)
        except ValueError as exc:
            return api_error(str(exc), "PAYMENT_CONFLICT", 409)
        return jsonify(add_server_identity(result))

    @router.post("/api/orders/{order_number}/cancel")
    def api_cancel_order(order_number: str):
        current_user()
        try:
            result = runtime.cancel_order(order_number)
        except LookupError:
            return api_error("order not found", "ORDER_NOT_FOUND", 404)
        except ValueError as exc:
            return api_error(str(exc), "ORDER_CONFLICT", 409)
        return jsonify(add_server_identity(result))

    @router.get("/api/orders")
    def api_orders():
        user = current_user()
        try:
            parameters = order_list_parameters(request.args)
        except ValueError as exc:
            return api_error(str(exc), "INVALID_REQUEST", 400)
        return jsonify(database.list_order_page(user_id=user["id"], **parameters))

    @router.get("/api/orders/{order_number}")
    def api_order_detail(order_number: str):
        user = current_user()
        order = database.get_order(order_number, user_id=user["id"])
        if order is None:
            return api_error("order not found", "ORDER_NOT_FOUND", 404)
        return jsonify({"order": order})

    @router.post("/api/cart/device/bind")
    def api_claim_device():
        user = current_user()
        client_id = getattr(g, "device_client_id", None)
        if app.extensions["serial_reader"] is None:
            return api_error(
                "当前为无硬件 Demo，可用模拟识别加购；连接硬件请使用真机启动器或 --hardware",
                "HARDWARE_DISABLED",
                409,
            )
        with runtime.lock:
            runtime._validate_device_binding()
            bound = (
                database.get_user(runtime._active_user_id)
                if runtime._device_bound
                else None
            )
            if bound and runtime.device_binding_for(user["id"], client_id) != "mine":
                return api_error(
                    "设备正由其他登录会话使用，请先在原端释放，或由管理员重新分配",
                    "DEVICE_BUSY",
                    409,
                )
            runtime._active_user_id = user["id"]
            runtime._device_bound = True
            runtime._device_owner_session = client_id
            return jsonify(add_server_identity(runtime.get_state()))

    @router.post("/api/cart/device/release")
    def api_release_device():
        user = current_user()
        client_id = getattr(g, "device_client_id", None)
        with runtime.lock:
            runtime._validate_device_binding()
            if runtime._device_bound and runtime.device_binding_for(user["id"], client_id) != "mine":
                return api_error("只能释放当前账号绑定的设备", "DEVICE_BUSY", 409)
            tasks = getattr(runtime, "shopping_tasks", None)
            if tasks:
                tasks.close_rounds("device_released", uid=user["id"], device_only=True)
            runtime._active_user_id = DEFAULT_USER_ID
            runtime._device_bound = False
            runtime._device_owner_session = None
            return jsonify(add_server_identity(runtime.get_state()))

    @router.post("/api/cart/items/{product_id}/add", tags=["购物车"])
    def add_catalog_item(product_id: int):
        user = current_user()
        product = next(
            (p for p in database.list_products() if p["id"] == product_id), None
        )
        if not product:
            return api_error("商品不存在或已下架", "PRODUCT_NOT_FOUND", 404)
        try:
            if product["recognition_mode"] == "qr":
                database.add_qr_item(product["sku"], user_id=user["id"])
            else:
                database.add_vision_item(
                    product["recognition_label"], user_id=user["id"]
                )
        except ValueError as exc:
            return api_error(str(exc), "CART_CONFLICT", 409)
        return jsonify(add_server_identity(runtime.get_state()))

    main_app.include_router(router)
