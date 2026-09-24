import pytest

from zhigou.domain.voice import (
    format_cart_summary,
    format_checkout_summary,
    format_device_summary,
    format_total_summary,
    normalize_voice_text,
    resolve_voice_intent,
)


def test_normalize_voice_text_strips_noise():
    assert normalize_voice_text("  现在购物车里有什么？  ") == "现在购物车里有什么"
    assert normalize_voice_text("总价多少！！") == "总价多少"


@pytest.mark.parametrize("particle", ["吗", "呢", "呀", "啊", "啦"])
def test_normalize_voice_text_keeps_modal_particles(particle):
    assert normalize_voice_text(f" 可以帮我买单{particle}？ ") == f"可以帮我买单{particle}"


@pytest.mark.parametrize(
    "text,intent",
    [
        ("现在购物车里有什么", "cart_summary"),
        ("现在购物车里面有什么", "cart_summary"),
        ("总价多少", "cart_total"),
        ("清空购物车", "clear_cart"),
        ("帮我结算", "checkout"),
        ("当前设备状态", "device_status"),
    ],
)
def test_resolve_voice_intent_recognizes_supported_commands(text, intent):
    assert resolve_voice_intent(text) == intent


@pytest.mark.parametrize(
    "text,intent",
    [
        ("帮我看看购物车现在有啥呀", "cart_summary"),
        ("我都买了哪些东西", "cart_summary"),
        ("这些东西总共要付多少钱", "cart_total"),
        ("把购物车里面的东西清掉", "clear_cart"),
        ("可以帮我买单吗", "checkout"),
        ("开发板现在连上了吗", "device_status"),
        ("清空商品", "clear_cart"),
        ("把东西删掉", "clear_cart"),
        ("请帮我付款", "checkout"),
        ("现在帮我结算一下", "checkout"),
    ],
)
def test_resolve_voice_intent_supports_flexible_phrases(text, intent):
    assert resolve_voice_intent(text) == intent


@pytest.mark.parametrize(
    "text",
    [
        "帮我删除最贵的商品",
        "把价格最高的去掉",
        "移除最便宜的东西",
    ],
)
def test_resolve_voice_intent_keeps_ranked_item_deletion_out_of_clear_cart(text):
    assert resolve_voice_intent(text) == "remove_item"


@pytest.mark.parametrize(
    "text",
    [
        "看下购物车有啥",
        "都有哪些商品",
        "我买了什么",
        "购物车有啥",
        "我都买了啥",
        "购物车装了什么",
        "我不清楚购物车里有什么",
        "购物车里装了啥",
        "我买了哪几样",
        "购物车都有些什么",
    ],
)
def test_resolve_voice_intent_recognizes_nearby_summary_phrases(text):
    assert resolve_voice_intent(text) == "cart_summary"


@pytest.mark.parametrize("text", ["帮我结算", "结算", "下单"])
def test_resolve_voice_intent_preserves_exact_checkout_aliases(text):
    assert resolve_voice_intent(text) == "checkout"


@pytest.mark.parametrize(
    "text",
    [
        "支付宝",
        "支付方式有哪些",
        "我不买了帮我结算",
        "别帮我付款",
        "请勿结算",
        "不能帮我结算",
        "帮我看看支付状态",
        "查询支付记录",
        "帮我查看支付密码",
        "可以看看支付功能吗",
    ],
)
def test_resolve_voice_intent_rejects_unsafe_checkout_phrases(text):
    assert resolve_voice_intent(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "不要清空购物车",
        "不清空购物车",
        "别删掉购物车里的东西",
        "请勿清空购物车",
        "我不想清空购物车",
        "没必要清空购物车",
    ],
)
def test_resolve_voice_intent_rejects_negated_clear_cart_phrases(text):
    assert resolve_voice_intent(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "我不买了",
        "不要了",
        "清楚购物车里有什么",
        "清空",
        "删掉吗",
        "购物车里的东西",
        "",
        "   ",
        "今天天气怎么样",
        "K230好像还行",
    ],
)
def test_resolve_voice_intent_rejects_unsafe_or_unrelated_text(text):
    assert resolve_voice_intent(text) is None


def test_format_cart_summary_lists_items_and_total():
    cart = {
        "items": [
            {"name": "苹果", "quantity": 2},
            {"name": "香蕉", "quantity": 1},
        ],
        "total_display": "¥9.80",
    }
    assert format_cart_summary(cart) == "当前购物车有苹果2个、香蕉1个，总价¥9.80。"


def test_format_total_summary_handles_empty_cart():
    assert format_total_summary({"total_display": "¥0.00", "item_count": 0}) == "当前购物车为空，总价¥0.00。"


def test_format_device_summary_mentions_port_and_online_state():
    state = {"device": {"connected": True, "port": "COM3"}}
    assert format_device_summary(state) == "设备在线，端口COM3。"


def test_format_device_summary_reports_a_stale_device_as_offline():
    state = {"device": {"connected": True, "responsive": False, "port": "COM3"}}

    assert format_device_summary(state) == "设备当前无响应，端口COM3。"


def test_format_checkout_summary_mentions_order_number_and_total():
    order = {"order_number": "SC-20260728-123456-000001", "total_display": "¥12.00", "item_count": 3}
    assert format_checkout_summary(order) == "结算成功，订单号SC-20260728-123456-000001，共3件，合计¥12.00。"
