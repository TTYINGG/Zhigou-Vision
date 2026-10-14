"""Native FastAPI endpoints; business behavior preserved from the original API.

Cart, task and order rules are shared by both software clients.
All web pages are owned by frontend/. No Flask or template renderer is used here.
"""

import os
from pathlib import Path

from fastapi import APIRouter

from zhigou.api.http import jsonify, request, status_response
from zhigou.api.pagination import order_list_parameters
from zhigou.application.runtime import (
    APP_BUILD_ID,
    CHECKOUT_TOKEN_PATTERN,
)
from zhigou.infrastructure.database import DEFAULT_USER_ID, PAYMENT_METHODS


def register_routes(
    main_app, *, add_server_identity, api_error, app, current_user, database, runtime
):
    router = APIRouter(tags=["shopping"])

    @router.get("/api/health")
    def api_health():
        return jsonify({'ok':True,'edition':'software','server':{'build_id':APP_BUILD_ID,'started_at':app.extensions['server_started_at']}})

    @router.get("/api/state")
    def api_state():
        current_user()
        return jsonify(add_server_identity(runtime.get_state()))

    @router.post("/api/cart/clear")
    def api_clear_cart():
        current_user()
        return jsonify(add_server_identity(runtime.clear_cart()))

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

    @router.post("/api/cart/items/{product_id}/add", tags=["购物车"])
    def add_catalog_item(product_id: int):
        user = current_user()
        product = next(
            (p for p in database.list_products() if p["id"] == product_id), None
        )
        if not product:
            return api_error("商品不存在或已下架", "PRODUCT_NOT_FOUND", 404)
        try:
            database.add_catalog_item(product_id,user_id=user['id'])
        except ValueError as exc:
            return api_error(str(exc), "CART_CONFLICT", 409)
        return jsonify(add_server_identity(runtime.get_state()))

    main_app.include_router(router)
