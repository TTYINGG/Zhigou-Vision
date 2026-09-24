"""Native FastAPI endpoints; business behavior preserved from the original API.

The database, inference protocols and hardware runtime are shared domain services.
All web pages are owned by frontend/. No Flask or template renderer is used here.
"""

from datetime import datetime, timedelta

from fastapi import APIRouter

from zhigou.api.http import jsonify, request
from zhigou.application.runtime import (
    apply_no_cache,
    build_admin_device_monitor,
    build_local_merchant_analysis,
    build_merchant_ai_context,
    get_deepseek_service,
)
from zhigou.infrastructure.database import format_money as database_format_money
from zhigou.infrastructure.deepseek_service import DeepSeekConfigurationError, DeepSeekRequestError


def register_routes(main_app, *, api_error, database, get_video_status, runtime):
    router = APIRouter(tags=["operations"])

    @router.get("/api/admin/overview")
    def api_admin_overview():
        overview = database.get_admin_overview()
        orders = database.list_admin_orders(100)
        pending_orders = [
            order
            for order in orders
            if order.get("payment_status") == "pending"
            and order.get("order_status") != "cancelled"
        ]
        device = runtime.get_state().get("device", {})
        device_online = bool(device.get("connected") and device.get("responsive"))
        actions = []
        if overview["low_stock_count"]:
            actions.append(
                {
                    "key": "low_stock",
                    "level": "warning",
                    "title": f"{overview['low_stock_count']} 个商品库存预警",
                    "detail": "建议查看库存并及时补货",
                    "target": "inventory",
                }
            )
        if pending_orders:
            actions.append(
                {
                    "key": "pending_orders",
                    "level": "warning",
                    "title": f"{len(pending_orders)} 笔订单待支付",
                    "detail": "可进入销售订单查看订单状态",
                    "target": "orders",
                }
            )
        if not device_online:
            actions.append(
                {
                    "key": "device_offline",
                    "level": "danger",
                    "title": "视觉识别终端未在线",
                    "detail": "请检查 CanMV 串口和设备心跳",
                    "target": "device",
                }
            )
        return jsonify(
            {
                "overview": overview,
                "actions": actions,
                "overview_meta": {
                    "scope": "今日已支付订单",
                    "device_online": device_online,
                    "date": overview["date"],
                    "generated_at": datetime.now().isoformat(timespec="seconds"),
                    "data_sources": ["已支付订单", "库存流水", "会员账户", "终端心跳"],
                },
            }
        )

    @router.get("/api/admin/orders")
    def api_admin_orders():
        status = request.args.get("status")
        if status not in {None, "pending", "paid"}:
            return api_error("订单状态无效", "INVALID_REQUEST", 400)
        try:
            limit = int(request.args.get("limit", 100))
        except (TypeError, ValueError):
            return api_error("limit must be an integer", "INVALID_REQUEST", 400)
        return jsonify({"orders": database.list_admin_orders(limit, status)})

    @router.get("/api/admin/orders/{order_number}")
    def api_admin_order_detail(order_number: str):
        order = database.get_order(order_number)
        if order is None:
            return api_error("order not found", "ORDER_NOT_FOUND", 404)
        return jsonify({"order": order})

    @router.get("/api/admin/analytics/sales")
    def api_admin_sales_analytics():
        try:
            days = int(request.args.get("days", 7))
        except (TypeError, ValueError):
            return api_error("days must be an integer", "INVALID_REQUEST", 400)
        days = max(1, min(days, 90))
        sales = database.get_sales_analytics(days)
        time_distribution = database.get_sales_time_distribution(days)
        ranking = database.get_product_ranking(10, days)
        products = database.list_admin_products(include_inactive=False)
        stock_by_id = {item["id"]: item for item in products}
        summary = {
            "sales_cents": sum((row["sales_cents"] for row in sales)),
            "sales_display": database_format_money(
                sum((row["sales_cents"] for row in sales))
            ),
            "order_count": sum((row["order_count"] for row in sales)),
            "item_count": sum((row["item_count"] for row in sales)),
        }
        insights = []
        if summary["order_count"]:
            top = ranking[0] if ranking else None
            if top:
                insights.append(
                    {
                        "level": "positive",
                        "title": f"{top['name']}是当前区间销量最高商品",
                        "detail": f"售出 {top['quantity']} 件，销售额 {top['sales_display']}。",
                    }
                )
            low_stock_ranked = [
                stock_by_id[item["product_id"]]
                for item in ranking
                if item["product_id"] in stock_by_id
                and stock_by_id[item["product_id"]]["stock_quantity"]
                <= stock_by_id[item["product_id"]]["stock_warning"]
            ]
            if low_stock_ranked:
                names = "、".join((item["name"] for item in low_stock_ranked[:3]))
                insights.append(
                    {
                        "level": "warning",
                        "title": "热销商品中存在库存预警",
                        "detail": f"{names}已触及库存预警线，建议先查看库存流水。",
                    }
                )
            else:
                insights.append(
                    {
                        "level": "info",
                        "title": "当前热销商品库存正常",
                        "detail": "所选区间的销量排行商品暂未触及库存预警线。",
                    }
                )
            peak_band = max(
                time_distribution, key=lambda item: item["sales_cents"], default=None
            )
            if peak_band and peak_band["sales_cents"] > 0:
                insights.append(
                    {
                        "level": "positive",
                        "title": f"成交高峰集中在 {peak_band['label']}",
                        "detail": f"该时段销售额 {peak_band['sales_display']}，共 {peak_band['order_count']} 笔订单。",
                    }
                )
        else:
            insights.append(
                {
                    "level": "info",
                    "title": "所选区间暂无已支付订单",
                    "detail": "暂时没有足够成交数据形成商品经营判断。",
                }
            )
        return jsonify(
            {
                "days": days,
                "sales": sales,
                "summary": summary,
                "ranking": ranking,
                "insights": insights,
                "scope": "仅统计已支付订单",
                "time_distribution": time_distribution,
                "period": {
                    "start": (
                        datetime.now().date() - timedelta(days=days - 1)
                    ).isoformat(),
                    "end": datetime.now().date().isoformat(),
                    "days": days,
                },
                "generated_at": datetime.now().isoformat(timespec="seconds"),
            }
        )

    @router.get("/api/admin/analytics/ranking")
    def api_admin_product_ranking():
        try:
            limit = int(request.args.get("limit", 10))
            days = int(request.args.get("days", 7))
        except (TypeError, ValueError):
            return api_error("分析参数必须是整数", "INVALID_REQUEST", 400)
        days = max(1, min(days, 90))
        return jsonify(
            {"days": days, "ranking": database.get_product_ranking(limit, days)}
        )

    @router.get("/api/admin/ai/brief")
    def api_admin_ai_brief():
        context = build_merchant_ai_context(database, runtime)
        source = "deepseek"
        fallback_reason = None
        try:
            analysis = get_deepseek_service().analyze_merchant(
                "生成今日经营简报，重点说明销售表现、库存风险和可执行建议。", context
            )
        except DeepSeekConfigurationError:
            source = "local"
            fallback_reason = "DeepSeek 未配置，已使用本地经营分析"
            analysis = build_local_merchant_analysis("生成今日经营简报", context)
        except DeepSeekRequestError:
            source = "local"
            fallback_reason = "DeepSeek 暂时不可用，已使用本地经营分析"
            analysis = build_local_merchant_analysis("生成今日经营简报", context)
        return jsonify(
            {
                "analysis": analysis,
                "source": source,
                "readonly": True,
                "fallback_reason": fallback_reason,
                "generated_at": context["generated_at"],
            }
        )

    @router.post("/api/admin/ai/query")
    def api_admin_ai_query():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return api_error("request body must be an object", "INVALID_REQUEST", 400)
        text = payload.get("text")
        if not isinstance(text, str) or not text.strip():
            return api_error("经营问题不能为空", "INVALID_REQUEST", 400)
        text = text.strip()
        if len(text) > 500:
            return api_error("经营问题不能超过500个字符", "INVALID_REQUEST", 400)
        context = build_merchant_ai_context(database, runtime)
        source = "deepseek"
        fallback_reason = None
        try:
            analysis = get_deepseek_service().analyze_merchant(text, context)
        except DeepSeekConfigurationError:
            source = "local"
            fallback_reason = "DeepSeek 未配置，已使用本地经营分析"
            analysis = build_local_merchant_analysis(text, context)
        except DeepSeekRequestError:
            source = "local"
            fallback_reason = "DeepSeek 暂时不可用，已使用本地经营分析"
            analysis = build_local_merchant_analysis(text, context)
        return jsonify(
            {
                "analysis": analysis,
                "source": source,
                "readonly": True,
                "fallback_reason": fallback_reason,
                "generated_at": context["generated_at"],
            }
        )

    @router.post("/api/admin/device/bind")
    def api_bind_device_user():
        payload = request.get_json(silent=True)
        user_id = payload.get("user_id") if isinstance(payload, dict) else None
        if type(user_id) is not int or not database.get_user(user_id):
            return api_error("请指定有效用户", "INVALID_USER", 400)
        with runtime.lock:
            runtime._active_user_id = user_id
            runtime._device_bound = True
            runtime._device_owner_session = None
        return jsonify({"bound_user_id": user_id})

    @router.get("/api/admin/device")
    def api_admin_device():
        state = runtime.get_state()
        payload = build_admin_device_monitor(state["device"], get_video_status())
        payload["message"] = state["message"]
        return apply_no_cache(jsonify(payload))

    main_app.include_router(router)
