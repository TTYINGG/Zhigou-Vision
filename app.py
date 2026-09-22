import atexit
from collections import deque
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import re
import secrets
import threading
import time
from urllib.parse import urlparse

from flask import Flask, Response, jsonify, render_template, request, send_from_directory, g, has_request_context, redirect
from access_control import allowed_roles, staff_page
from shopping_guide import build_shopping_plan
from knowledge_base import initialize_knowledge, list_documents, save_document, delete_document
from store_map import build_store_map, initialize_layout_store, get_saved_layout, save_layout, LayoutConflict
import serial
from serial.tools import list_ports
from werkzeug.exceptions import HTTPException

from camera_frames import (
    CAMERA_HEADER_PREFIX,
    CameraFrameError,
    CameraFrameStore,
    parse_camera_frame_line,
    parse_camera_header,
    validate_camera_frame,
)
from database import (
    AccountDisabledError,
    DEFAULT_USER_ID,
    Database,
    InvalidCredentialsError,
    PAYMENT_METHODS,
    format_money as database_format_money,
)
from deepseek_service import (
    DeepSeekConfigurationError,
    DeepSeekRequestError,
    DeepSeekService,
)
# Legacy QR messages remain readable so existing databases and old clients do
# not break. The current K230 firmware emits visual scan_event messages only.
from qr_codes import RecentQrEvents, parse_qr_payload
from voice import (
    format_cart_summary,
    format_device_summary,
    format_order_summary,
    format_total_summary,
    normalize_voice_text,
    resolve_voice_intent,
)
from voice_services import (
    BaiduVoiceService,
    VoiceServiceConfigurationError,
    VoiceServiceRequestError,
)
from wifi_video import WiFiVideoReceiver


_serial_reader_lock = threading.Lock()
_active_serial_reader = None
APP_BUILD_ID = "smart-cart-wechat-wifi-event-v1"
VIDEO_CONTROL_COMMANDS = {"START", "STOP", "TARGET_FPS"}
VIDEO_TARGET_FPS_VALUES = {10, 11, 12, 15, 20}
DEVICE_LOW_FPS_THRESHOLD = 8
DEVICE_HIGH_INFERENCE_MS_THRESHOLD = 80
VIDEO_STREAM_BOUNDARY = "frame"
VIDEO_STREAM_WAIT_TIMEOUT_SECONDS = 1.0
VOICE_MAX_AUDIO_BYTES = 2 * 1024 * 1024
VOICE_AUDIO_FORMATS = {"wav", "pcm", "amr", "m4a", "mp3"}
CHECKOUT_TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
RANKED_ITEM_REQUESTS = {
    "max": ("最贵", "价格最高", "最高价"),
    "min": ("最便宜", "价格最低", "最低价"),
}
RANKED_ITEM_MUTATION_VERBS = ("删除", "移除", "删掉", "去掉", "减少", "减掉")
USER_QUERY_HELP_TEXT = "我可以帮你查询商品价格、管理购物车、查看订单和办理结算。请换一种说法试试。"
USER_OUT_OF_SCOPE_KEYWORDS = (
    "库存",
    "销量",
    "销售",
    "销售额",
    "销售分析",
    "经营",
    "补货",
    "热销",
    "滞销",
    "利润",
    "营业额",
    "库存预警",
    "卖了",
    "卖得",
)
ITEM_PRICE_KEYWORDS = ("多少钱", "多钱", "价格", "单价", "售价")
USER_ACTION_KEYWORDS = ("清空", "删除", "移除", "删掉", "去掉", "减少", "结算", "下单", "支付", "付款")
USER_NEGATION_KEYWORDS = ("不", "别", "勿", "不能", "不要", "没必要", "取消")

_voice_service_lock = threading.Lock()
_voice_service = None
_deepseek_service_lock = threading.Lock()
_deepseek_service = None


def _item_unit_price_cents(item):
    """Return a numeric unit price for deterministic ranked-item commands."""
    value = item.get("unit_price_cents")
    if isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        pass

    display = str(item.get("unit_price_display") or "")
    match = re.search(r"-?\d+(?:[.,]\d+)?", display.replace(",", ""))
    if not match:
        return None
    try:
        return int(round(float(match.group()) * 100))
    except ValueError:
        return None


def _resolve_ranked_target_label(text, cart_items):
    """Resolve "most/least expensive" to exactly one current cart item."""
    normalized = normalize_voice_text(text)
    ranking = None
    for mode, markers in RANKED_ITEM_REQUESTS.items():
        if any(marker in normalized for marker in markers):
            ranking = mode
            break
    if ranking is None:
        return None

    candidates = [
        (item, _item_unit_price_cents(item))
        for item in cart_items
        if int(item.get("quantity", 0) or 0) > 0
    ]
    candidates = [entry for entry in candidates if entry[1] is not None]
    if not candidates:
        return None

    selected = (max if ranking == "max" else min)(
        candidates,
        key=lambda entry: entry[1],
    )
    return selected[0].get("recognition_label") or selected[0].get("name")


def _is_ranked_item_mutation(text):
    normalized = normalize_voice_text(text)
    return any(
        marker in normalized
        for markers in RANKED_ITEM_REQUESTS.values()
        for marker in markers
    ) and any(verb in normalized for verb in RANKED_ITEM_MUTATION_VERBS)


def _ranked_item_query(text, cart_items):
    """Answer a price-ranking question without allowing it to mutate the cart."""
    if _is_ranked_item_mutation(text):
        return None

    normalized = normalize_voice_text(text)
    ranking = None
    for mode, markers in RANKED_ITEM_REQUESTS.items():
        if any(marker in normalized for marker in markers):
            ranking = mode
            break
    if ranking is None:
        return None

    candidates = [
        (item, _item_unit_price_cents(item))
        for item in cart_items
        if int(item.get("quantity", 0) or 0) > 0
    ]
    candidates = [entry for entry in candidates if entry[1] is not None]
    if not candidates:
        return "当前购物车为空，暂时没有可比较的商品。"

    selected, price_cents = (max if ranking == "max" else min)(
        candidates,
        key=lambda entry: entry[1],
    )
    return (
        f"当前最{'贵' if ranking == 'max' else '便宜'}的商品是{selected['name']}，"
        f"单价{database_format_money(price_cents)}。"
    )


def _is_user_out_of_scope_query(text):
    normalized = normalize_voice_text(text)
    return any(keyword in normalized for keyword in USER_OUT_OF_SCOPE_KEYWORDS)


def _is_item_price_query(text):
    normalized = normalize_voice_text(text)
    return any(keyword in normalized for keyword in ITEM_PRICE_KEYWORDS)


def _match_named_product(text, products):
    normalized = normalize_voice_text(text).casefold()
    matches = []
    for product in products:
        terms = [product.get("name"), product.get("recognition_label")]
        for term in terms:
            term = normalize_voice_text(term).casefold()
            if term and term in normalized:
                matches.append((len(term), product))
                break
    if not matches:
        return None
    return max(matches, key=lambda entry: entry[0])[1]


def _named_item_price_query(text, cart_items, products):
    """Answer a named product price question from server-owned catalog data."""
    if not _is_item_price_query(text):
        return None
    normalized = normalize_voice_text(text)
    if _is_ranked_item_mutation(text) or any(
        keyword in normalized for keyword in USER_ACTION_KEYWORDS
    ):
        return None

    product = _match_named_product(text, cart_items)
    if product is not None and int(product.get("quantity", 0) or 0) > 0:
        return (
            f"{product['name']}单价{product.get('unit_price_display', '¥0.00')}，"
            f"当前购物车有{product['quantity']}件，小计{product.get('subtotal_display', '¥0.00')}。"
        )

    product = _match_named_product(text, products)
    if product is not None:
        return (
            f"{product['name']}单价{product.get('price_display', '¥0.00')}，"
            "当前不在购物车中。"
        )

    if normalize_voice_text(text) in {"多少钱", "多钱", "总价多少", "一共多少钱", "总共多少钱"}:
        return None
    return "请说出具体商品名称，例如“键盘多少钱”。"


def _should_skip_deepseek_for_unsafe_command(text):
    normalized = normalize_voice_text(text)
    if normalized in {
        "清空",
        "删除",
        "移除",
        "删掉",
        "结算",
        "下单",
        "支付",
        "付款",
    }:
        return True
    return any(keyword in normalized for keyword in USER_NEGATION_KEYWORDS) and any(
        keyword in normalized for keyword in USER_ACTION_KEYWORDS
    )


def get_voice_service():
    """Create the optional speech provider only when an audio request needs it."""
    global _voice_service

    with _voice_service_lock:
        if _voice_service is None:
            _voice_service = BaiduVoiceService.from_environment()
        return _voice_service


def get_deepseek_service():
    """Create the optional natural-language service only when it is needed."""
    global _deepseek_service

    with _deepseek_service_lock:
        if _deepseek_service is None:
            _deepseek_service = DeepSeekService.from_environment()
        return _deepseek_service


def build_merchant_ai_context(database, runtime):
    overview = database.get_admin_overview()
    sales = database.get_sales_analytics(7)
    time_distribution = database.get_sales_time_distribution(7)
    ranking = database.get_product_ranking(10)
    products = [
        product
        for product in database.list_admin_products(include_inactive=False)
        if product.get("recognition_mode") == "vision"
    ]
    ranked_ids = {item["product_id"] for item in ranking}
    slow_movers = [
        {
            "product_id": product["id"],
            "name": product["name"],
            "stock_quantity": product["stock_quantity"],
            "stock_warning": product["stock_warning"],
            "reason": "暂无已支付销售记录",
        }
        for product in products
        if product["id"] not in ranked_ids
    ][:8]
    orders = database.list_admin_orders(100)
    order_status = {
        "paid": sum(
            1
            for order in orders
            if order.get("payment_status") == "paid"
            and order.get("order_status") != "cancelled"
        ),
        "pending": sum(
            1
            for order in orders
            if order.get("payment_status") == "pending"
            and order.get("order_status") != "cancelled"
        ),
        "cancelled": sum(1 for order in orders if order.get("order_status") == "cancelled"),
    }
    sales_total_cents = sum(day["sales_cents"] for day in sales)
    sales_total_items = sum(day["item_count"] for day in sales)
    device = runtime.get_state().get("device", {})
    metrics = device.get("video_metrics", {}) or {}
    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "period": "最近7天及今日实时数据",
        "today": overview,
        "last_7_days": {
            "sales_cents": sales_total_cents,
            "sales_display": database_format_money(sales_total_cents),
            "item_count": sales_total_items,
            "daily_sales": sales,
            "time_distribution": time_distribution,
        },
        "ranking": ranking,
        "slow_movers": slow_movers,
        "inventory": [
            {
                "product_id": product["id"],
                "name": product["name"],
                "stock_quantity": product["stock_quantity"],
                "stock_warning": product["stock_warning"],
                "low_stock": product["stock_quantity"] <= product["stock_warning"],
            }
            for product in products
        ],
        "order_status": order_status,
        "device": {
            "connected": bool(device.get("connected")),
            "responsive": bool(device.get("responsive")),
            "inference_ok": bool(device.get("inference_ok")),
            "port": device.get("port"),
            "active_fps": metrics.get("active_fps", 0),
            "inference_ms": metrics.get("inference_ms", 0),
            "last_heartbeat_at": device.get("last_heartbeat_at"),
        },
    }


def build_local_merchant_analysis(text, context):
    query = str(text or "").strip()
    normalized_query = re.sub(r"[\s，。！？、,.!?]", "", query.lower())
    assistant_info_markers = (
        "你是谁",
        "什么模型",
        "哪个模型",
        "你的模型",
        "模型版本",
        "你能做什么",
        "有什么功能",
        "数据来源",
        "怎么使用",
    )
    if any(marker in normalized_query for marker in assistant_info_markers):
        return {
            "response_type": "assistant_info",
            "headline": "关于小智经营顾问",
            "reply": (
                "我是商家后台中的小智经营顾问。配置可用时，我通过 DeepSeek API 的 "
                "deepseek-chat 模型回答经营问题；当前页面只允许我读取系统汇总的订单、"
                "销售、库存和设备数据，不会直接修改业务数据。"
            ),
            "findings": [],
            "recommendations": [],
            "evidence": ["助手身份：小智经营顾问", "模型服务：DeepSeek API / deepseek-chat", "权限：只读分析"],
        }

    today = context["today"]
    last_7_days = context["last_7_days"]
    ranking = context["ranking"]
    time_distribution = last_7_days.get("time_distribution", [])
    low_stock = [item for item in context["inventory"] if item["low_stock"]]
    device = context["device"]
    findings = [
        f"今日已支付销售额{today['sales_display']}，共{today['order_count']}笔订单、{today['item_count']}件商品。",
        f"最近7天销售额{last_7_days['sales_display']}，售出{last_7_days['item_count']}件商品。",
    ]
    if ranking:
        top = ranking[0]
        findings.append(
            f"当前累计销量最高的是{top['name']}，已售{top['quantity']}件。"
        )
    else:
        findings.append("当前没有已支付订单，暂时无法判断热销商品。")
    peak_band = max(time_distribution, key=lambda item: item["sales_cents"], default=None)
    if peak_band and peak_band["sales_cents"] > 0:
        findings.append(
            f"最近7天成交额最高的时段是{peak_band['label']}，"
            f"销售额{peak_band['sales_display']}。"
        )
    findings.append(
        f"设备当前{'在线' if device['connected'] else '离线'}，"
        f"视觉识别{'正常' if device['inference_ok'] else '未就绪'}。"
    )

    recommendations = []
    for item in low_stock[:3]:
        target = max(item["stock_warning"] * 2, item["stock_quantity"] + 10)
        quantity = max(0, target - item["stock_quantity"])
        recommendations.append(
            f"{item['name']}库存{item['stock_quantity']}件，已触及预警线"
            f"{item['stock_warning']}件；可先补货{quantity}件至{target}件。"
        )
    if not recommendations:
        recommendations.append("当前没有商品触及库存预警线，建议继续观察近7天销量变化。")
    if context["slow_movers"]:
        names = "、".join(item["name"] for item in context["slow_movers"][:3])
        recommendations.append(
            f"{names}暂无已支付销售记录；数据量不足时应继续观察，不建议立即下架。"
        )

    headline = "库存需要关注" if low_stock else (
        "今日经营已有进展" if today["order_count"] else "今日暂未产生销售"
    )
    reply = (
        f"我已按“{query}”读取今日经营、近7天销售、库存和设备数据。"
        "以下结论来自系统实时记录；当前为只读模式，不会修改库存或商品。"
    )
    return {
        "response_type": "business_analysis",
        "headline": headline,
        "reply": reply,
        "findings": findings[:5],
        "recommendations": recommendations[:5],
        "evidence": [
            f"数据更新时间：{context['generated_at']}",
            "销售数据仅统计已支付订单",
            "补货数量按库存预警线生成，不是销量预测结果",
        ],
    }


def build_admin_device_monitor(device, video_status):
    device = dict(device or {})
    video_status = dict(video_status or {})
    metrics = dict(device.get("video_metrics") or {})
    online = bool(device.get("connected") and device.get("responsive"))
    active_fps = metrics.get("active_fps", 0) or 0
    inference_ms = metrics.get("inference_ms", 0) or 0
    target_fps = metrics.get("target_fps") or video_status.get("target_fps") or 11
    alerts = []

    def add_alert(code, level, title, detail):
        alerts.append({
            "code": code,
            "level": level,
            "title": title,
            "detail": detail,
        })

    if not online:
        add_alert("DEVICE_OFFLINE", "critical", "终端离线", "超过心跳响应时间，请检查 USB 串口连接。")
    else:
        if not device.get("wifi_connected"):
            add_alert("WIFI_DISCONNECTED", "warning", "WiFi 未连接", "实时画面可能不可用，请检查终端网络。")
        if not device.get("camera_enabled"):
            add_alert("CAMERA_UNAVAILABLE", "critical", "摄像头异常", "终端心跳报告摄像头未启用。")
        if not device.get("inference_ok"):
            add_alert("INFERENCE_UNAVAILABLE", "critical", "视觉推理异常", "终端心跳报告推理未就绪。")
        if active_fps and active_fps < DEVICE_LOW_FPS_THRESHOLD:
            add_alert(
                "LOW_FPS",
                "warning",
                "视频帧率偏低",
                f"当前 {active_fps} FPS，低于 {DEVICE_LOW_FPS_THRESHOLD} FPS 监测阈值。",
            )
        if inference_ms > DEVICE_HIGH_INFERENCE_MS_THRESHOLD:
            add_alert(
                "HIGH_INFERENCE_LATENCY",
                "warning",
                "推理耗时偏高",
                f"当前 {inference_ms} ms，高于 {DEVICE_HIGH_INFERENCE_MS_THRESHOLD} ms 监测阈值。",
            )

    return {
        "terminal": {
            "device_id": os.getenv("DEVICE_ID", "K230-001"),
            "model": "Kendryte K230 / CanMV",
            "online": online,
            "port": device.get("port"),
            "wifi_ip": device.get("wifi_ip"),
        },
        "device": device,
        "video": video_status,
        "performance": {
            "active_fps": active_fps,
            "target_fps": target_fps,
            "inference_ms": inference_ms,
            "uptime_ms": device.get("uptime_ms"),
            "last_heartbeat_at": device.get("last_heartbeat_at"),
        },
        "controls": {
            "target_fps_values": sorted(VIDEO_TARGET_FPS_VALUES),
            "video_connected": bool(video_status.get("connected")),
        },
        "alerts": alerts,
        "alert_count": len(alerts),
        "thresholds": {
            "low_fps": DEVICE_LOW_FPS_THRESHOLD,
            "high_inference_ms": DEVICE_HIGH_INFERENCE_MS_THRESHOLD,
        },
    }


def build_video_config(stream_url=None, stream_kind=None):
    config = {
        "enabled": False,
        "kind": None,
        "url": None,
        "fallback": "/api/camera/frame",
        "error": None,
    }
    stream_url = (stream_url or "").strip()
    stream_kind = (stream_kind or "").strip().lower()
    if not stream_url and not stream_kind:
        return config
    if stream_kind != "mjpeg":
        config["error"] = "VIDEO_STREAM_KIND must be 'mjpeg' for browser playback"
        return config

    parsed = urlparse(stream_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        config["error"] = "VIDEO_STREAM_URL must be an http or https URL"
        return config

    config.update(enabled=True, kind="mjpeg", url=stream_url)
    return config


def apply_no_cache(response):
    response.headers["Cache-Control"] = "no-store, max-age=0"
    return response


def parse_optional_uint32_arg(raw_value, field_name):
    if raw_value is None or raw_value == "":
        return None
    try:
        value = int(raw_value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} must be a non-negative integer") from exc
    if value < 0 or value > 0xFFFFFFFF:
        raise ValueError(f"{field_name} must be a non-negative integer")
    return value


def parse_snapshot_line(line):
    try:
        if isinstance(line, bytes):
            text = line.decode("utf-8")
        elif isinstance(line, str):
            text = line
        else:
            raise TypeError("line must be bytes or str")

        payload = json.loads(text)
        if not isinstance(payload, dict):
            raise TypeError("snapshot payload must be an object")
        if payload.get("type") != "snapshot":
            raise ValueError("snapshot payload type must be 'snapshot'")

        items = payload.get("items")
        if not isinstance(items, dict):
            raise TypeError("snapshot items must be an object")

        normalized_items = {}
        for label, quantity in items.items():
            if not isinstance(label, str) or not label:
                raise ValueError("product labels must be non-empty strings")
            if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 0:
                raise ValueError("product quantities must be non-negative integers")
            normalized_items[label] = quantity

        return normalized_items
    except (TypeError, ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid snapshot line: {exc}") from exc


def normalize_scan_event_payload(payload, require_type=False):
    if not isinstance(payload, dict):
        raise ValueError("scan event payload must be an object")
    if require_type and payload.get("type") != "scan_event":
        raise ValueError("scan event payload type must be 'scan_event'")

    label = payload.get("label")
    event_id = payload.get("event_id")
    confidence = payload.get("confidence")
    if not isinstance(label, str) or not label or len(label) > 80:
        raise ValueError("scan event label must be a non-empty string")
    if not isinstance(event_id, str) or not event_id or len(event_id) > 160:
        raise ValueError("scan event event_id must be a non-empty string")
    if confidence is not None:
        if (
            isinstance(confidence, bool)
            or not isinstance(confidence, (int, float))
            or not 0 <= confidence <= 1
        ):
            raise ValueError("scan event confidence must be between 0 and 1")
        confidence = float(confidence)

    return {
        "label": label,
        "event_id": event_id,
        "confidence": confidence,
    }


def parse_scan_event_line(line):
    try:
        text = line.decode("utf-8") if isinstance(line, bytes) else line
        payload = json.loads(text)
        return normalize_scan_event_payload(payload, require_type=True)
    except (TypeError, ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid scan event line: {exc}") from exc


def parse_heartbeat_line(line):
    try:
        if isinstance(line, bytes):
            text = line.decode("utf-8")
        elif isinstance(line, str):
            text = line
        else:
            raise TypeError("line must be bytes or str")

        payload = json.loads(text)
        if not isinstance(payload, dict):
            raise TypeError("heartbeat payload must be an object")
        if payload.get("type") != "heartbeat":
            raise ValueError("heartbeat payload type must be 'heartbeat'")

        uptime_ms = payload.get("uptime_ms")
        if isinstance(uptime_ms, bool) or not isinstance(uptime_ms, int) or uptime_ms < 0:
            raise ValueError("heartbeat uptime_ms must be a non-negative integer")

        result = {"uptime_ms": uptime_ms}
        for name in ("inference_ok", "camera_enabled", "qr_enabled"):
            value = payload.get(name)
            if not isinstance(value, bool):
                raise ValueError(f"heartbeat {name} must be boolean")
            result[name] = value

        if "wifi_connected" in payload:
            wifi_connected = payload.get("wifi_connected")
            if not isinstance(wifi_connected, bool):
                raise ValueError("heartbeat wifi_connected must be boolean")
            result["wifi_connected"] = wifi_connected

            wifi_ip = payload.get("wifi_ip")
            if wifi_ip is not None and not isinstance(wifi_ip, str):
                raise ValueError("heartbeat wifi_ip must be a string or null")
            result["wifi_ip"] = wifi_ip

            wifi_status = payload.get("wifi_status")
            if wifi_status is not None and not isinstance(wifi_status, (bool, int)):
                raise ValueError("heartbeat wifi_status must be a number, boolean, or null")
            result["wifi_status"] = wifi_status

            wifi_error = payload.get("wifi_error")
            if wifi_error is not None and not isinstance(wifi_error, str):
                raise ValueError("heartbeat wifi_error must be a string or null")
            result["wifi_error"] = wifi_error

        if "video_metrics" in payload:
            video_metrics = payload.get("video_metrics")
            if not isinstance(video_metrics, dict):
                raise ValueError("heartbeat video_metrics must be an object")
            metric_names = (
                "loop_ms",
                "frame_get_ms",
                "inference_ms",
                "jpeg_encode_ms",
                "display_ms",
                "active_fps",
                "target_fps",
                "sent_frames",
            )
            normalized_metrics = {}
            for name in metric_names:
                value = video_metrics.get(name)
                if (
                    isinstance(value, bool)
                    or not isinstance(value, int)
                    or value < 0
                ):
                    raise ValueError(
                        f"heartbeat video_metrics {name} must be a non-negative integer"
                    )
                normalized_metrics[name] = value
            result["video_metrics"] = normalized_metrics

        return result
    except (TypeError, ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid heartbeat line: {exc}") from exc


def parse_wifi_status_line(line):
    try:
        if isinstance(line, bytes):
            text = line.decode("utf-8")
        elif isinstance(line, str):
            text = line
        else:
            raise TypeError("line must be bytes or str")

        payload = json.loads(text)
        if not isinstance(payload, dict) or payload.get("type") != "wifi_status":
            raise ValueError("wifi status payload type must be 'wifi_status'")

        connected = payload.get("connected")
        if not isinstance(connected, bool):
            raise ValueError("wifi status connected must be boolean")

        ifconfig = payload.get("ifconfig")
        if ifconfig is not None:
            if (
                not isinstance(ifconfig, (list, tuple))
                or len(ifconfig) < 1
                or not all(isinstance(value, str) for value in ifconfig)
            ):
                raise ValueError("wifi status ifconfig must be a string array")
            ifconfig = list(ifconfig)

        status = payload.get("status")
        if status is not None and not isinstance(status, (bool, int)):
            raise ValueError("wifi status status must be a number, boolean, or null")

        error = payload.get("error")
        if error is not None and not isinstance(error, str):
            raise ValueError("wifi status error must be a string or null")

        return {
            "connected": connected,
            "ifconfig": ifconfig,
            "status": status,
            "error": error,
        }
    except (TypeError, ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid wifi status line: {exc}") from exc


def parse_camera_error_line(line):
    try:
        text = line.decode("utf-8") if isinstance(line, bytes) else line
        payload = json.loads(text)
        if payload.get("type") != "camera_error":
            raise ValueError("not a camera error line")
        message = payload.get("message")
        if not isinstance(message, str) or not message:
            raise ValueError("camera error message is missing")
        return message
    except (TypeError, ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid camera error line: {exc}") from exc


def parse_qr_event_line(line):
    try:
        text = line.decode("utf-8") if isinstance(line, bytes) else line
        payload = json.loads(text)
        if not isinstance(payload, dict) or payload.get("type") != "qr_event":
            raise ValueError("not a QR event line")
        qr_payload = payload.get("payload")
        if not isinstance(qr_payload, str):
            raise ValueError("QR event payload must be text")
        return qr_payload
    except (TypeError, ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid QR event line: {exc}") from exc


def parse_qr_error_line(line):
    try:
        text = line.decode("utf-8") if isinstance(line, bytes) else line
        payload = json.loads(text)
        if not isinstance(payload, dict) or payload.get("type") != "qr_error":
            raise ValueError("not a QR error line")
        message = payload.get("message")
        if not isinstance(message, str) or not message:
            raise ValueError("QR error message is missing")
        return message
    except (TypeError, ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid QR error line: {exc}") from exc


def parse_json_message_type(line):
    try:
        text = line.decode("utf-8") if isinstance(line, bytes) else line
        payload = json.loads(text)
        if isinstance(payload, dict):
            message_type = payload.get("type")
            if isinstance(message_type, str):
                return message_type
    except (TypeError, UnicodeDecodeError, json.JSONDecodeError):
        pass
    return None


class RecentScanEvents:
    def __init__(self, capacity=256):
        self.capacity = int(capacity)
        self._ids = set()
        self._order = deque()

    def contains(self, event_id):
        return event_id in self._ids

    def remember(self, event_id):
        if event_id in self._ids:
            return
        self._ids.add(event_id)
        self._order.append(event_id)
        while len(self._order) > self.capacity:
            expired = self._order.popleft()
            self._ids.discard(expired)


class CartRuntime:
    VOICE_CONFIRMATION_TTL_SECONDS = 90.0

    def __init__(self, database, clock=time.monotonic):
        self.database = database
        self.clock = clock
        self._last_heartbeat_monotonic = None
        self.mode = "shopping"
        self.device = {
            "connected": False,
            "port": None,
            "last_seen_at": None,
            "last_heartbeat_at": None,
            "responsive": False,
            "uptime_ms": None,
            "inference_ok": False,
            "camera_enabled": False,
            "qr_enabled": False,
            "wifi_connected": False,
            "wifi_ip": None,
            "wifi_status": None,
            "wifi_error": None,
            "video_metrics": {},
            "last_snapshot": {},
            "last_snapshot_source": None,
            "error": None,
        }
        self.message = "Waiting for product recognition."
        self.unknown_labels = []
        self.qr = {
            "available": False,
            "last_sku": None,
            "last_result": None,
            "error": None,
        }
        self.qr_events = RecentQrEvents(clock=clock)
        self.scan_events = RecentScanEvents()
        self.voice_confirmations = {}
        self._active_user_id = DEFAULT_USER_ID
        self._device_bound = False
        self.require_device_binding = False
        self.lock = threading.RLock()

    @property
    def active_user_id(self):
        if has_request_context():
            return getattr(g, "cart_user_id", DEFAULT_USER_ID)
        return self._active_user_id

    @active_user_id.setter
    def active_user_id(self, value):
        if has_request_context(): g.cart_user_id = value
        else: self._active_user_id = value

    def set_active_user(self, user_id):
        with self.lock:
            self.active_user_id = int(user_id or DEFAULT_USER_ID)

    def get_active_user_id(self):
        with self.lock:
            return self.active_user_id

    def hardware_cart_ready(self):
        if not self.require_device_binding:
            return True
        if self._device_bound and self.database.get_user(self._active_user_id):
            return True
        self._device_bound = False
        self.message = "请在购物车页面连接识别设备，再将商品移出镜头后重新放入。"
        return False

    def process_snapshot(self, items, source="serial", port=None):
        if not isinstance(items, dict):
            raise ValueError("items must be an object")

        normalized_items = {}
        for label, quantity in items.items():
            if not isinstance(label, str) or not label:
                raise ValueError("product labels must be non-empty strings")
            if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 0:
                raise ValueError("product quantities must be non-negative integers")
            normalized_items[label] = quantity

        with self.lock:
            if source == "serial":
                self.device["connected"] = True
                if port:
                    self.device["port"] = port
            self.device["last_snapshot"] = dict(normalized_items)
            self.device["last_seen_at"] = datetime.now().isoformat(timespec="seconds")
            self.device["last_snapshot_source"] = source
            if source == "serial":
                self.device["error"] = None

            if source == "serial" and not self.hardware_cart_ready():
                return self._state_payload(ignored=True)

            if self.mode == "awaiting_clear":
                if normalized_items:
                    return self._state_payload(ignored=True)

                self.mode = "shopping"
                self.message = "Cart cleared. Ready for the next shopper."
                self.unknown_labels = []
                return self._state_payload(ignored=False)

            result = self.database.sync_cart_snapshot(
                normalized_items, user_id=self.active_user_id
            )
            self.unknown_labels = result["unknown_labels"]
            self.message = "Cart updated from the latest snapshot."
            return self._state_payload(ignored=False)

    def process_scan_event(self, payload, source="serial", port=None):
        event = normalize_scan_event_payload(payload)
        with self.lock:
            now = datetime.now().isoformat(timespec="seconds")
            if source == "serial":
                self.device["connected"] = True
                if port:
                    self.device["port"] = port
                self.device["error"] = None
            self.device["last_seen_at"] = now
            self.device["last_snapshot"] = {event["label"]: 1}
            self.device["last_snapshot_source"] = (
                "scan_event" if source == "serial" else "http_scan_event"
            )

            if source == "serial" and not self.hardware_cart_ready():
                return self._state_payload(ignored=True)

            if self.mode == "awaiting_clear":
                return self._state_payload(ignored=True)
            if self.scan_events.contains(event["event_id"]):
                return self._state_payload(ignored=True)

            try:
                result = self.database.add_vision_item(
                    event["label"], user_id=self.active_user_id
                )
            except ValueError:
                self.unknown_labels = [event["label"]]
                raise

            self.scan_events.remember(event["event_id"])
            self.unknown_labels = []
            self.message = f"Added {result['product']['name']} from a scan event."
            return self._state_payload(ignored=False, cart=result["cart"])

    def process_heartbeat(self, payload, port):
        with self.lock:
            now = datetime.now().isoformat(timespec="seconds")
            self._last_heartbeat_monotonic = self.clock()
            self.device.update(
                {
                    "connected": True,
                    "port": port,
                    "last_seen_at": now,
                    "last_heartbeat_at": now,
                    "uptime_ms": payload["uptime_ms"],
                    "inference_ok": payload["inference_ok"],
                    "camera_enabled": payload["camera_enabled"],
                    "qr_enabled": payload["qr_enabled"],
                    "error": None,
                }
            )
            for key in ("wifi_connected", "wifi_ip", "wifi_status", "wifi_error"):
                if key in payload:
                    self.device[key] = payload[key]
            if "video_metrics" in payload:
                self.device["video_metrics"] = dict(payload["video_metrics"])
            return self._state_payload()

    def process_wifi_status(self, payload, port=None):
        with self.lock:
            if payload["ifconfig"]:
                wifi_ip = payload["ifconfig"][0]
            else:
                wifi_ip = None
            self.device.update(
                {
                    "wifi_connected": payload["connected"],
                    "wifi_ip": wifi_ip,
                    "wifi_status": payload["status"],
                    "wifi_error": payload["error"],
                }
            )
            if port:
                self.device["port"] = port
            return self._state_payload()

    def process_qr_event(self, payload, port=None):
        with self.lock:
            sku = parse_qr_payload(payload)
            now = datetime.now().isoformat(timespec="seconds")
            self.device["connected"] = True
            self.device["last_seen_at"] = now
            self.device["error"] = None
            if port:
                self.device["port"] = port

            if self.mode == "awaiting_clear":
                return self._state_payload(ignored=True)
            if not self.qr_events.accept(port, payload):
                return self._state_payload(ignored=True)

            result = self.database.add_qr_item(sku, user_id=self.active_user_id)
            self.qr.update(
                {
                    "available": True,
                    "last_sku": sku,
                    "last_result": result["product"]["name"],
                    "error": None,
                }
            )
            self.message = f"已扫码加入{result['product']['name']}。"
            return self._state_payload(cart=result["cart"])

    def remove_qr_item(self, product_id, quantity=1):
        with self.lock:
            cart = self.database.remove_qr_item(
                product_id, quantity, user_id=self.active_user_id
            )
            self.message = "已移除二维码商品。"
            return self._state_payload(cart=cart)

    def decrement_cart_item(self, product_id, quantity=1):
        with self.lock:
            cart = self.database.decrement_vision_item(
                product_id, quantity, user_id=self.active_user_id
            )
            self.message = "Cart item quantity decreased."
            return self._state_payload(cart=cart)

    def remove_cart_item(self, product_id):
        with self.lock:
            cart = self.database.remove_cart_item(
                product_id, user_id=self.active_user_id
            )
            self.message = "Cart item removed."
            return self._state_payload(cart=cart)

    def record_qr_error(self, message):
        with self.lock:
            self.qr.update({"available": False, "error": str(message)})
            return dict(self.qr)

    def _set_mode_after_cart_reset(self):
        if (
            self.device["last_snapshot_source"] in {"serial", "http"}
            and any(quantity > 0 for quantity in self.device["last_snapshot"].values())
        ):
            self.mode = "awaiting_clear"
            return "Cart cleared. Remove all visible items before the next cart session."
        self.mode = "shopping"
        return "Cart cleared. Ready for the next shopper."

    def checkout(self, checkout_token=None):
        with self.lock:
            existing_order = self.database.get_order_by_checkout_token(
                checkout_token, user_id=self.active_user_id
            )
            if existing_order is not None:
                payload = self._state_payload()
                payload["order"] = existing_order
                return payload

            if self.mode != "shopping":
                raise ValueError("checkout is only available in shopping mode")

            order = self.database.checkout(
                checkout_token, user_id=self.active_user_id
            )
            self.message = self._set_mode_after_cart_reset().replace(
                "Cart cleared.", "Order created. Complete demo payment.", 1
            )
            self.unknown_labels = []
            payload = self._state_payload()
            payload["order"] = order
            return payload

    def pay_order(self, order_number, payment_method):
        with self.lock:
            order_before_payment = self.database.get_order(
                order_number, user_id=self.active_user_id
            )
            order = self.database.pay_order(
                order_number, payment_method, user_id=self.active_user_id
            )
            if order is None:
                raise LookupError("order not found")

            # HTTP snapshots are produced by the built-in browser simulator, not a
            # physical camera. Once its pending order is paid, rearm it directly
            # so the next demo does not require a manual empty snapshot.
            if (
                order_before_payment["payment_status"] == "pending"
                and self.mode == "awaiting_clear"
                and self.device["last_snapshot_source"] == "http"
            ):
                self.mode = "shopping"
                self.device["last_snapshot"] = {}
                self.message = "模拟支付已完成，演示工具已复位，可继续添加商品。"
            else:
                self.message = "Demo payment completed."
            payload = self._state_payload()
            payload["order"] = order
            return payload

    def cancel_order(self, order_number):
        with self.lock:
            order = self.database.cancel_order(
                order_number, user_id=self.active_user_id
            )
            if order is None:
                raise LookupError("order not found")
            self.message = "订单已取消。"
            payload = self._state_payload()
            payload["order"] = order
            return payload

    def clear_cart(self):
        with self.lock:
            self.database.clear_cart(user_id=self.active_user_id)
            self.unknown_labels = []
            self.message = self._set_mode_after_cart_reset()
            return self._state_payload()

    def get_state(self):
        with self.lock:
            return self._state_payload()

    def create_voice_confirmation(self, action, target_label=None, quantity=1):
        if action not in {
            "clear_cart",
            "checkout",
            "remove_item",
            "decrement_item",
        }:
            raise ValueError("unsupported voice confirmation action")
        try:
            quantity = int(quantity)
        except (TypeError, ValueError) as exc:
            raise ValueError("quantity must be a positive integer") from exc
        if quantity <= 0 or quantity > 99:
            raise ValueError("quantity must be a positive integer")

        now = self.clock()
        with self.lock:
            self._purge_voice_confirmations(now)
            token = secrets.token_urlsafe(24)
            self.voice_confirmations[token] = {
                "user_id": self.active_user_id,
                "action": action,
                "target_label": target_label,
                "quantity": quantity,
                "expires_at": now + self.VOICE_CONFIRMATION_TTL_SECONDS,
            }
            return token

    def consume_voice_confirmation(self, token):
        if not isinstance(token, str) or not token:
            return None
        with self.lock:
            record = self.voice_confirmations.get(token)
            if record is not None and record.get("user_id") != self.active_user_id:
                return None
            record = self.voice_confirmations.pop(token, None)
            if record is None or record["expires_at"] <= self.clock():
                return None
            return dict(record)

    def _purge_voice_confirmations(self, now=None):
        now = self.clock() if now is None else now
        expired = [
            token
            for token, record in self.voice_confirmations.items()
            if record["expires_at"] <= now
        ]
        for token in expired:
            self.voice_confirmations.pop(token, None)

    def update_device(self, **values):
        with self.lock:
            self.device.update(values)
            return dict(self.device)

    def _state_payload(self, ignored=False, cart=None, user_id=None):
        user_id = user_id or self.active_user_id
        device = dict(self.device)
        device["cart_binding"] = (
            "mine" if self._device_bound and self._active_user_id == user_id
            else "busy" if self._device_bound else "unbound"
        )
        heartbeat_age = (
            self.clock() - self._last_heartbeat_monotonic
            if self._last_heartbeat_monotonic is not None
            else None
        )
        device["responsive"] = bool(
            device["connected"] and heartbeat_age is not None and heartbeat_age <= 6.0
        )
        return {
            "mode": self.mode,
            "device": device,
            "message": self.message,
            "unknown_labels": list(self.unknown_labels),
            "qr": dict(self.qr),
            "cart": cart if cart is not None else self.database.get_cart(user_id),
            "orders": self.database.list_orders(5, user_id=user_id),
            "user": self.database.get_user(user_id),
            "ignored": ignored,
        }


class SerialSnapshotReader:
    def __init__(
        self,
        runtime,
        port=None,
        baudrate=115200,
        reconnect_delay=2.0,
        serial_factory=None,
        list_ports_provider=None,
        camera_store=None,
        frame_read_timeout=8.0,
    ):
        self.runtime = runtime
        self.port = port
        self.baudrate = int(baudrate)
        self.reconnect_delay = reconnect_delay
        self.serial_factory = serial_factory or serial.Serial
        self.list_ports_provider = list_ports_provider or list_ports.comports
        self.camera_store = camera_store or CameraFrameStore()
        self.frame_read_timeout = float(frame_read_timeout)
        self.stop_event = threading.Event()
        self._thread = None
        self._connection_lock = threading.Lock()
        self._active_connection = None
        self._active_port = None

    def start(self):
        if self._thread is not None and self._thread.is_alive():
            return self._thread

        self.stop_event.clear()
        self._thread = threading.Thread(
            target=self._run,
            name="serial-snapshot-reader",
            daemon=True,
        )
        self._thread.start()
        return self._thread

    def stop(self):
        self.stop_event.set()
        with self._connection_lock:
            connection = self._active_connection

        close = getattr(connection, "close", None)
        if callable(close):
            close()

        thread = self._thread
        if thread is None or thread is threading.current_thread():
            return

        thread.join(timeout=2.0)
        if thread.is_alive():
            raise RuntimeError("serial reader worker did not stop within 2.0 seconds")

    def status(self):
        with self._connection_lock:
            active_port = self._active_port
        thread = self._thread
        return {
            "enabled": True,
            "configured_port": self.port,
            "baudrate": self.baudrate,
            "running": bool(thread and thread.is_alive()),
            "active_port": active_port,
        }

    def _candidate_ports(self):
        if self.port:
            return [self.port]

        ports = []
        for port_info in self.list_ports_provider():
            device = getattr(port_info, "device", None)
            if device:
                ports.append(device)
        return sorted(ports)

    def _read_exact(self, connection, byte_length):
        payload = bytearray()
        deadline = time.monotonic() + self.frame_read_timeout
        while len(payload) < byte_length:
            if self.stop_event.is_set():
                raise CameraFrameError("camera frame read stopped")
            chunk = connection.read(byte_length - len(payload))
            if chunk:
                payload.extend(chunk)
                deadline = time.monotonic() + self.frame_read_timeout
                continue
            if time.monotonic() >= deadline:
                raise CameraFrameError("camera frame read timed out")
        return bytes(payload)

    def _run(self):
        while not self.stop_event.is_set():
            try:
                candidate_ports = self._candidate_ports()
            except Exception as exc:
                self.runtime.update_device(
                    connected=False,
                    port=self.port,
                    error=f"serial port discovery failed: {exc}",
                )
                self.stop_event.wait(self.reconnect_delay)
                continue

            for port in candidate_ports:
                if self.stop_event.is_set():
                    break

                active_connection = None
                disconnect_reported = False
                try:
                    with self.serial_factory(port, self.baudrate, timeout=1) as connection:
                        active_connection = connection
                        with self._connection_lock:
                            self._active_connection = active_connection
                            self._active_port = port
                        self.runtime.update_device(connected=True, port=port, error=None)
                        while not self.stop_event.is_set():
                            line = connection.readline()
                            if not line:
                                continue

                            if line.startswith((CAMERA_HEADER_PREFIX + " ").encode("ascii")):
                                try:
                                    byte_length, checksum = parse_camera_header(line)
                                    jpeg_bytes = self._read_exact(connection, byte_length)
                                    validate_camera_frame(
                                        jpeg_bytes,
                                        expected_checksum=checksum,
                                    )
                                    self.camera_store.update(jpeg_bytes)
                                except CameraFrameError as exc:
                                    self.camera_store.record_error(str(exc))
                                    raise
                                continue

                            message_type = parse_json_message_type(line)

                            if message_type == "heartbeat":
                                try:
                                    self.runtime.process_heartbeat(
                                        parse_heartbeat_line(line),
                                        port,
                                    )
                                except ValueError as exc:
                                    self.runtime.update_device(
                                        error=f"heartbeat processing failed: {exc}"
                                    )
                                continue

                            if message_type == "wifi_status":
                                try:
                                    self.runtime.process_wifi_status(
                                        parse_wifi_status_line(line),
                                        port=port,
                                    )
                                except ValueError as exc:
                                    self.runtime.update_device(
                                        wifi_error=f"wifi status processing failed: {exc}"
                                    )
                                continue

                            if message_type == "camera_error":
                                try:
                                    self.camera_store.record_error(
                                        parse_camera_error_line(line)
                                    )
                                except ValueError:
                                    pass
                                continue

                            if message_type == "camera_frame":
                                try:
                                    self.camera_store.update(
                                        parse_camera_frame_line(line)
                                    )
                                except CameraFrameError as exc:
                                    self.camera_store.record_error(str(exc))
                                continue

                            if message_type == "scan_event":
                                try:
                                    self.runtime.process_scan_event(
                                        parse_scan_event_line(line),
                                        source="serial",
                                        port=port,
                                    )
                                except Exception as exc:
                                    self.runtime.update_device(
                                        error=f"scan event processing failed: {exc}"
                                    )
                                continue

                            if message_type == "qr_event":
                                try:
                                    self.runtime.process_qr_event(
                                        parse_qr_event_line(line),
                                        port=port,
                                    )
                                except Exception as exc:
                                    self.runtime.record_qr_error(str(exc))
                                continue

                            if message_type == "qr_error":
                                try:
                                    self.runtime.record_qr_error(
                                        parse_qr_error_line(line)
                                    )
                                except ValueError as exc:
                                    self.runtime.record_qr_error(str(exc))
                                continue

                            if message_type != "snapshot":
                                continue

                            try:
                                items = parse_snapshot_line(line)
                                self.runtime.process_snapshot(items, source="serial", port=port)
                            except Exception as exc:
                                self.runtime.update_device(
                                    error=f"snapshot processing failed: {exc}"
                                )
                except (CameraFrameError, OSError, serial.SerialException) as exc:
                    disconnect_reported = True
                    if self.stop_event.is_set():
                        self.runtime.update_device(
                            connected=False,
                            port=None,
                            error=None,
                        )
                    else:
                        self.runtime.update_device(
                            connected=False,
                            port=None if active_connection is not None else port,
                            error=str(exc),
                        )
                finally:
                    released_connection = False
                    with self._connection_lock:
                        if self._active_connection is active_connection:
                            released_connection = active_connection is not None
                            self._active_connection = None
                            self._active_port = None
                    if released_connection and not disconnect_reported:
                        disconnect_state = {
                            "connected": False,
                            "port": None,
                        }
                        if self.stop_event.is_set():
                            disconnect_state["error"] = None
                        self.runtime.update_device(**disconnect_state)

            self.stop_event.wait(self.reconnect_delay)


def _activate_serial_reader(reader):
    global _active_serial_reader

    with _serial_reader_lock:
        previous_reader = _active_serial_reader
        if previous_reader is not None and previous_reader is not reader:
            previous_reader.stop()
            if _active_serial_reader is previous_reader:
                _active_serial_reader = None
        reader.start()
        _active_serial_reader = reader
        return reader


def _cleanup_active_serial_reader():
    global _active_serial_reader

    with _serial_reader_lock:
        reader = _active_serial_reader
        _active_serial_reader = None

    if reader is not None:
        try:
            reader.stop()
        except RuntimeError:
            pass


atexit.register(_cleanup_active_serial_reader)


def create_app(
    database_path=None,
    start_serial=False,
    camera_store=None,
    video_receiver=None,
    start_video=None,
    require_user_auth=True,
):
    if database_path is None:
        database_path = Path(__file__).with_name("smart_cart.db")

    database = Database(database_path)
    database.initialize()
    initialize_layout_store(database)
    initialize_knowledge(database)
    runtime = CartRuntime(database)
    runtime.require_device_binding = True
    camera_store = camera_store or CameraFrameStore()
    if video_receiver is None:
        video_receiver = WiFiVideoReceiver(
            host=os.getenv("VIDEO_BIND_HOST", "0.0.0.0"),
            port=int(os.getenv("VIDEO_PORT", "8765")),
        )
    if start_video is None:
        start_video = False
    video_config = build_video_config(
        os.getenv("VIDEO_STREAM_URL"),
        os.getenv("VIDEO_STREAM_KIND"),
    )

    app = Flask(__name__)
    app.config["REQUIRE_USER_AUTH"] = bool(require_user_auth)
    app.extensions["cart_runtime"] = runtime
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
            and status.get("stage") == "streaming"
            and not status.get("stale")
        ):
            config.update(
                enabled=True,
                kind="mjpeg",
                url="/api/video/stream",
            )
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
            "serial_reader": reader.status() if reader else {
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
        return jsonify(payload), status_code

    def voice_api_error(message, error_code, status_code):
        response, response_status = api_error(message, error_code, status_code)
        response.headers["X-Voice-Error-Code"] = error_code
        return response, response_status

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
            status.update(
                stage="error",
                running=False,
                start_error=start_error,
            )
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
                or not isinstance(target_fps, int)
                or target_fps not in VIDEO_TARGET_FPS_VALUES
            ):
                raise ValueError("target_fps must be one of 10, 11, 12, 15, or 20")
        elif has_target_fps:
            raise ValueError("target_fps is only allowed for TARGET_FPS")

        return command, target_fps if command == "TARGET_FPS" else None

    def authenticated_user():
        if hasattr(g, "authenticated_user"):
            return g.authenticated_user
        token = request.headers.get("X-User-Token")
        if not token:
            authorization = request.headers.get("Authorization", "")
            if authorization.lower().startswith("bearer "):
                token = authorization[7:].strip()
        token = token or request.cookies.get("smartcart_session")
        g.authenticated_user = database.get_user_by_token(token) if token else None
        return g.authenticated_user

    def current_user():
        user = authenticated_user()
        if user is None:
            user = database.get_user(DEFAULT_USER_ID)
        runtime.set_active_user(user["id"])
        return user

    @app.before_request
    def enforce_user_authentication():
        path = request.path
        user = authenticated_user()
        if path == "/" and not user:
            return redirect("/login?next=/")
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin = request.headers.get("Origin")
            if origin and origin.rstrip("/") != request.host_url.rstrip("/"):
                return api_error("不允许跨站提交操作", "CSRF_REJECTED", 403)
            if request.headers.get("Sec-Fetch-Site") == "cross-site":
                return api_error("不允许跨站提交操作", "CSRF_REJECTED", 403)
        if staff_page(path):
            if not user: return redirect("/login?next=" + path)
            if user["role"] not in {"admin", "merchant"}:
                return render_template("forbidden.html"), 403
        if path.startswith("/api/") and request.url_rule:
            roles = allowed_roles(path, request.method)
            if roles is not None:
                if user is None: return api_error("请先登录后再继续", "AUTH_REQUIRED", 401)
                if user["role"] not in roles: return api_error("当前账号没有此操作权限", "FORBIDDEN", 403)
        return None

    @app.context_processor
    def role_template_context():
        return {"viewer": authenticated_user()}

    @app.get("/login")
    def login_page():
        return render_template("login.html")

    @app.post("/api/auth/logout")
    def api_logout():
        user = authenticated_user()
        with runtime.lock:
            if user and runtime._device_bound and runtime._active_user_id == user["id"]:
                runtime._device_bound = False
                runtime._active_user_id = DEFAULT_USER_ID
        token = request.headers.get("X-User-Token") or request.cookies.get("smartcart_session")
        auth = request.headers.get("Authorization", "")
        if auth.lower().startswith("bearer "): token = auth[7:].strip()
        if token: database.revoke_session(token)
        response = jsonify({"ok": True})
        response.delete_cookie("smartcart_session", path="/")
        return response

    @app.post("/api/auth/login")
    def api_auth_login():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return api_error("request body must be an object", "INVALID_REQUEST", 400)
        try:
            if payload.get("identifier") is not None or payload.get("password") is not None:
                result = database.authenticate_user(
                    payload.get("identifier"), payload.get("password")
                )
            else:
                return api_error("请输入账号和密码", "INVALID_CREDENTIALS", 400)
        except AccountDisabledError as exc:
            return jsonify({
                "error": str(exc),
                "error_code": "ACCOUNT_DISABLED",
                "can_re_register": True,
                "user": exc.user,
            }), 403
        except InvalidCredentialsError:
            return api_error("账号或密码错误", "INVALID_CREDENTIALS", 401)
        except ValueError as exc:
            return api_error(str(exc), "INVALID_USER", 400)
        runtime.set_active_user(result["user"]["id"])
        state = add_server_identity(runtime.get_state())
        response = jsonify({"token": result["token"], "user": result["user"], "state": state})
        if payload.get("browser_session") is True:
            response.set_cookie("smartcart_session", result["token"], httponly=True, secure=request.is_secure, samesite="Strict", max_age=7*24*3600, path="/")
        return response

    @app.post("/api/auth/register")
    def api_auth_register():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return api_error("request body must be an object", "INVALID_REQUEST", 400)
        if payload.get("role", "user") != "user":
            return api_error("自行注册仅能创建普通用户，商户需管理员授权", "FORBIDDEN", 403)
        try:
            result = database.register_user(
                payload.get("username"), payload.get("nickname"),
                payload.get("password"), payload.get("phone"),
            )
        except ValueError as exc:
            return api_error(str(exc), "REGISTRATION_FAILED", 409)
        runtime.set_active_user(result["user"]["id"])
        return jsonify({"token": result["token"], "user": result["user"]}), 201

    @app.get("/api/auth/me")
    def api_auth_me():
        user = authenticated_user()
        return jsonify({"user": user})

    @app.put("/api/auth/profile")
    def api_auth_profile():
        user = current_user()
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return api_error("request body must be an object", "INVALID_REQUEST", 400)
        if set(payload) - {"nickname", "phone", "avatar_url"}:
            return api_error("不能通过个人资料修改角色、积分或账号状态", "INVALID_USER", 400)
        try:
            user = database.update_user(
                user["id"], payload.get("nickname"), payload.get("phone"),
                payload.get("avatar_url"),
            )
        except ValueError as exc:
            return api_error(str(exc), "INVALID_USER", 400)
        return jsonify({"user": user})

    @app.put("/api/auth/password")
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

    @app.delete("/api/auth/account")
    def api_auth_account():
        user = current_user()
        try:
            disabled = database.deactivate_user(user["id"])
        except ValueError as exc:
            return api_error(str(exc), "ACCOUNT_CONFLICT", 409)
        runtime.set_active_user(DEFAULT_USER_ID)
        return jsonify({"user": disabled, "message": "账号已注销，历史记录已保留"})

    @app.get("/api/member/summary")
    def api_member_summary():
        user = current_user()
        return jsonify(database.get_member_summary(user["id"]))

    @app.post("/api/member/redeem")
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

    @app.get("/api/gifts")
    def api_gifts():
        return jsonify({"gifts": database.list_gifts()})

    if start_serial:
        port = os.getenv("SERIAL_PORT") or None
        baudrate = int(os.getenv("SERIAL_BAUDRATE", "115200"))
        reader = SerialSnapshotReader(
            runtime,
            port=port,
            baudrate=baudrate,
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

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/admin")
    def admin_index():
        return render_template("admin.html")

    @app.get("/api/health")
    def api_health():
        """Return non-user service identity for local startup checks."""
        return jsonify({
            "ok": True,
            "server": {
                "build_id": APP_BUILD_ID,
                "app_path": str(Path(__file__).resolve()),
                "process_id": os.getpid(),
                "started_at": app.extensions["server_started_at"],
            },
        })

    @app.errorhandler(Exception)
    def handle_unexpected_error(exc):
        if isinstance(exc, HTTPException):
            if request.path.startswith("/api/") and exc.code == 400:
                return api_error(exc.description or "bad request", "INVALID_REQUEST", 400)
            return exc
        if not request.path.startswith("/api/"):
            raise exc

        app.logger.exception("Unhandled exception while handling API request")
        return api_error("internal server error", "INTERNAL_ERROR", 500)

    @app.get("/api/state")
    def api_state():
        current_user()
        return jsonify(add_server_identity(runtime.get_state()))

    @app.get("/api/video/config")
    def api_video_config():
        return jsonify(get_browser_video_config())

    @app.get("/api/video/status")
    def api_video_status():
        return apply_no_cache(jsonify(get_video_status()))

    @app.get("/api/video/latest")
    @app.get("/api/video/frame")
    def api_video_latest():
        try:
            requested_sequence = parse_optional_uint32_arg(
                request.args.get("sequence"),
                "sequence",
            )
        except ValueError as exc:
            return api_error(str(exc), "INVALID_REQUEST", 400)

        current = get_current_video_frame()
        if current is None:
            return api_error("video frame unavailable", "VIDEO_FRAME_UNAVAILABLE", 404)

        jpeg_bytes, sequence, width, height = current
        if requested_sequence is not None and requested_sequence == sequence:
            return apply_no_cache(Response(status=204))

        return build_video_frame_response(jpeg_bytes, sequence, width, height)

    @app.get("/api/video/stream")
    def api_video_stream():
        try:
            requested_sequence = parse_optional_uint32_arg(
                request.args.get("sequence"),
                "sequence",
            )
        except ValueError as exc:
            return api_error(str(exc), "INVALID_REQUEST", 400)

        def generate():
            after_sequence = requested_sequence
            while True:
                if not video_receiver_is_running():
                    break

                if after_sequence is None:
                    current = get_current_video_frame()
                    if current is None:
                        current = video_receiver.wait_for_frame_snapshot(
                            after_sequence=0,
                            timeout=VIDEO_STREAM_WAIT_TIMEOUT_SECONDS,
                        )
                        if current is None:
                            if not video_receiver_is_running():
                                break
                            continue
                else:
                    current = video_receiver.wait_for_frame_snapshot(
                        after_sequence=after_sequence,
                        timeout=VIDEO_STREAM_WAIT_TIMEOUT_SECONDS,
                    )
                    if current is None:
                        if not video_receiver_is_running():
                            break
                        continue

                jpeg_bytes, sequence, width, height = current
                headers = [
                    f"--{VIDEO_STREAM_BOUNDARY}",
                    "Content-Type: image/jpeg",
                    f"X-Video-Sequence: {sequence}",
                ]
                if width is not None:
                    headers.append(f"X-Video-Width: {width}")
                if height is not None:
                    headers.append(f"X-Video-Height: {height}")
                headers.extend(
                    [
                        "Cache-Control: no-store, max-age=0",
                        "",
                        "",
                    ]
                )
                yield "\r\n".join(headers).encode("ascii") + jpeg_bytes + b"\r\n"
                after_sequence = sequence

        response = Response(
            generate(),
            mimetype=f"multipart/x-mixed-replace; boundary={VIDEO_STREAM_BOUNDARY}",
        )
        return apply_no_cache(response)

    @app.post("/api/video/control")
    def api_video_control():
        payload = request.get_json(silent=True)
        try:
            command, target_fps = parse_video_control_payload(payload)
        except ValueError as exc:
            return api_error(str(exc), "INVALID_REQUEST", 400)

        result = video_receiver.send_control(command, target_fps=target_fps)
        if not result.get("accepted"):
            reason = result.get("reason")
            message = "video control rejected"
            if reason:
                message = f"{message}: {reason}"
            return api_error(message, "VIDEO_CONTROL_REJECTED", 409)
        return jsonify(result)

    @app.get("/api/camera/frame")
    def api_camera_frame():
        current = camera_store.get_frame()
        if current is None:
            return api_error("camera frame unavailable", "VIDEO_FRAME_UNAVAILABLE", 404)

        jpeg_bytes, sequence = current
        response = Response(jpeg_bytes, mimetype="image/jpeg")
        response.headers["Cache-Control"] = "no-store, max-age=0"
        response.headers["X-Camera-Sequence"] = str(sequence)
        return response

    @app.post("/api/snapshot")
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

    @app.post("/api/scan-event")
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

    @app.post("/api/cart/clear")
    def api_clear_cart():
        current_user()
        return jsonify(add_server_identity(runtime.clear_cart()))

    @app.post("/api/cart/items/<int:product_id>/remove-qr")
    def api_remove_qr_item(product_id):
        current_user()
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return api_error("request body must be an object", "INVALID_REQUEST", 400)
        quantity = payload.get("quantity", 1)
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
            return api_error(
                "quantity must be a positive integer",
                "INVALID_REQUEST",
                400,
            )
        try:
            result = runtime.remove_qr_item(product_id, quantity)
        except ValueError as exc:
            return api_error(str(exc), "CART_CONFLICT", 409)
        return jsonify(add_server_identity(result))

    @app.post("/api/cart/items/<int:product_id>/decrement")
    def api_decrement_cart_item(product_id):
        current_user()
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return api_error("request body must be an object", "INVALID_REQUEST", 400)
        quantity = payload.get("quantity", 1)
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
            return api_error(
                "quantity must be a positive integer",
                "INVALID_REQUEST",
                400,
            )
        try:
            result = runtime.decrement_cart_item(product_id, quantity)
        except ValueError as exc:
            return api_error(str(exc), "CART_CONFLICT", 409)
        return jsonify(add_server_identity(result))

    @app.post("/api/cart/items/<int:product_id>/remove")
    def api_remove_cart_item(product_id):
        current_user()
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return api_error("request body must be an object", "INVALID_REQUEST", 400)
        try:
            result = runtime.remove_cart_item(product_id)
        except ValueError as exc:
            return api_error(str(exc), "CART_CONFLICT", 409)
        return jsonify(add_server_identity(result))

    @app.post("/api/checkout")
    def api_checkout():
        current_user()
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
        return jsonify(add_server_identity(result)), 201

    @app.post("/api/orders/<order_number>/pay")
    def api_pay_order(order_number):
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

    @app.post("/api/orders/<order_number>/cancel")
    def api_cancel_order(order_number):
        current_user()
        try:
            result = runtime.cancel_order(order_number)
        except LookupError:
            return api_error("order not found", "ORDER_NOT_FOUND", 404)
        except ValueError as exc:
            return api_error(str(exc), "ORDER_CONFLICT", 409)
        return jsonify(add_server_identity(result))

    @app.post("/api/voice/transcribe")
    def api_voice_transcribe():
        audio = request.files.get("audio")
        if audio is None:
            return voice_api_error("audio file is required", "INVALID_AUDIO", 400)

        filename = str(audio.filename or "")
        audio_format = Path(filename).suffix.lower().lstrip(".") or "wav"
        if audio_format not in VOICE_AUDIO_FORMATS:
            return voice_api_error(
                "audio format is unsupported",
                "INVALID_AUDIO",
                400,
            )

        audio_bytes = audio.stream.read(VOICE_MAX_AUDIO_BYTES + 1)
        if not audio_bytes:
            return voice_api_error("audio file is empty", "INVALID_AUDIO", 400)
        if len(audio_bytes) > VOICE_MAX_AUDIO_BYTES:
            return voice_api_error("audio file is too large", "INVALID_AUDIO", 413)

        try:
            text = get_voice_service().transcribe(
                audio_bytes,
                audio_format=audio_format,
                sample_rate=16000,
            )
        except VoiceServiceConfigurationError as exc:
            return voice_api_error(str(exc), "VOICE_NOT_CONFIGURED", 503)
        except VoiceServiceRequestError as exc:
            return voice_api_error(str(exc), "VOICE_PROVIDER_ERROR", 502)

        return apply_no_cache(jsonify({"text": text}))

    @app.get("/api/voice/speak")
    def api_voice_speak():
        text = str(request.args.get("text", "")).strip()
        if not text:
            return voice_api_error("speech text is empty", "VOICE_TEXT_EMPTY", 400)
        if len(text) > 500:
            return voice_api_error("speech text is too long", "VOICE_TEXT_TOO_LONG", 400)

        try:
            audio_bytes = get_voice_service().synthesize(text, voice=0, speed=5)
        except VoiceServiceConfigurationError as exc:
            return voice_api_error(str(exc), "VOICE_NOT_CONFIGURED", 503)
        except VoiceServiceRequestError as exc:
            return voice_api_error(str(exc), "VOICE_PROVIDER_ERROR", 502)

        return apply_no_cache(Response(audio_bytes, mimetype="audio/mpeg"))

    @app.post("/api/voice/command")
    def api_voice_command():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return api_error(
                "request body must be an object with a text member",
                "INVALID_REQUEST",
                400,
            )

        text = payload.get("text")
        if not isinstance(text, str) or not text.strip():
            return api_error(
                "request body must be an object with a text member",
                "INVALID_REQUEST",
                400,
            )

        current_user()
        state = add_server_identity(runtime.get_state())

        # Merchant data is deliberately unavailable from the consumer mini-program.
        # Reject it before local mutation rules or DeepSeek can reinterpret the request.
        if _is_user_out_of_scope_query(text):
            return jsonify(
                {
                    "intent": "help",
                    "action": "none",
                    "text": USER_QUERY_HELP_TEXT,
                    "state": state,
                }
            )

        ranked_query = _ranked_item_query(text, state["cart"].get("items", []))
        if ranked_query is not None:
            return jsonify(
                {
                    "intent": "cart_summary",
                    "action": "none",
                    "text": ranked_query,
                    "state": state,
                }
            )

        named_item_price_query = _named_item_price_query(
            text,
            state["cart"].get("items", []),
            database.list_products(),
        )
        if named_item_price_query is not None:
            return jsonify(
                {
                    "intent": "product_price",
                    "action": "none",
                    "text": named_item_price_query,
                    "state": state,
                }
            )

        confirmation_token = payload.get("confirmation_token")
        if confirmation_token is not None:
            if not isinstance(confirmation_token, str):
                return api_error("confirmation token is invalid", "INVALID_REQUEST", 400)
            confirmation = runtime.consume_voice_confirmation(confirmation_token)
            if confirmation is None:
                return jsonify(
                    {
                        "intent": "confirmation",
                        "action": "none",
                        "text": "确认已过期，请重新发起这项操作。",
                        "state": state,
                    }
                )
            if payload.get("confirmed") is not True:
                return jsonify(
                    {
                        "intent": "confirmation",
                        "action": "cancel",
                        "text": "已取消操作。",
                        "state": state,
                    }
                )

            action = confirmation["action"]
            try:
                if action == "clear_cart":
                    result_state = runtime.clear_cart()
                    reply = "购物车已清空。"
                    status_code = 200
                elif action == "checkout":
                    result = runtime.checkout()
                    result_state = result
                    order = result["order"]
                    reply = (
                        f"订单已创建，请完成模拟支付。订单号{order['order_number']}，"
                        f"应付{order['total_display']}。"
                    )
                    status_code = 201
                else:
                    target_label = confirmation["target_label"]
                    current_item = next(
                        (
                            item
                            for item in state["cart"].get("items", [])
                            if item.get("recognition_label") == target_label
                        ),
                        None,
                    )
                    if current_item is None:
                        raise ValueError("目标商品已不在购物车中，请重新查询。")
                    if action == "remove_item":
                        result_state = runtime.remove_cart_item(current_item["product_id"])
                        reply = f"已移除{current_item['name']}。"
                    elif action == "decrement_item":
                        quantity = confirmation["quantity"]
                        if int(current_item.get("vision_quantity", 0)) < quantity:
                            raise ValueError("视觉识别商品数量不足，无法减少指定数量。")
                        result_state = runtime.decrement_cart_item(
                            current_item["product_id"], quantity
                        )
                        reply = f"已将{current_item['name']}减少{quantity}件。"
                    else:
                        raise ValueError("unsupported voice confirmation action")
                    status_code = 200
            except ValueError as exc:
                result_state = runtime.get_state()
                reply = str(exc)
                status_code = 409

            result_state = add_server_identity(result_state)
            response_payload = {
                "intent": action,
                "action": action,
                "text": reply,
                "state": result_state,
            }
            if action == "checkout" and result_state.get("order"):
                response_payload["order"] = result_state["order"]
                response_payload["payment_required"] = (
                    result_state["order"].get("payment_status") == "pending"
                )
            return jsonify(response_payload), status_code

        intent = resolve_voice_intent(text)
        ai_result = None
        if intent is None and not _should_skip_deepseek_for_unsafe_command(text):
            try:
                ai_result = get_deepseek_service().understand(text, state)
            except (DeepSeekConfigurationError, DeepSeekRequestError):
                ai_result = None
            if ai_result is not None:
                intent = ai_result["intent"]

        ranked_target_label = _resolve_ranked_target_label(
            text,
            state["cart"].get("items", []),
        )
        if (
            ranked_target_label
            and _is_ranked_item_mutation(text)
            and intent == "clear_cart"
        ):
            # A ranked target is always one-item semantics. Keep this guard
            # after the model response so an incorrect clear_cart cannot win.
            ai_result = dict(ai_result or {})
            ai_result.update(
                intent="remove_item",
                action="remove_item",
                target_label=ranked_target_label,
                quantity=1,
            )
            intent = "remove_item"

        if intent is None or intent == "unknown":
            return jsonify(
                {
                    "intent": "help",
                    "action": "none",
                    "text": USER_QUERY_HELP_TEXT + "涉及删除、清空或结算会在确认后执行。",
                    "state": state,
                }
            )

        if intent == "cart_summary":
            return jsonify(
                {
                    "intent": intent,
                    "action": "none",
                    "text": format_cart_summary(state["cart"]),
                    "state": state,
                }
            )

        if intent == "cart_total":
            return jsonify(
                {
                    "intent": intent,
                    "action": "none",
                    "text": format_total_summary(state["cart"]),
                    "state": state,
                }
            )

        if intent == "order_summary":
            return jsonify(
                {
                    "intent": intent,
                    "action": "none",
                    "text": format_order_summary(state.get("orders", [])),
                    "state": state,
                }
            )

        if intent == "device_status":
            return jsonify(
                {
                    "intent": intent,
                    "action": "none",
                    "text": format_device_summary(state),
                    "state": state,
                }
            )

        action = ai_result["action"] if ai_result else intent
        if intent in {"clear_cart", "checkout", "remove_item", "decrement_item"}:
            if action != intent:
                return jsonify(
                    {
                        "intent": "help",
                        "action": "none",
                        "text": "这项操作没有被安全识别，请换一种说法。",
                        "state": state,
                    }
                )
            cart_items = state["cart"].get("items", [])
            if intent == "checkout" and not cart_items:
                return jsonify(
                    {
                        "intent": intent,
                        "action": intent,
                        "text": "购物车为空，无法下单",
                        "error_code": "CART_CONFLICT",
                        "state": state,
                    }
                ), 409
            if intent == "clear_cart" and not cart_items:
                return jsonify(
                    {
                        "intent": intent,
                        "action": intent,
                        "text": "购物车已经为空。",
                        "state": state,
                    }
                )

            target_item = None
            target_label = ai_result.get("target_label") if ai_result else None
            quantity = ai_result.get("quantity", 1) if ai_result else 1
            if intent in {"remove_item", "decrement_item"}:
                ranked_target = _resolve_ranked_target_label(text, cart_items)
                if ranked_target:
                    # Resolve ranking words from server state so one model
                    # response cannot clear or target multiple items.
                    target_label = ranked_target
                target_item = next(
                    (
                        item
                        for item in cart_items
                        if item.get("recognition_label") == target_label
                        or item.get("name") == target_label
                    ),
                    None,
                )
                if target_item is None:
                    return jsonify(
                        {
                            "intent": "help",
                            "action": "none",
                            "text": "请明确说出要操作的商品名称。",
                            "state": state,
                        }
                    )
                target_label = target_item["recognition_label"]
                if intent == "decrement_item" and quantity > int(target_item["quantity"]):
                    return jsonify(
                        {
                            "intent": intent,
                            "action": "none",
                            "text": f"{target_item['name']}当前只有{target_item['quantity']}件。",
                            "state": state,
                        }
                    )

            token = runtime.create_voice_confirmation(
                intent,
                target_label=target_label,
                quantity=quantity,
            )
            if intent == "clear_cart":
                confirmation_text = f"购物车有{state['cart']['item_count']}件商品，确认清空吗？"
            elif intent == "checkout":
                confirmation_text = (
                    f"购物车共{state['cart']['item_count']}件，合计{state['cart']['total_display']}，确认结算吗？"
                )
            elif intent == "remove_item":
                confirmation_text = f"确认移除{target_item['name']}吗？"
            else:
                confirmation_text = f"确认将{target_item['name']}减少{quantity}件吗？"
            return jsonify(
                {
                    "intent": intent,
                    "action": intent,
                    "text": confirmation_text,
                    "confirmation_required": True,
                    "confirmation_token": token,
                    "confirmation_action": intent,
                    "state": state,
                }
            )

        return api_error("unsupported voice command", "INVALID_REQUEST", 400)

    @app.get("/api/products")
    def api_products():
        return jsonify({"products": database.list_products()})

    @app.get("/demo")
    def demo_home():
        layout, _ = get_saved_layout(database)
        products = build_store_map(database.list_admin_products(False), layout)["products"]
        return render_template("demo.html", product_count=len(products),
                               located_count=sum(p["map_status"] == "located" for p in products),
                               knowledge_count=len(list_documents(database)),
                               unmapped=[p for p in products if p["map_status"] != "located"])

    @app.get("/guide")
    def shopping_guide_page():
        return render_template("guide.html")

    @app.get("/map")
    def store_map_page():
        return render_template("store_map.html")

    @app.get("/assets/layout-tools.js")
    def layout_tools_script():
        return send_from_directory(Path(__file__).parent / "wxapp" / "utils", "layout-tools.js")

    @app.get("/assets/store-model.js")
    def store_model_renderer():
        return send_from_directory(Path(__file__).parent / "wxapp" / "utils", "store-model.js")

    @app.get("/api/store-map")
    def api_store_map():
        try:
            layout, revision = get_saved_layout(database)
            return jsonify({**build_store_map(database.list_admin_products(False), layout), "revision": revision})
        except (OSError, ValueError) as exc:
            return api_error("地图布局配置无效，请联系商家检查", "INVALID_STORE_MAP", 503)

    @app.get("/map/edit")
    def store_editor_page():
        return render_template("store_editor.html")

    @app.put("/api/admin/store-layout")
    def api_save_store_layout():
        if request.content_length and request.content_length > 512000:
            return api_error("布局文件过大", "INVALID_LAYOUT", 413)
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return api_error("请提交布局和版本号", "INVALID_LAYOUT", 400)
        try:
            layout, revision = save_layout(database, payload.get("layout"), payload.get("revision"))
            return jsonify({"layout": layout, "revision": revision})
        except LayoutConflict as exc:
            return api_error(str(exc), "LAYOUT_CONFLICT", 409)
        except ValueError as exc:
            return api_error(str(exc), "INVALID_LAYOUT", 400)

    @app.get("/demo/rag")
    @app.get("/knowledge")
    def knowledge_page():
        return render_template("knowledge.html")

    @app.get("/api/admin/knowledge")
    def api_knowledge_list():
        return jsonify({"documents": list_documents(database)})

    @app.post("/api/admin/knowledge")
    @app.put("/api/admin/knowledge/<int:document_id>")
    def api_knowledge_save(document_id=None):
        if request.content_length and request.content_length > 100000:
            return api_error("资料过大", "INVALID_KNOWLEDGE", 413)
        try:
            result = save_document(database, request.get_json(silent=True), document_id)
            return jsonify({"id": result, "documents": list_documents(database)})
        except ValueError as exc:
            return api_error(str(exc), "INVALID_KNOWLEDGE", 400)

    @app.delete("/api/admin/knowledge/<int:document_id>")
    def api_knowledge_delete(document_id):
        if not delete_document(database, document_id):
            return api_error("资料不存在", "NOT_FOUND", 404)
        return jsonify({"ok": True})

    @app.post("/api/shopping/plan")
    def api_shopping_plan():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return api_error("请提交购物目的", "INVALID_REQUEST", 400)
        try:
            if type(payload.get("use_knowledge", True)) is not bool:
                raise ValueError("知识库开关必须为布尔值")
            plan = build_shopping_plan(payload.get("purpose"), database.list_admin_products(False), get_deepseek_service(), list_documents(database) if payload.get("use_knowledge", True) else None)
        except ValueError as exc:
            return api_error(str(exc), "INVALID_PURPOSE", 400)
        return jsonify(plan)

    @app.get("/api/orders")
    def api_orders():
        user = current_user()
        return jsonify({"orders": database.list_orders(10, user_id=user["id"])})

    @app.get("/api/orders/<order_number>")
    def api_order_detail(order_number):
        user = current_user()
        order = database.get_order(order_number, user_id=user["id"])
        if order is None:
            return api_error("order not found", "ORDER_NOT_FOUND", 404)
        return jsonify({"order": order})

    @app.get("/api/admin/overview")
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
            actions.append({
                "key": "low_stock",
                "level": "warning",
                "title": f"{overview['low_stock_count']} 个商品库存预警",
                "detail": "建议查看库存并及时补货",
                "target": "inventory",
            })
        if pending_orders:
            actions.append({
                "key": "pending_orders",
                "level": "warning",
                "title": f"{len(pending_orders)} 笔订单待支付",
                "detail": "可进入销售订单查看订单状态",
                "target": "orders",
            })
        if not device_online:
            actions.append({
                "key": "device_offline",
                "level": "danger",
                "title": "视觉识别终端未在线",
                "detail": "请检查 CanMV 串口和设备心跳",
                "target": "device",
            })
        return jsonify({
            "overview": overview,
            "actions": actions,
            "overview_meta": {
                "scope": "今日已支付订单",
                "device_online": device_online,
                "date": overview["date"],
                "generated_at": datetime.now().isoformat(timespec="seconds"),
                "data_sources": ["已支付订单", "库存流水", "会员账户", "终端心跳"],
            },
        })

    @app.get("/api/admin/users")
    def api_admin_users():
        try:
            limit = int(request.args.get("limit", 100))
        except (TypeError, ValueError):
            return api_error("limit must be an integer", "INVALID_REQUEST", 400)
        return jsonify({"users": database.list_users(limit, request.args.get("q"))})

    @app.post("/api/admin/users")
    def api_admin_create_user():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict): return api_error("请提交账号资料", "INVALID_USER", 400)
        role = payload.get("role", "user")
        if role not in ("user", "merchant", "admin"): return api_error("角色无效", "INVALID_ROLE", 400)
        try:
            result = database.register_user(payload.get("username"), payload.get("nickname"), payload.get("password"), payload.get("phone"))
            user = database.set_user_role(result["user"]["id"], role)
            database.revoke_user_sessions(user["id"])
            return jsonify({"user": user}), 201
        except ValueError as exc:
            return api_error(str(exc), "INVALID_USER", 400)

    @app.put("/api/admin/users/<int:user_id>/role")
    def api_admin_user_role(user_id):
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict): return api_error("请提交角色", "INVALID_ROLE", 400)
        if user_id == authenticated_user()["id"]:
            return api_error("不能修改自己的角色，请由另一位管理员操作", "ROLE_CONFLICT", 409)
        try:
            user = database.set_user_role(user_id, payload.get("role"))
            return jsonify({"user": user})
        except ValueError as exc:
            return api_error(str(exc), "ROLE_CONFLICT", 409)

    @app.get("/api/admin/users/<int:user_id>")
    def api_admin_user_detail(user_id):
        user = database.get_user_any(user_id)
        if user is None:
            return api_error("用户不存在", "USER_NOT_FOUND", 404)
        return jsonify({
            "user": user,
            "orders": database.list_orders(20, user_id=user_id),
            "redemptions": database.list_user_redemptions(user_id, 20),
            "points_ledger": database.list_points_ledger(user_id, 20),
        })

    @app.post("/api/admin/users/<int:user_id>/deactivate")
    def api_admin_deactivate_user(user_id):
        try:
            user = database.deactivate_user(user_id)
        except ValueError as exc:
            return api_error(str(exc), "ACCOUNT_CONFLICT", 409)
        return jsonify({"user": user})

    @app.post("/api/admin/users/<int:user_id>/activate")
    def api_admin_activate_user(user_id):
        try:
            user = database.activate_user(user_id)
        except ValueError as exc:
            return api_error(str(exc), "ACCOUNT_CONFLICT", 409)
        return jsonify({"user": user})

    @app.get("/api/admin/members/overview")
    def api_admin_members_overview():
        users = database.list_users(500)
        return jsonify({
            "summary": {
                "user_count": len(users),
                "member_count": sum(user["active"] for user in users),
                "points_total": sum(user["points"] for user in users),
            },
            "users": users if authenticated_user()["role"] == "admin" else [],
            "gifts": database.list_gifts(include_inactive=True),
        })

    @app.get("/api/admin/gifts")
    def api_admin_list_gifts():
        return jsonify({"gifts": database.list_gifts(include_inactive=True)})

    @app.post("/api/admin/gifts")
    def api_admin_create_gift():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return api_error("request body must be an object", "INVALID_REQUEST", 400)
        try:
            gift = database.create_gift(
                payload.get("gift_code"), payload.get("name"), payload.get("description"),
                payload.get("points_cost"), payload.get("stock_quantity", 0),
            )
        except ValueError as exc:
            return api_error(str(exc), "INVALID_GIFT", 400)
        return jsonify({"gift": gift}), 201

    @app.put("/api/admin/gifts/<int:gift_id>")
    def api_admin_update_gift(gift_id):
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return api_error("request body must be an object", "INVALID_REQUEST", 400)
        try:
            gift = database.update_gift(gift_id, **payload)
        except ValueError as exc:
            status = 404 if str(exc) == "礼品不存在" else 400
            return api_error(str(exc), "GIFT_NOT_FOUND" if status == 404 else "INVALID_GIFT", status)
        return jsonify({"gift": gift})

    @app.post("/api/admin/gifts/<int:gift_id>/<action>")
    def api_admin_set_gift_active(gift_id, action):
        if action not in {"disable", "enable"}:
            return api_error("礼品状态操作无效", "INVALID_REQUEST", 400)
        try:
            gift = database.set_gift_active(gift_id, action == "enable")
        except ValueError as exc:
            return api_error(str(exc), "GIFT_NOT_FOUND", 404)
        return jsonify({"gift": gift})

    @app.post("/api/admin/gifts/<int:gift_id>/stock")
    def api_admin_adjust_gift_stock(gift_id):
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return api_error("request body must be an object", "INVALID_REQUEST", 400)
        try:
            gift = database.adjust_gift_stock(gift_id, payload.get("change_quantity"))
        except (TypeError, ValueError) as exc:
            return api_error(str(exc), "INVENTORY_CONFLICT", 409)
        return jsonify({"gift": gift})

    @app.get("/api/admin/products")
    def api_admin_products():
        include_inactive = request.args.get("include_inactive", "1") not in {"0", "false"}
        return jsonify({"products": database.list_admin_products(include_inactive)})

    @app.post("/api/admin/products")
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
                **{field: payload[field] for field in ("category", "unit", "purpose_tags", "description", "zone", "shelf", "level") if field in payload},
            )
        except ValueError as exc:
            return api_error(str(exc), "INVALID_PRODUCT", 400)
        return jsonify({"product": product}), 201

    @app.put("/api/admin/products/<int:product_id>")
    def api_admin_update_product(product_id):
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return api_error("request body must be an object", "INVALID_REQUEST", 400)
        try:
            product = database.update_product(product_id, **payload)
        except ValueError as exc:
            status = 404 if str(exc) == "商品不存在" else 400
            return api_error(str(exc), "PRODUCT_NOT_FOUND" if status == 404 else "INVALID_PRODUCT", status)
        return jsonify({"product": product})

    @app.post("/api/admin/products/<int:product_id>/disable")
    def api_admin_disable_product(product_id):
        try:
            product = database.set_product_active(product_id, False)
        except ValueError as exc:
            return api_error(str(exc), "PRODUCT_NOT_FOUND", 404)
        return jsonify({"product": product})

    @app.post("/api/admin/products/<int:product_id>/enable")
    def api_admin_enable_product(product_id):
        try:
            product = database.set_product_active(product_id, True)
        except ValueError as exc:
            return api_error(str(exc), "PRODUCT_NOT_FOUND", 404)
        return jsonify({"product": product})

    @app.get("/api/admin/inventory")
    def api_admin_inventory():
        try:
            limit = int(request.args.get("limit", 100))
            product_id = request.args.get("product_id")
            product_id = int(product_id) if product_id not in {None, ""} else None
            source = request.args.get("source") or None
            logs = database.list_all_inventory_logs(limit, product_id, source)
        except (TypeError, ValueError):
            return api_error("库存流水筛选参数无效", "INVALID_REQUEST", 400)
        return jsonify({
            "products": database.list_admin_products(include_inactive=False),
            "logs": logs,
        })

    @app.post("/api/admin/inventory/<int:product_id>/adjust")
    def api_admin_adjust_inventory(product_id):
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

    @app.get("/api/admin/inventory/logs")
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

    @app.get("/api/admin/orders")
    def api_admin_orders():
        status = request.args.get("status")
        if status not in {None, "pending", "paid"}:
            return api_error("订单状态无效", "INVALID_REQUEST", 400)
        try:
            limit = int(request.args.get("limit", 100))
        except (TypeError, ValueError):
            return api_error("limit must be an integer", "INVALID_REQUEST", 400)
        return jsonify({"orders": database.list_admin_orders(limit, status)})

    @app.get("/api/admin/orders/<order_number>")
    def api_admin_order_detail(order_number):
        order = database.get_order(order_number)
        if order is None:
            return api_error("order not found", "ORDER_NOT_FOUND", 404)
        return jsonify({"order": order})

    @app.get("/api/admin/analytics/sales")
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
            "sales_cents": sum(row["sales_cents"] for row in sales),
            "sales_display": database_format_money(
                sum(row["sales_cents"] for row in sales)
            ),
            "order_count": sum(row["order_count"] for row in sales),
            "item_count": sum(row["item_count"] for row in sales),
        }
        insights = []
        if summary["order_count"]:
            top = ranking[0] if ranking else None
            if top:
                insights.append({
                    "level": "positive",
                    "title": f"{top['name']}是当前区间销量最高商品",
                    "detail": f"售出 {top['quantity']} 件，销售额 {top['sales_display']}。",
                })
            low_stock_ranked = [
                stock_by_id[item["product_id"]]
                for item in ranking
                if item["product_id"] in stock_by_id
                and stock_by_id[item["product_id"]]["stock_quantity"]
                    <= stock_by_id[item["product_id"]]["stock_warning"]
            ]
            if low_stock_ranked:
                names = "、".join(item["name"] for item in low_stock_ranked[:3])
                insights.append({
                    "level": "warning",
                    "title": "热销商品中存在库存预警",
                    "detail": f"{names}已触及库存预警线，建议先查看库存流水。",
                })
            else:
                insights.append({
                    "level": "info",
                    "title": "当前热销商品库存正常",
                    "detail": "所选区间的销量排行商品暂未触及库存预警线。",
                })
            peak_band = max(
                time_distribution,
                key=lambda item: item["sales_cents"],
                default=None,
            )
            if peak_band and peak_band["sales_cents"] > 0:
                insights.append({
                    "level": "positive",
                    "title": f"成交高峰集中在 {peak_band['label']}",
                    "detail": f"该时段销售额 {peak_band['sales_display']}，共 {peak_band['order_count']} 笔订单。",
                })
        else:
            insights.append({
                "level": "info",
                "title": "所选区间暂无已支付订单",
                "detail": "暂时没有足够成交数据形成商品经营判断。",
            })
        return jsonify({
            "days": days,
            "sales": sales,
            "summary": summary,
            "ranking": ranking,
            "insights": insights,
            "scope": "仅统计已支付订单",
            "time_distribution": time_distribution,
            "period": {
                "start": (datetime.now().date() - timedelta(days=days - 1)).isoformat(),
                "end": datetime.now().date().isoformat(),
                "days": days,
            },
            "generated_at": datetime.now().isoformat(timespec="seconds"),
        })

    @app.get("/api/admin/analytics/ranking")
    def api_admin_product_ranking():
        try:
            limit = int(request.args.get("limit", 10))
            days = int(request.args.get("days", 7))
        except (TypeError, ValueError):
            return api_error("分析参数必须是整数", "INVALID_REQUEST", 400)
        days = max(1, min(days, 90))
        return jsonify({
            "days": days,
            "ranking": database.get_product_ranking(limit, days),
        })

    @app.get("/api/admin/ai/brief")
    def api_admin_ai_brief():
        context = build_merchant_ai_context(database, runtime)
        source = "deepseek"
        fallback_reason = None
        try:
            analysis = get_deepseek_service().analyze_merchant(
                "生成今日经营简报，重点说明销售表现、库存风险和可执行建议。",
                context,
            )
        except DeepSeekConfigurationError:
            source = "local"
            fallback_reason = "DeepSeek 未配置，已使用本地经营分析"
            analysis = build_local_merchant_analysis("生成今日经营简报", context)
        except DeepSeekRequestError:
            source = "local"
            fallback_reason = "DeepSeek 暂时不可用，已使用本地经营分析"
            analysis = build_local_merchant_analysis("生成今日经营简报", context)
        return jsonify({
            "analysis": analysis,
            "source": source,
            "readonly": True,
            "fallback_reason": fallback_reason,
            "generated_at": context["generated_at"],
        })

    @app.post("/api/admin/ai/query")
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
        return jsonify({
            "analysis": analysis,
            "source": source,
            "readonly": True,
            "fallback_reason": fallback_reason,
            "generated_at": context["generated_at"],
        })

    @app.post("/api/admin/device/bind")
    def api_bind_device_user():
        payload = request.get_json(silent=True)
        user_id = payload.get("user_id") if isinstance(payload, dict) else None
        if type(user_id) is not int or not database.get_user(user_id):
            return api_error("请指定有效用户", "INVALID_USER", 400)
        with runtime.lock:
            runtime._active_user_id = user_id
            runtime._device_bound = True
        return jsonify({"bound_user_id": user_id})

    @app.post("/api/cart/device/bind")
    def api_claim_device():
        user = current_user()
        if app.extensions["serial_reader"] is None:
            return api_error("当前为无硬件 Demo，可用模拟识别加购；连接硬件请使用真机启动器或 --hardware", "HARDWARE_DISABLED", 409)
        with runtime.lock:
            bound = database.get_user(runtime._active_user_id) if runtime._device_bound else None
            if bound and bound["id"] != user["id"]:
                return api_error("设备正由其他账号使用，请先由该账号释放，或由管理员重新分配", "DEVICE_BUSY", 409)
            runtime._active_user_id = user["id"]
            runtime._device_bound = True
            return jsonify(add_server_identity(runtime.get_state()))

    @app.post("/api/cart/device/release")
    def api_release_device():
        user = current_user()
        with runtime.lock:
            if runtime._device_bound and runtime._active_user_id != user["id"]:
                return api_error("只能释放当前账号绑定的设备", "DEVICE_BUSY", 409)
            runtime._active_user_id = DEFAULT_USER_ID
            runtime._device_bound = False
            return jsonify(add_server_identity(runtime.get_state()))

    @app.get("/api/admin/device")
    def api_admin_device():
        state = runtime.get_state()
        payload = build_admin_device_monitor(state["device"], get_video_status())
        payload["message"] = state["message"]
        return apply_no_cache(jsonify(payload))

    return app


if __name__ == "__main__":
    app = None
    try:
        app = create_app(start_serial=True, start_video=True, require_user_auth=True)
        print(f"Smart Cart backend: {Path(__file__).resolve()} [{APP_BUILD_ID}]")
        app.run(host="0.0.0.0", port=5000, debug=False, threaded=True)
    finally:
        if app is not None:
            cleanup_video_receiver = app.extensions.get("cleanup_video_receiver")
            if cleanup_video_receiver is not None:
                cleanup_video_receiver()
