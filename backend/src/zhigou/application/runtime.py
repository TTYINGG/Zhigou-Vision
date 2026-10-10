import atexit
import json
import os
import re
import secrets
import threading
import time
from collections import deque
from datetime import datetime
from urllib.parse import urlparse

import serial
from serial.tools import list_ports

from zhigou.api.http import g, has_request_context
from zhigou.infrastructure.camera_frames import (
    CAMERA_HEADER_PREFIX,
    CameraFrameError,
    CameraFrameStore,
    parse_camera_frame_line,
    parse_camera_header,
    validate_camera_frame,
)
from zhigou.infrastructure.database import (
    DEFAULT_USER_ID,
)
from zhigou.infrastructure.database import (
    format_money as database_format_money,
)
from zhigou.infrastructure.deepseek_service import (
    DeepSeekService,
)

# Legacy QR messages remain readable so existing databases and old clients do
# not break. The current K230 firmware emits visual scan_event messages only.
from zhigou.infrastructure.qr_codes import RecentQrEvents, parse_qr_payload
from zhigou.domain.voice import (
    normalize_voice_text,
)
from zhigou.infrastructure.voice_services import (
    BaiduVoiceService,
)

_serial_reader_lock = threading.Lock()
_active_serial_reader = None
APP_BUILD_ID = "smart-cart-fastapi-v2"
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
USER_QUERY_HELP_TEXT = (
    "我可以帮你查询商品价格、管理购物车、查看订单和办理结算。请换一种说法试试。"
)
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
USER_ACTION_KEYWORDS = (
    "清空",
    "删除",
    "移除",
    "删掉",
    "去掉",
    "减少",
    "结算",
    "下单",
    "支付",
    "付款",
)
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

    if normalize_voice_text(text) in {
        "多少钱",
        "多钱",
        "总价多少",
        "一共多少钱",
        "总共多少钱",
    }:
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
        "cancelled": sum(
            1 for order in orders if order.get("order_status") == "cancelled"
        ),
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
            "evidence": [
                "助手身份：小智经营顾问",
                "模型服务：DeepSeek API / deepseek-chat",
                "权限：只读分析",
            ],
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
        findings.append(f"当前累计销量最高的是{top['name']}，已售{top['quantity']}件。")
    else:
        findings.append("当前没有已支付订单，暂时无法判断热销商品。")
    peak_band = max(
        time_distribution, key=lambda item: item["sales_cents"], default=None
    )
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
        recommendations.append(
            "当前没有商品触及库存预警线，建议继续观察近7天销量变化。"
        )
    if context["slow_movers"]:
        names = "、".join(item["name"] for item in context["slow_movers"][:3])
        recommendations.append(
            f"{names}暂无已支付销售记录；数据量不足时应继续观察，不建议立即下架。"
        )

    headline = (
        "库存需要关注"
        if low_stock
        else ("今日经营已有进展" if today["order_count"] else "今日暂未产生销售")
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
        alerts.append(
            {
                "code": code,
                "level": level,
                "title": title,
                "detail": detail,
            }
        )

    if not online:
        add_alert(
            "DEVICE_OFFLINE",
            "critical",
            "终端离线",
            "超过心跳响应时间，请检查 USB 串口连接。",
        )
    else:
        if not device.get("wifi_connected"):
            add_alert(
                "WIFI_DISCONNECTED",
                "warning",
                "WiFi 未连接",
                "实时画面可能不可用，请检查终端网络。",
            )
        if not device.get("camera_enabled"):
            add_alert(
                "CAMERA_UNAVAILABLE",
                "critical",
                "摄像头异常",
                "终端心跳报告摄像头未启用。",
            )
        if not device.get("inference_ok"):
            add_alert(
                "INFERENCE_UNAVAILABLE",
                "critical",
                "视觉推理异常",
                "终端心跳报告推理未就绪。",
            )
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
            if (
                isinstance(quantity, bool)
                or not isinstance(quantity, int)
                or quantity < 0
            ):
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
        if (
            isinstance(uptime_ms, bool)
            or not isinstance(uptime_ms, int)
            or uptime_ms < 0
        ):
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
                raise ValueError(
                    "heartbeat wifi_status must be a number, boolean, or null"
                )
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
                if isinstance(value, bool) or not isinstance(value, int) or value < 0:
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
        self._modes = {}
        self._physical_mode = "shopping"
        self._simulator_snapshots = {}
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
        self._device_owner_session = None
        self.require_device_binding = False
        self.lock = threading.RLock()

    @property
    def active_user_id(self):
        if has_request_context():
            return getattr(g, "cart_user_id", DEFAULT_USER_ID)
        return self._active_user_id

    @active_user_id.setter
    def active_user_id(self, value):
        if has_request_context():
            g.cart_user_id = value
        else:
            self._active_user_id = value

    def set_active_user(self, user_id):
        with self.lock:
            self.active_user_id = int(user_id or DEFAULT_USER_ID)

    def get_active_user_id(self):
        with self.lock:
            return self.active_user_id

    @property
    def mode(self):
        if self._device_bound and self.active_user_id == self._active_user_id:
            return self._physical_mode
        return self._modes.get(self.active_user_id, "shopping")

    @mode.setter
    def mode(self, value):
        if self._device_bound and self.active_user_id == self._active_user_id:
            self._physical_mode = value
            return
        self._modes[self.active_user_id] = value

    def _cart_snapshot(self, user_id=None):
        user_id = self.active_user_id if user_id is None else user_id
        if not has_request_context() or (self._device_bound and user_id == self._active_user_id):
            return self.device
        return self._simulator_snapshots.setdefault(
            user_id, {"last_snapshot": {}, "last_snapshot_source": None}
        )

    def _validate_device_binding(self):
        if self._device_bound and (
            not self.database.get_user(self._active_user_id)
            or (self._device_owner_session is not None and not self.database.is_valid_session_digest(
                self._active_user_id, self._device_owner_session
            ))
        ):
            tasks = getattr(self, "shopping_tasks", None)
            if tasks:
                tasks.close_rounds("session_invalid", uid=self._active_user_id, device_only=True)
            self._device_bound = False
            self._device_owner_session = None

    def hardware_cart_ready(self):
        self._validate_device_binding()
        if not self.require_device_binding:
            return True
        if self._device_bound and self.database.get_user(self._active_user_id):
            return True
        self._device_bound = False
        self.message = "请在购物车页面连接识别设备，再将商品移出镜头后重新放入。"
        return False

    def device_binding_for(self, user_id, session_id=None):
        self._validate_device_binding()
        if not self._device_bound:
            return "unbound"
        if self._active_user_id != user_id:
            return "busy"
        if self._device_owner_session is not None and self._device_owner_session != session_id:
            return "busy"
        return "mine"

    def process_snapshot(self, items, source="serial", port=None):
        if not isinstance(items, dict):
            raise ValueError("items must be an object")

        normalized_items = {}
        for label, quantity in items.items():
            if not isinstance(label, str) or not label:
                raise ValueError("product labels must be non-empty strings")
            if (
                isinstance(quantity, bool)
                or not isinstance(quantity, int)
                or quantity < 0
            ):
                raise ValueError("product quantities must be non-negative integers")
            normalized_items[label] = quantity

        with self.lock:
            self._validate_device_binding()
            if source != "serial" and self._device_bound and self.active_user_id == self._active_user_id:
                raise ValueError("请先释放识别设备，再使用模拟识别")
            if source == "serial":
                self.device["connected"] = True
                if port:
                    self.device["port"] = port
            snapshot = self._cart_snapshot()
            snapshot["last_snapshot"] = dict(normalized_items)
            self.device["last_seen_at"] = datetime.now().isoformat(timespec="seconds")
            snapshot["last_snapshot_source"] = source
            if source == "serial":
                self.device["error"] = None

            if source == "serial" and not self.hardware_cart_ready():
                return self._state_payload(ignored=True)

            tasks = getattr(self, "shopping_tasks", None)
            if source == "serial" and tasks and tasks.has_device_round(self._active_user_id):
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
            self._validate_device_binding()
            if source != "serial" and self._device_bound and self.active_user_id == self._active_user_id:
                raise ValueError("请先释放识别设备，再使用模拟识别")
            now = datetime.now().isoformat(timespec="seconds")
            if source == "serial":
                self.device["connected"] = True
                if port:
                    self.device["port"] = port
                self.device["error"] = None
            self.device["last_seen_at"] = now
            snapshot = self._cart_snapshot()
            snapshot["last_snapshot"] = {event["label"]: 1}
            snapshot["last_snapshot_source"] = (
                "scan_event" if source == "serial" else "http_scan_event"
            )

            if source == "serial" and not self.hardware_cart_ready():
                return self._state_payload(ignored=True)

            if self.scan_events.contains(event["event_id"]):
                return self._state_payload(ignored=True)
            tasks = getattr(self, "shopping_tasks", None)
            if source == "serial" and tasks and tasks.capture(self._active_user_id, self._device_owner_session, event):
                self.scan_events.remember(event["event_id"])
                self.message = "识别类别已进入任务核验队列，请确认具体 SKU。"
                return self._state_payload(ignored=False)

            if self.mode == "awaiting_clear":
                return self._state_payload(ignored=True)

            try:
                if source == "serial" and tasks:
                    result = tasks.legacy_scan(self._active_user_id, event)
                    if result is None:
                        return self._state_payload(ignored=True)
                else:
                    result = self.database.add_vision_item(event["label"], user_id=self.active_user_id)
            except ValueError:
                self.unknown_labels = [event["label"]]
                raise

            self.scan_events.remember(event["event_id"])
            self.unknown_labels = []
            self.message = f"Added {result['product']['name']} from a scan event."
            return self._state_payload(ignored=False, cart=result["cart"])

    def process_heartbeat(self, payload, port):
        with self.lock:
            previous_uptime = self.device.get("uptime_ms")
            tasks = getattr(self, "shopping_tasks", None)
            restarted = tasks.observe_heartbeat(payload["uptime_ms"]) if tasks else previous_uptime is not None and payload["uptime_ms"] < previous_uptime
            if restarted:
                self.scan_events = RecentScanEvents()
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

            if not self.hardware_cart_ready():
                return self._state_payload(ignored=True)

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
            cart = self.database.decrement_cart_item(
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
        snapshot = self._cart_snapshot()
        if snapshot["last_snapshot_source"] in {"serial", "http"} and any(
            quantity > 0 for quantity in snapshot["last_snapshot"].values()
        ):
            self.mode = "awaiting_clear"
            return (
                "Cart cleared. Remove all visible items before the next cart session."
            )
        self.mode = "shopping"
        return "Cart cleared. Ready for the next shopper."

    def checkout(self, checkout_token=None):
        with self.lock:
            self._validate_device_binding()
            existing_order = self.database.get_order_by_checkout_token(
                checkout_token, user_id=self.active_user_id
            )
            if existing_order is not None:
                payload = self._state_payload()
                payload["order"] = existing_order
                return payload

            if self.mode != "shopping":
                raise ValueError("checkout is only available in shopping mode")

            order = self.database.checkout(checkout_token, user_id=self.active_user_id)
            self.message = self._set_mode_after_cart_reset().replace(
                "Cart cleared.", "Order created. Complete demo payment.", 1
            )
            self.unknown_labels = []
            payload = self._state_payload()
            payload["order"] = order
            return payload

    def pay_order(self, order_number, payment_method):
        with self.lock:
            self._validate_device_binding()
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
                and self._cart_snapshot()["last_snapshot_source"] == "http"
            ):
                self.mode = "shopping"
                self._cart_snapshot()["last_snapshot"] = {}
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
            self._validate_device_binding()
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
            if values.get("connected") is False:
                tasks = getattr(self, "shopping_tasks", None)
                if tasks:
                    tasks.close_rounds("device_disconnected", device_only=True)
            self.device.update(values)
            return dict(self.device)

    def _state_payload(self, ignored=False, cart=None, user_id=None):
        user_id = user_id or self.active_user_id
        device = dict(self.device)
        session_id = getattr(g, "device_client_id", None) if has_request_context() else None
        device["cart_binding"] = self.device_binding_for(user_id, session_id)
        device.update(self._cart_snapshot(user_id))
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
                    with self.serial_factory(
                        port, self.baudrate, timeout=1
                    ) as connection:
                        active_connection = connection
                        with self._connection_lock:
                            self._active_connection = active_connection
                            self._active_port = port
                        self.runtime.update_device(
                            connected=True, port=port, error=None
                        )
                        while not self.stop_event.is_set():
                            line = connection.readline()
                            if not line:
                                continue

                            if line.startswith(
                                (CAMERA_HEADER_PREFIX + " ").encode("ascii")
                            ):
                                try:
                                    byte_length, checksum = parse_camera_header(line)
                                    jpeg_bytes = self._read_exact(
                                        connection, byte_length
                                    )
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
                                self.runtime.process_snapshot(
                                    items, source="serial", port=port
                                )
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
