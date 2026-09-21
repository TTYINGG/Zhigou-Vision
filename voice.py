import re


SUPPORTED_INTENTS = {
    "cart_summary": (
        "现在购物车里有什么",
        "现在购物车里面有什么",
        "购物车里有什么",
        "当前购物车有什么",
    ),
    "cart_total": (
        "总价多少",
        "一共多少钱",
        "多少钱",
        "购物车多少钱",
        "购物车总价",
    ),
    "order_summary": (
        "我的订单",
        "查看订单",
        "查询订单",
        "订单状态",
    ),
    "clear_cart": (
        "清空购物车",
    ),
    "checkout": (
        "帮我结算",
        "结算",
        "下单",
    ),
    "device_status": (
        "当前设备状态",
        "设备状态",
        "有没有连接",
    ),
}

INTENT_PRECEDENCE = (
    "remove_item",
    "clear_cart",
    "checkout",
    "cart_total",
    "cart_summary",
    "device_status",
)

CLEAR_CART_VERBS = ("清空", "清掉", "删掉", "删除", "移除")
CLEAR_CART_TARGETS = ("购物车", "商品", "东西", "物品")
TARGETED_MUTATION_VERBS = ("删除", "移除", "删掉", "去掉", "减少", "减掉")
TARGETED_ITEM_MARKERS = (
    "最贵",
    "价格最高",
    "最高价",
    "最便宜",
    "价格最低",
    "最低价",
)
MUTATION_NEGATIONS = (
    "不",
    "别",
    "勿",
    "不能",
    "不想",
    "取消",
    "不用",
    "无需",
    "禁止",
    "没",
    "没有",
    "没必要",
)
CHECKOUT_COMMAND_PATTERNS = (
    re.compile(
        r"^(?:请|可以|现在|马上|立即)?"
        r"(?:帮我|给我|我要)?"
        r"(?:结算|买单|付款|支付|下单)"
        r"(?:一下|吧|吗|呢|呀|啊|啦)?$"
    ),
)
CART_TOTAL_KEYWORDS = (
    "总价",
    "一共多少钱",
    "总共多少钱",
    "购物车多少钱",
    "购物车总价",
    "合计",
    "付多少钱",
)
CART_SUMMARY_TARGETS = ("购物车", "商品", "东西", "物品")
CART_SUMMARY_QUESTION_WORDS = ("有什么", "有啥", "哪些", "哪一些")
CART_SUMMARY_PHRASES = (
    "买了哪些东西",
    "买了什么",
    "买了啥",
    "装了什么",
    "装了啥",
    "买了哪几样",
    "都有些什么",
)
CART_SUMMARY_BLOCKED_TRANSCRIPT = "清楚购物车里有什么"
DEVICE_SUBJECTS = ("设备", "开发板", "单片机", "K230")
DEVICE_STATUS_WORDS = ("状态", "连上", "连接", "在线", "离线", "有没有连接")


def normalize_voice_text(text):
    text = (text or "").strip()
    text = re.sub(r"[`？?！！!。,，、]+$", "", text)
    return re.sub(r"\s+", "", text)


def _contains_any(text, keywords):
    return any(normalize_voice_text(keyword) in text for keyword in keywords)


def _has_mutation_negation(text):
    return _contains_any(text, MUTATION_NEGATIONS)


def _matches_clear_cart(text):
    if _has_mutation_negation(text):
        return False
    if _matches_targeted_item_mutation(text):
        return False
    return _contains_any(text, CLEAR_CART_VERBS) and _contains_any(text, CLEAR_CART_TARGETS)


def _matches_targeted_item_mutation(text):
    if _has_mutation_negation(text):
        return False
    return _contains_any(text, TARGETED_MUTATION_VERBS) and _contains_any(
        text, TARGETED_ITEM_MARKERS
    )


def _matches_checkout(text):
    if _has_mutation_negation(text):
        return False
    return any(pattern.fullmatch(text) for pattern in CHECKOUT_COMMAND_PATTERNS)


def _matches_cart_total(text):
    return _contains_any(text, CART_TOTAL_KEYWORDS)


def _matches_cart_summary(text):
    if text == CART_SUMMARY_BLOCKED_TRANSCRIPT:
        return False
    if _contains_any(text, CART_SUMMARY_PHRASES):
        return True
    return _contains_any(text, CART_SUMMARY_TARGETS) and _contains_any(
        text, CART_SUMMARY_QUESTION_WORDS
    )


def _matches_device_status(text):
    return _contains_any(text, DEVICE_SUBJECTS) and _contains_any(text, DEVICE_STATUS_WORDS)


def _matches_order_summary(text):
    if "订单" not in text:
        return False
    return text == "订单" or _contains_any(
        text,
        ("我的", "查看", "查询", "状态", "最近", "待支付", "已支付", "有哪些"),
    )


INTENT_MATCHERS = {
    "remove_item": _matches_targeted_item_mutation,
    "clear_cart": _matches_clear_cart,
    "checkout": _matches_checkout,
    "cart_total": _matches_cart_total,
    "cart_summary": _matches_cart_summary,
    "order_summary": _matches_order_summary,
    "device_status": _matches_device_status,
}


def resolve_voice_intent(text):
    normalized = normalize_voice_text(text)
    if not normalized:
        return None

    for intent, aliases in SUPPORTED_INTENTS.items():
        if normalized in {normalize_voice_text(alias) for alias in aliases}:
            return intent

    for intent in INTENT_PRECEDENCE:
        if INTENT_MATCHERS[intent](normalized):
            return intent
    return None


def format_cart_summary(cart):
    items = [item for item in cart.get("items", []) if int(item.get("quantity", 0)) > 0]
    if not items:
        return format_total_summary(cart)
    parts = [f"{item['name']}{item['quantity']}个" for item in items]
    return f"当前购物车有{'、'.join(parts)}，总价{cart.get('total_display', '¥0.00')}。"


def format_total_summary(cart):
    item_count = int(cart.get("item_count", 0) or 0)
    total_display = cart.get("total_display", "¥0.00")
    if item_count <= 0:
        return f"当前购物车为空，总价{total_display}。"
    return f"当前购物车共{item_count}件，总价{total_display}。"


def format_device_summary(state):
    device = state.get("device", {})
    port = device.get("port") or "未知端口"
    if device.get("responsive") is False:
        return f"设备当前无响应，端口{port}。"
    if device.get("connected"):
        return f"设备在线，端口{port}。"
    return "设备当前离线。"


def format_order_summary(orders):
    orders = list(orders or [])
    if not orders:
        return "当前还没有订单。"
    parts = []
    for order in orders[:5]:
        status = order.get("order_status_display") or order.get("payment_status_display") or "处理中"
        parts.append(
            f"{order.get('order_number', '未知订单')}：{status}，"
            f"{order.get('item_count', 0)}件，{order.get('total_display', '¥0.00')}"
        )
    return "最近订单：" + "；".join(parts) + "。"


def format_checkout_summary(order):
    return (
        f"结算成功，订单号{order['order_number']}，"
        f"共{order['item_count']}件，合计{order['total_display']}。"
    )
