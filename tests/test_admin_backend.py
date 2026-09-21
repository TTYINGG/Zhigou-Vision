import app as app_module
from app import build_admin_device_monitor
from tests.authenticated_app import create_app
from database import Database
from deepseek_service import DeepSeekService
from pathlib import Path


ROOT = Path(__file__).parents[1]


def test_admin_product_editor_uses_yuan_and_converts_to_cents():
    template = (ROOT / "templates" / "admin.html").read_text(encoding="utf-8")
    source = (ROOT / "static" / "admin.js").read_text(encoding="utf-8")

    assert "售价（元）" in template
    assert "售价（分）" not in template
    assert 'step="0.01"' in template
    assert 'inputmode="decimal"' in template
    assert "centsToYuanInput" in source
    assert "yuanToCents" in source
    assert 'price_cents: yuanToCents($("field-price").value)' in source
    assert "最多保留两位小数" in source


def test_admin_overview_exposes_action_center_with_existing_business_data(tmp_path):
    app = create_app(tmp_path / "overview-actions.db", start_serial=False)
    app.config.update(TESTING=True)
    body = app.test_client().get("/api/admin/overview").get_json()
    assert isinstance(body["actions"], list)
    assert body["overview_meta"]["scope"] == "今日已支付订单"
    assert body["overview_meta"]["date"] == body["overview"]["date"]
    assert body["overview_meta"]["data_sources"]
    assert "active_member_count" in body["overview"]
    assert "points_issued_today" in body["overview"]
    assert any(action["key"] == "device_offline" for action in body["actions"])

    template = (ROOT / "templates" / "admin.html").read_text(encoding="utf-8")
    source = (ROOT / "static" / "admin.js").read_text(encoding="utf-8")
    styles = (ROOT / "static" / "admin.css").read_text(encoding="utf-8")
    for text in ("待处理事项", "overview-actions", "overview-action-count", "action-row", "data-go"):
        assert text in template or text in source or text in styles
    assert "仅统计已支付订单" in template
    assert "analytics-period-note" in source
    assert "overview-data-sources" in template
    assert "分析依据" in source
    assert 'const go = event.target.closest("[data-go]")' in source


def test_sales_analytics_exposes_real_data_to_action_insights(tmp_path):
    db_path = tmp_path / "analytics-insights.db"
    db = Database(db_path)
    db.initialize()
    db.sync_cart_snapshot({"apple": 1})
    order = db.checkout("insight-order")
    db.pay_order(order["order_number"], "wechat_demo")

    app = create_app(db_path, start_serial=False)
    app.config.update(TESTING=True)
    response = app.test_client().get("/api/admin/analytics/sales?days=7")

    assert response.status_code == 200
    body = response.get_json()
    assert body["scope"] == "仅统计已支付订单"
    assert body["period"]["days"] == 7
    assert body["period"]["start"] <= body["period"]["end"]
    assert body["generated_at"]
    assert body["ranking"][0]["name"] == "苹果"
    assert body["insights"]
    assert "苹果" in body["insights"][0]["title"]


def test_sales_analytics_exposes_real_time_distribution(tmp_path):
    db = Database(tmp_path / "time-distribution.db")
    db.initialize()

    db.sync_cart_snapshot({"apple": 1})
    first = db.checkout("time-first")
    db.pay_order(first["order_number"], "wechat_demo")
    db.sync_cart_snapshot({"banana": 2})
    second = db.checkout("time-second")
    db.pay_order(second["order_number"], "alipay_demo")

    distribution = db.get_sales_time_distribution(7)
    assert len(distribution) == 6
    assert sum(item["order_count"] for item in distribution) == 2
    assert sum(item["item_count"] for item in distribution) == 3
    assert sum(item["sales_cents"] for item in distribution) == (
        first["total_cents"] + second["total_cents"]
    )
    assert all(
        {"label", "sales_display", "order_count", "item_count"} <= item.keys()
        for item in distribution
    )

    app = create_app(tmp_path / "time-distribution.db", start_serial=False)
    response = app.test_client().get("/api/admin/analytics/sales?days=7")
    body = response.get_json()
    assert response.status_code == 200
    assert body["time_distribution"] == distribution


def test_admin_member_table_exposes_account_status_and_management_actions():
    template = (ROOT / "templates" / "admin.html").read_text(encoding="utf-8")
    source = (ROOT / "static" / "admin.js").read_text(encoding="utf-8")

    assert "data-page=\"users\"" in template
    assert "用户与权限" in template
    assert "user.username" in source
    assert "停用账号" in source
    assert "恢复账号" in source
    assert '"deactivate"' in source
    assert '"activate"' in source
    assert "window.confirm" in source


def test_admin_user_detail_includes_points_history_and_profile_sections(tmp_path):
    app = create_app(tmp_path / "user-detail.db", start_serial=False)
    app.config.update(TESTING=True)
    response = app.test_client().get("/api/admin/users/1")

    assert response.status_code == 200
    body = response.get_json()
    assert body["user"]["id"] == 1
    assert isinstance(body["orders"], list)
    assert isinstance(body["redemptions"], list)
    assert isinstance(body["points_ledger"], list)

    template = (ROOT / "templates" / "admin.html").read_text(encoding="utf-8")
    source = (ROOT / "static" / "admin.js").read_text(encoding="utf-8")
    styles = (ROOT / "static" / "admin.css").read_text(encoding="utf-8")
    assert 'id="user-detail-dialog"' in template
    assert 'class="user-detail-dialog"' in template
    assert "data-user-detail" in source
    assert "积分流水" in source
    assert "user-detail-shell" in styles
    assert ".user-detail-dialog" in styles
    assert "width:min(860px,calc(100vw - 32px))" in styles
    assert "max-height:calc(100vh - 32px)" in styles
    assert "grid-template-columns:1fr" in styles


def test_admin_product_editor_close_controls_do_not_submit_form():
    template = (ROOT / "templates" / "admin.html").read_text(encoding="utf-8")
    source = (ROOT / "static" / "admin.js").read_text(encoding="utf-8")

    assert template.count('type="button"') >= 2
    assert template.count("data-close-product-dialog") == 2
    assert 'type="submit" id="save-product-button"' in template
    assert "function closeProductDialog()" in source
    assert 'document.querySelectorAll("[data-close-product-dialog]")' in source
    assert 'node.addEventListener("click", closeProductDialog)' in source


def test_admin_exposes_visual_products_only():
    template = (ROOT / "templates" / "admin.html").read_text(encoding="utf-8")
    source = (ROOT / "static" / "admin.js").read_text(encoding="utf-8")

    assert '<option value="vision">视觉识别</option>' in template
    assert '<option value="qr">' not in template
    assert 'item.recognition_mode === "vision"' in source
    assert "二维码" not in source


def test_admin_product_and_inventory_api(tmp_path):
    app = create_app(tmp_path / "admin.db", start_serial=False)
    app.config.update(TESTING=True)
    client = app.test_client()

    created = client.post(
        "/api/admin/products",
        json={
            "sku": "TEST-001",
            "recognition_label": "test item",
            "recognition_mode": "vision",
            "name": "测试商品",
            "price_cents": 123,
            "stock_quantity": 0,
            "stock_warning": 2,
        },
    )
    assert created.status_code == 201
    product = created.get_json()["product"]
    product_id = product["id"]
    assert product["stock_quantity"] == 0
    assert product["stock_status"] == "low"

    adjusted = client.post(
        f"/api/admin/inventory/{product_id}/adjust",
        json={"change_quantity": 5, "reason": "首批入库"},
    )
    assert adjusted.status_code == 200
    assert adjusted.get_json()["product"]["stock_quantity"] == 5

    listed = client.get("/api/admin/products").get_json()["products"]
    assert next(item for item in listed if item["id"] == product_id)["name"] == "测试商品"
    logs = client.get("/api/admin/inventory/logs").get_json()["logs"]
    assert logs[0]["change_quantity"] == 5

    disabled = client.post(f"/api/admin/products/{product_id}/disable")
    assert disabled.status_code == 200
    assert disabled.get_json()["product"]["active"] is False


def test_admin_gift_management_and_stock_controls(tmp_path):
    app = create_app(tmp_path / "gift-admin.db", start_serial=False)
    app.config.update(TESTING=True)
    client = app.test_client()

    created = client.post(
        "/api/admin/gifts",
        json={
            "gift_code": "gift-test",
            "name": "测试礼品",
            "description": "用于后台管理测试",
            "points_cost": 25,
            "stock_quantity": 4,
        },
    )
    assert created.status_code == 201
    gift = created.get_json()["gift"]
    gift_id = gift["id"]
    assert gift["stock_quantity"] == 4

    adjusted = client.post(
        f"/api/admin/gifts/{gift_id}/stock",
        json={"change_quantity": 3},
    )
    assert adjusted.status_code == 200
    assert adjusted.get_json()["gift"]["stock_quantity"] == 7

    updated = client.put(
        f"/api/admin/gifts/{gift_id}",
        json={"name": "测试礼品（更新）", "points_cost": 30},
    )
    assert updated.status_code == 200
    assert updated.get_json()["gift"]["name"] == "测试礼品（更新）"

    disabled = client.post(f"/api/admin/gifts/{gift_id}/disable")
    assert disabled.status_code == 200
    assert disabled.get_json()["gift"]["active"] is False
    enabled = client.post(f"/api/admin/gifts/{gift_id}/enable")
    assert enabled.status_code == 200
    assert enabled.get_json()["gift"]["active"] is True

    logs = client.get("/api/admin/inventory/logs").get_json()["logs"]
    gift_logs = [item for item in logs if item.get("item_type") == "gift" and item["gift_id"] == gift_id]
    assert gift_logs[0]["source"] == "manual_in"
    assert gift_logs[0]["change_quantity"] == 3


def test_new_product_initial_stock_is_recorded_and_inventory_logs_can_filter(tmp_path):
    app = create_app(tmp_path / "inventory-filter.db", start_serial=False)
    app.config.update(TESTING=True)
    client = app.test_client()

    created = client.post(
        "/api/admin/products",
        json={
            "sku": "FLOW-001",
            "recognition_label": "flow item",
            "recognition_mode": "vision",
            "name": "流水测试商品",
            "price_cents": 990,
            "stock_quantity": 12,
            "stock_warning": 3,
        },
    ).get_json()["product"]
    client.post(
        f"/api/admin/inventory/{created['id']}/adjust",
        json={"change_quantity": -2, "reason": "盘点出库"},
    )

    initial = client.get(
        f"/api/admin/inventory/logs?product_id={created['id']}&source=initial"
    ).get_json()["logs"]
    manual_out = client.get(
        f"/api/admin/inventory/logs?product_id={created['id']}&source=manual_out"
    ).get_json()["logs"]

    assert initial == [
        {
            "id": initial[0]["id"],
            "product_id": created["id"],
            "name": "流水测试商品",
            "change_quantity": 12,
            "stock_after": 12,
            "reason": "新建商品初始库存",
            "source": "initial",
            "source_display": "初始库存",
            "reference_id": "FLOW-001",
            "created_at": initial[0]["created_at"],
        }
    ]
    assert len(manual_out) == 1
    assert manual_out[0]["change_quantity"] == -2
    assert manual_out[0]["stock_after"] == 10
    assert manual_out[0]["source_display"] == "手动出库"


def test_sales_analytics_and_ranking_use_the_same_selected_period(tmp_path):
    db_path = tmp_path / "period-analytics.db"
    db = Database(db_path)
    db.initialize()

    db.sync_cart_snapshot({"apple": 2})
    recent = db.checkout("period-recent")
    db.pay_order(recent["order_number"], "wechat_demo")

    db.sync_cart_snapshot({"banana": 3})
    older = db.checkout("period-older")
    db.pay_order(older["order_number"], "alipay_demo")
    with db._connect() as connection:
        connection.execute(
            "UPDATE orders SET created_at = datetime('now', '-10 days'), "
            "paid_at = datetime('now', '-10 days') WHERE order_number = ?",
            (older["order_number"],),
        )

    app = create_app(db_path, start_serial=False)
    app.config.update(TESTING=True)
    client = app.test_client()

    seven_sales = client.get("/api/admin/analytics/sales?days=7").get_json()
    seven_ranking = client.get("/api/admin/analytics/ranking?days=7").get_json()
    thirty_sales = client.get("/api/admin/analytics/sales?days=30").get_json()
    thirty_ranking = client.get("/api/admin/analytics/ranking?days=30").get_json()

    assert len(seven_sales["sales"]) == 7
    assert seven_sales["summary"]["order_count"] == 1
    assert seven_sales["summary"]["item_count"] == 2
    assert [item["name"] for item in seven_ranking["ranking"]] == ["苹果"]
    assert len(thirty_sales["sales"]) == 30
    assert thirty_sales["summary"]["order_count"] == 2
    assert thirty_sales["summary"]["item_count"] == 5
    assert {item["name"] for item in thirty_ranking["ranking"]} == {"苹果", "香蕉"}


def test_paid_order_inventory_log_references_order_number(tmp_path):
    db = Database(tmp_path / "sale-reference.db")
    db.initialize()
    apple = db.get_product_by_label("apple")
    db.sync_cart_snapshot({"apple": 1})
    order = db.checkout("sale-reference")
    db.pay_order(order["order_number"], "wechat_demo")

    logs = db.list_inventory_logs(10, apple["id"], "sale")

    assert len(logs) == 1
    assert logs[0]["source"] == "sale"
    assert logs[0]["source_display"] == "销售出库"
    assert logs[0]["reference_id"] == order["order_number"]


def test_paid_order_deducts_stock_and_records_log(tmp_path):
    db_path = tmp_path / "payment-stock.db"
    db = Database(db_path)
    db.initialize()
    apple = db.get_product_by_label("apple")
    db.adjust_stock(apple["id"], -95, "准备测试库存")
    db.sync_cart_snapshot({"apple": 2})
    order = db.checkout("stock-order-001")

    paid = db.pay_order(order["order_number"], "wechat_demo")
    assert paid["payment_status"] == "paid"
    admin_apple = next(item for item in db.list_admin_products() if item["id"] == apple["id"])
    assert admin_apple["stock_quantity"] == 3
    assert db.list_inventory_logs(1)[0]["reason"] == "销售出库"


def test_insufficient_stock_rejects_payment_without_marking_paid(tmp_path):
    db_path = tmp_path / "payment-conflict.db"
    db = Database(db_path)
    db.initialize()
    apple = db.get_product_by_label("apple")
    db.adjust_stock(apple["id"], -100, "清空测试库存")
    db.sync_cart_snapshot({"apple": 1})
    order = db.checkout("stock-order-002")

    try:
        db.pay_order(order["order_number"], "alipay_demo")
    except ValueError as exc:
        assert "库存不足" in str(exc)
    else:
        raise AssertionError("payment should be rejected when stock is insufficient")

    assert db.get_order(order["order_number"])["payment_status"] == "pending"


def test_admin_merchant_ai_brief_returns_structured_readonly_analysis(tmp_path, monkeypatch):
    app = create_app(tmp_path / "merchant-brief.db", start_serial=False)
    app.config.update(TESTING=True)
    monkeypatch.setattr(
        app_module,
        "get_deepseek_service",
        lambda: DeepSeekService(api_key=""),
    )

    response = app.test_client().get("/api/admin/ai/brief")

    assert response.status_code == 200
    body = response.get_json()
    assert body["source"] == "local"
    assert body["readonly"] is True
    assert body["analysis"]["headline"]
    assert isinstance(body["analysis"]["findings"], list)
    assert isinstance(body["analysis"]["recommendations"], list)
    assert isinstance(body["analysis"]["evidence"], list)


def test_admin_merchant_ai_query_validates_input_and_falls_back_locally(tmp_path, monkeypatch):
    app = create_app(tmp_path / "merchant-query.db", start_serial=False)
    app.config.update(TESTING=True)
    client = app.test_client()
    monkeypatch.setattr(
        app_module,
        "get_deepseek_service",
        lambda: DeepSeekService(api_key=""),
    )

    empty = client.post("/api/admin/ai/query", json={"text": "  "})
    response = client.post("/api/admin/ai/query", json={"text": "给我今日经营简报"})

    assert empty.status_code == 400
    assert response.status_code == 200
    body = response.get_json()
    assert body["source"] == "local"
    assert body["readonly"] is True
    assert "DeepSeek 未配置" in body["fallback_reason"]
    assert body["analysis"]["reply"]


def test_admin_merchant_ai_identity_question_does_not_return_sales_brief(tmp_path, monkeypatch):
    app = create_app(tmp_path / "merchant-identity.db", start_serial=False)
    app.config.update(TESTING=True)
    monkeypatch.setattr(
        app_module,
        "get_deepseek_service",
        lambda: DeepSeekService(api_key=""),
    )

    response = app.test_client().post(
        "/api/admin/ai/query",
        json={"text": "你是什么模型"},
    )

    assert response.status_code == 200
    body = response.get_json()
    assert body["source"] == "local"
    assert body["analysis"]["response_type"] == "assistant_info"
    assert "deepseek-chat" in body["analysis"]["reply"]
    assert "销售额" not in body["analysis"]["reply"]
    assert body["analysis"]["findings"] == []
    assert body["analysis"]["recommendations"] == []


def test_admin_template_exposes_vivid_merchant_assistant_module():
    template = (ROOT / "templates" / "admin.html").read_text(encoding="utf-8")
    source = (ROOT / "static" / "admin.js").read_text(encoding="utf-8")

    assert 'data-module="assistant"' in template
    assert 'data-page="assistant"' in template
    assert "小智经营顾问" in template
    assert "/static/images/deepseek-mark.svg" in template
    assert "/static/images/deepseek-wordmark.svg" in template
    assert "/static/images/smart-cart-device.png" not in template
    assert 'id="merchant-ai-form"' in template
    assert 'id="ai-thinking-bars"' in template
    assert template.count("data-ai-prompt=") == 6
    assert "/api/admin/ai/brief" in source
    assert "/api/admin/ai/query" in source
    assert "renderMerchantAnalysis" in source
    assert "setMerchantAiBusy" in source


def test_admin_inventory_and_analytics_expose_normal_merchant_controls():
    template = (ROOT / "templates" / "admin.html").read_text(encoding="utf-8")
    source = (ROOT / "static" / "admin.js").read_text(encoding="utf-8")

    for text in (
        'id="inventory-product-filter"',
        'id="inventory-source-filter"',
        'data-days="1"',
        'data-days="7"',
        'data-days="30"',
        'id="analytics-sales-total"',
        "区间商品排行",
        "analytics-time-chart",
    ):
        assert text in template
    assert "近 90 天" not in template
    assert "ALL-TIME RANKING" not in template
    assert "product_id" in source
    assert "source" in source
    assert "analyticsDays" in source
    assert "analytics/ranking?days=" in source
    assert "time_distribution" in source
    assert "renderTimeDistribution" in source


def test_admin_device_monitor_reports_terminal_performance_and_no_false_alerts():
    result = build_admin_device_monitor(
        {
            "connected": True,
            "responsive": True,
            "port": "COM3",
            "wifi_connected": True,
            "wifi_ip": "192.168.2.88",
            "camera_enabled": True,
            "inference_ok": True,
            "uptime_ms": 3_723_000,
            "last_heartbeat_at": "2026-08-23T16:00:00",
            "video_metrics": {
                "active_fps": 10,
                "target_fps": 11,
                "inference_ms": 21,
            },
        },
        {"connected": True, "target_fps": 11},
    )

    assert result["terminal"] == {
        "device_id": "K230-001",
        "model": "Kendryte K230 / CanMV",
        "online": True,
        "port": "COM3",
        "wifi_ip": "192.168.2.88",
    }
    assert result["performance"]["active_fps"] == 10
    assert result["performance"]["inference_ms"] == 21
    assert result["performance"]["uptime_ms"] == 3_723_000
    assert result["controls"]["target_fps_values"] == [10, 11, 12, 15, 20]
    assert result["alert_count"] == 0


def test_admin_device_monitor_generates_current_alerts_without_history_storage():
    result = build_admin_device_monitor(
        {
            "connected": True,
            "responsive": True,
            "wifi_connected": False,
            "camera_enabled": False,
            "inference_ok": False,
            "video_metrics": {"active_fps": 6, "inference_ms": 95},
        },
        {"connected": False, "target_fps": 11},
    )

    codes = {alert["code"] for alert in result["alerts"]}
    assert codes == {
        "WIFI_DISCONNECTED",
        "CAMERA_UNAVAILABLE",
        "INFERENCE_UNAVAILABLE",
        "LOW_FPS",
        "HIGH_INFERENCE_LATENCY",
    }
    assert result["alert_count"] == 5

    offline = build_admin_device_monitor(
        {"connected": True, "responsive": False},
        {"connected": False},
    )
    assert [alert["code"] for alert in offline["alerts"]] == ["DEVICE_OFFLINE"]


def test_admin_device_page_uses_existing_monitoring_and_video_control_interfaces(tmp_path):
    app = create_app(tmp_path / "device-monitor.db", start_serial=False)
    app.config.update(TESTING=True)
    response = app.test_client().get("/api/admin/device")
    template = (ROOT / "templates" / "admin.html").read_text(encoding="utf-8")
    source = (ROOT / "static" / "admin.js").read_text(encoding="utf-8")

    assert response.status_code == 200
    body = response.get_json()
    assert body["terminal"]["device_id"] == "K230-001"
    assert body["terminal"]["online"] is False
    assert body["alerts"][0]["code"] == "DEVICE_OFFLINE"
    for text in ("终端身份、运行状态、性能与异常实时监测", "device-page-status"):
        assert text in template
    for text in (
        "终端信息",
        "运行状态",
        "性能监控",
        "当前异常",
        "formatUptime",
        "/api/admin/device",
        "/api/video/control",
        'command: "TARGET_FPS"',
        "updateDeviceAutoRefresh",
    ):
        assert text in source
    assert "有效商品匹配率" not in template + source
    assert "未匹配标签" not in template + source
