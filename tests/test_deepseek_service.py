import io
import json

from zhigou.infrastructure.deepseek_service import DeepSeekService


class FakeResponse:
    def __init__(self, payload, status=200):
        self.payload = payload
        self.status = status

    def getcode(self):
        return self.status

    def read(self):
        return self.payload

    def close(self):
        pass


def test_deepseek_service_sends_compact_state_and_normalizes_json_response():
    requests = []
    payload = {
        "choices": [
            {
                "message": {
                    "content": json.dumps(
                        {
                            "intent": "remove_item",
                            "action": "remove_item",
                            "reply": "确认移除矿泉水吗？",
                            "target_label": "bottle",
                            "quantity": 1,
                        },
                        ensure_ascii=False,
                    )
                }
            }
        ]
    }

    def opener(request, timeout):
        requests.append((request, timeout))
        return FakeResponse(json.dumps(payload, ensure_ascii=False).encode("utf-8"))

    service = DeepSeekService(api_key="test-key", opener=opener)
    result = service.understand(
        "把矿泉水删掉",
        {
            "mode": "shopping",
            "cart": {
                "items": [
                    {
                        "recognition_label": "bottle",
                        "name": "矿泉水",
                        "quantity": 1,
                        "subtotal_display": "¥5.00",
                        "unit_price_display": "¥5.00",
                    }
                ],
                "item_count": 1,
                "total_display": "¥5.00",
            },
            "device": {"connected": True, "responsive": True},
        },
    )

    assert result["intent"] == "remove_item"
    assert result["action"] == "remove_item"
    assert result["target_label"] == "bottle"
    assert len(requests) == 1
    request_body = json.loads(requests[0][0].data.decode("utf-8"))
    assert request_body["model"] == "deepseek-chat"
    assert request_body["messages"][1]["content"].find("bottle") >= 0
    assert requests[0][0].headers["Authorization"] == "Bearer test-key"


def test_deepseek_service_rejects_untrusted_mutation_shape():
    service = DeepSeekService(api_key="test-key")
    result = service._normalize_result(
        {
            "intent": "checkout",
            "action": "clear_cart",
            "reply": "错误动作",
            "quantity": "not-a-number",
        }
    )

    assert result["intent"] == "checkout"
    assert result["action"] == "none"
    assert result["quantity"] == 1


def test_deepseek_service_analyzes_merchant_context_in_readonly_mode():
    requests = []
    payload = {
        "choices": [
            {
                "message": {
                    "content": json.dumps(
                        {
                            "response_type": "business_analysis",
                            "headline": "库存需要关注",
                            "reply": "矿泉水库存已经触及预警线。",
                            "findings": ["今日售出 3 件商品"],
                            "recommendations": ["建议优先补充矿泉水"],
                            "evidence": ["销售数据仅统计已支付订单"],
                        },
                        ensure_ascii=False,
                    )
                }
            }
        ]
    }

    def opener(request, timeout):
        requests.append((request, timeout))
        return FakeResponse(json.dumps(payload, ensure_ascii=False).encode("utf-8"))

    context = {
        "today": {"sales_display": "¥15.00", "item_count": 3},
        "inventory": [{"name": "矿泉水", "stock_quantity": 2, "low_stock": True}],
    }
    service = DeepSeekService(api_key="merchant-test-key", opener=opener)
    result = service.analyze_merchant("今天优先补什么商品？", context)

    assert result["headline"] == "库存需要关注"
    assert result["response_type"] == "business_analysis"
    assert result["recommendations"] == ["建议优先补充矿泉水"]
    assert len(requests) == 1
    request_body = json.loads(requests[0][0].data.decode("utf-8"))
    user_body = json.loads(request_body["messages"][1]["content"])
    assert user_body["business_context"] == context
    assert user_body["query"] == "今天优先补什么商品？"
    assert "只读模式" in request_body["messages"][0]["content"]
    assert "不得声称已经修改库存" in request_body["messages"][0]["content"]
    assert "assistant_info" in request_body["messages"][0]["content"]
    assert "当前调用的模型标识是 deepseek-chat" in request_body["messages"][0]["content"]
