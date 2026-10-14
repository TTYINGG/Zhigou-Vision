"""Account-scoped shopping operations and read-only assistance; no device runtime."""
import os
import re
import secrets
import threading
import time
from datetime import datetime
from zhigou.api.http import g, has_request_context
from zhigou.infrastructure.database import DEFAULT_USER_ID, format_money as database_format_money
from zhigou.infrastructure.deepseek_service import DeepSeekService
from zhigou.domain.voice import normalize_voice_text
from zhigou.infrastructure.voice_services import BaiduVoiceService

APP_BUILD_ID = "zhigou-software-v3"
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
                "销售、库存和采购任务数据，不会直接修改业务数据。"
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
        f"我已按“{query}”读取今日经营、近7天销售、库存和采购任务数据。"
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


def apply_no_cache(response):
    response.headers["Cache-Control"] = "no-store, max-age=0"
    return response


class CartRuntime:
    """Request identity stays in request context; background services never choose a shopper."""
    VOICE_CONFIRMATION_TTL_SECONDS = 90.0

    def __init__(self,database,clock=time.monotonic):
        self.database=database
        self.clock=clock
        self.lock=threading.RLock()
        self.voice_confirmations={}
        self._active_user_id=DEFAULT_USER_ID
        self.message='从商品目录选择商品，或创建采购任务。'

    @property
    def mode(self):return 'shopping'

    def checkout(self,checkout_token=None):
        with self.lock:
            existing=self.database.get_order_by_checkout_token(checkout_token,user_id=self.active_user_id)
            order=existing or self.database.checkout(checkout_token,user_id=self.active_user_id)
            self.message='订单已创建，请完成演示支付。'
            return {**self._state_payload(),'order':order}

    def pay_order(self,order_number,payment_method):
        with self.lock:
            order=self.database.pay_order(order_number,payment_method,user_id=self.active_user_id)
            if order is None:raise LookupError('order not found')
            self.message='演示支付已完成。'
            return {**self._state_payload(),'order':order}

    def clear_cart(self):
        with self.lock:
            self.database.clear_cart(user_id=self.active_user_id)
            self.message='购物车已清空。'
            return self._state_payload()

    def _state_payload(self,ignored=False,cart=None,user_id=None):
        uid=user_id or self.active_user_id
        return {'mode':'shopping','message':self.message,
                'cart':cart if cart is not None else self.database.get_cart(uid),
                'orders':self.database.list_orders(5,user_id=uid),'user':self.database.get_user(uid)}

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


    def decrement_cart_item(self, product_id, quantity=1):
        with self.lock:
            cart = self.database.decrement_cart_item(
                product_id, quantity, user_id=self.active_user_id
            )
            self.message = "商品数量已减少。"
            return self._state_payload(cart=cart)


    def remove_cart_item(self, product_id):
        with self.lock:
            cart = self.database.remove_cart_item(
                product_id, user_id=self.active_user_id
            )
            self.message = "商品已移除。"
            return self._state_payload(cart=cart)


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
