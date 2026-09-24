import json
import os
import time
from urllib.request import Request, urlopen


class DeepSeekServiceError(RuntimeError):
    """Base error for the optional natural-language understanding service."""


class DeepSeekConfigurationError(DeepSeekServiceError):
    """Raised when the DeepSeek API key is not configured."""


class DeepSeekRequestError(DeepSeekServiceError):
    """Raised when a DeepSeek request or response is invalid."""


class DeepSeekService:
    DEFAULT_BASE_URL = "https://api.deepseek.com"
    DEFAULT_MODEL = "deepseek-chat"
    ALLOWED_INTENTS = {
        "cart_summary",
        "cart_total",
        "order_summary",
        "device_status",
        "clear_cart",
        "checkout",
        "remove_item",
        "decrement_item",
        "unknown",
    }
    ALLOWED_ACTIONS = {
        "none",
        "clear_cart",
        "checkout",
        "remove_item",
        "decrement_item",
    }

    def __init__(
        self,
        api_key=None,
        base_url=None,
        model=None,
        opener=None,
        timeout_seconds=8,
    ):
        self.api_key = str(api_key or "").strip()
        self.base_url = str(base_url or self.DEFAULT_BASE_URL).rstrip("/")
        self.model = str(model or self.DEFAULT_MODEL).strip()
        self.opener = opener or urlopen
        self.timeout_seconds = float(timeout_seconds)

    @classmethod
    def from_environment(cls):
        return cls(
            api_key=os.getenv("DEEPSEEK_API_KEY"),
            base_url=os.getenv("DEEPSEEK_BASE_URL", cls.DEFAULT_BASE_URL),
            model=os.getenv("DEEPSEEK_MODEL", cls.DEFAULT_MODEL),
            timeout_seconds=os.getenv("DEEPSEEK_TIMEOUT_SECONDS", "8"),
        )

    def understand(self, text, state):
        text = str(text or "").strip()
        if not text:
            raise DeepSeekRequestError("DeepSeek query is empty")
        if not self.api_key:
            raise DeepSeekConfigurationError("DeepSeek API key is not configured")

        request_body = {
            "model": self.model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": self._system_prompt()},
                {
                    "role": "user",
                    "content": json.dumps(
                        {"query": text, "state": self._compact_state(state)},
                        ensure_ascii=False,
                        separators=(",", ":"),
                    ),
                },
            ],
        }
        request = Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(request_body, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        body = self._request(request)
        response = self._parse_json(body)
        try:
            content = response["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise DeepSeekRequestError("DeepSeek response has no message content") from exc
        result = self._parse_content(content)
        return self._normalize_result(result)

    def analyze_merchant(self, text, context):
        text = str(text or "").strip()
        if not text:
            raise DeepSeekRequestError("Merchant query is empty")
        if not self.api_key:
            raise DeepSeekConfigurationError("DeepSeek API key is not configured")

        request_body = {
            "model": self.model,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [
                {
                    "role": "system",
                    "content": self._merchant_system_prompt(self.model),
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        {"query": text, "business_context": context},
                        ensure_ascii=False,
                        separators=(",", ":"),
                    ),
                },
            ],
        }
        request = Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(request_body, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        response = self._parse_json(self._request(request))
        try:
            content = response["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise DeepSeekRequestError("DeepSeek response has no message content") from exc
        return self._normalize_merchant_result(self._parse_content(content))

    @staticmethod
    def _merchant_system_prompt(model="deepseek-chat"):
        return (
            "你是智能视觉购物终端中的‘小智经营顾问’，推理能力由 DeepSeek API 提供，"
            f"当前调用的模型标识是 {model}。"
            "只能依据提供的 business_context 分析，不得编造销量、金额、库存、订单或设备状态。"
            "当前助手是只读模式，不得声称已经修改库存、价格、商品或订单。"
            "数据不足时必须明确说明，不要用无销量推断商品一定滞销。"
            "补货建议必须注明依据是库存预警线和已有销售数据，不得伪造预测模型。"
            "先判断问题类型：经营数据、销售、库存、订单、商品或设备问题使用 business_analysis；"
            "询问你是谁、什么模型、能做什么、数据来源或使用方式时使用 assistant_info，"
            "直接回答身份和能力，不要主动复述销售额、库存或设备数据；"
            "与商家经营和助手能力均无关的问题使用 out_of_scope，礼貌说明能力边界。"
            "必须只输出 JSON，不要 Markdown。JSON 字段为 response_type、headline、reply、findings、"
            "recommendations、evidence。headline 不超过 30 字，reply 不超过 240 字；"
            "response_type 只能是 business_analysis、assistant_info、out_of_scope；"
            "findings、recommendations、evidence 都是最多 5 项的中文字符串数组。"
            "assistant_info 和 out_of_scope 的 findings、recommendations 应为空数组。"
        )

    @staticmethod
    def _system_prompt():
        return (
            "你是 Smart Item Flow Terminal 的查询理解器。"
            "只能根据用户问题和提供的当前状态回答，不得编造商品、价格、订单或设备数据。"
            "必须只输出 JSON，不要 Markdown。"
            "JSON 字段必须为 intent、action、reply、target_label、quantity。"
            "intent 只能是 cart_summary、cart_total、order_summary、device_status、clear_cart、checkout、"
            "remove_item、decrement_item、unknown。"
            "action 只能是 none、clear_cart、checkout、remove_item、decrement_item。"
            "删除或结算类请求必须使用对应 action，target_label 必须是当前购物车中的精确 recognition_label。"
            "只有当用户明确使用删除、移除、去掉、减少等动作词时，才将最贵或最便宜商品解释为 remove_item；"
            "如果用户问最贵或最便宜商品是什么、哪个、多少钱，这是查询，必须使用 cart_summary 或 cart_total，action 必须为 none。"
            "纯查询不得生成删除确认。"
            "这是用户端助手，只能处理商品信息和价格、当前购物车、用户订单、结算以及设备连接状态。"
            "严禁回答库存、销量、销售额、经营分析、补货、热销滞销、利润等商家后台问题；"
            "遇到这些问题时 intent 必须为 unknown，reply 请说明用户端不支持商家经营数据查询。"
            "与上述范围无关的问题也必须使用 unknown，不要根据当前购物车强行回答。"
            "绝不能把带有明确商品目标的删除请求解释为 clear_cart，也不能一次删除多个商品。"
            "quantity 必须是正整数，无法确定时为 1。"
            "reply 使用简洁中文，不超过 200 字。"
        )

    @staticmethod
    def _compact_state(state):
        cart = state.get("cart", {}) if isinstance(state, dict) else {}
        items = []
        for item in cart.get("items", [])[:50]:
            items.append(
                {
                    "recognition_label": item.get("recognition_label"),
                    "name": item.get("name"),
                    "quantity": item.get("quantity"),
                    "unit_price_cents": item.get("unit_price_cents"),
                    "subtotal_cents": item.get("subtotal_cents"),
                    "subtotal_display": item.get("subtotal_display"),
                    "price_display": item.get("unit_price_display"),
                }
            )
        device = state.get("device", {}) if isinstance(state, dict) else {}
        orders = []
        for order in (state.get("orders", []) if isinstance(state, dict) else [])[:5]:
            orders.append(
                {
                    "order_number": order.get("order_number"),
                    "payment_status": order.get("payment_status"),
                    "order_status": order.get("order_status"),
                    "item_count": order.get("item_count"),
                    "total_display": order.get("total_display"),
                }
            )
        return {
            "cart": {
                "items": items,
                "item_count": cart.get("item_count", 0),
                "total_display": cart.get("total_display", "¥0.00"),
            },
            "device": {
                "connected": bool(device.get("connected")),
                "responsive": bool(device.get("responsive")),
                "inference_ok": bool(device.get("inference_ok")),
                "port": device.get("port"),
                "video_metrics": device.get("video_metrics", {}),
            },
            "orders": orders,
            "mode": state.get("mode", "shopping") if isinstance(state, dict) else "shopping",
        }

    def _request(self, request):
        try:
            response = self.opener(request, timeout=self.timeout_seconds)
            try:
                status = response.getcode() if hasattr(response, "getcode") else 200
                body = response.read()
            finally:
                close = getattr(response, "close", None)
                if callable(close):
                    close()
        except DeepSeekServiceError:
            raise
        except Exception as exc:
            raise DeepSeekRequestError(f"DeepSeek request failed: {exc}") from exc
        if status < 200 or status >= 300:
            raise DeepSeekRequestError(f"DeepSeek request returned HTTP {status}")
        return bytes(body)

    @staticmethod
    def _parse_json(body):
        try:
            result = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise DeepSeekRequestError("DeepSeek response is not valid JSON") from exc
        if not isinstance(result, dict):
            raise DeepSeekRequestError("DeepSeek response is not an object")
        return result

    @staticmethod
    def _parse_content(content):
        if not isinstance(content, str):
            raise DeepSeekRequestError("DeepSeek message content is not text")
        content = content.strip()
        if content.startswith("```"):
            content = content.split("\n", 1)[1] if "\n" in content else content
            content = content.rsplit("```", 1)[0].strip()
        try:
            result = json.loads(content)
        except json.JSONDecodeError as exc:
            raise DeepSeekRequestError("DeepSeek message is not valid JSON") from exc
        if not isinstance(result, dict):
            raise DeepSeekRequestError("DeepSeek intent is not an object")
        return result

    def _normalize_result(self, result):
        intent = str(result.get("intent", "unknown")).strip()
        action = str(result.get("action", "none")).strip()
        if intent not in self.ALLOWED_INTENTS:
            intent = "unknown"
        if action not in self.ALLOWED_ACTIONS:
            action = "none"
        if intent in {"cart_summary", "cart_total", "order_summary", "device_status", "unknown"}:
            action = "none"
        elif intent in {"clear_cart", "checkout", "remove_item", "decrement_item"}:
            expected_action = intent
            action = expected_action if action == expected_action else "none"

        target_label = result.get("target_label")
        if target_label is not None:
            target_label = str(target_label).strip() or None
        try:
            quantity = int(result.get("quantity", 1))
        except (TypeError, ValueError):
            quantity = 1
        quantity = max(1, min(quantity, 99))
        reply = str(result.get("reply", "")).strip()[:200]
        return {
            "intent": intent,
            "action": action,
            "reply": reply,
            "target_label": target_label,
            "quantity": quantity,
        }

    @staticmethod
    def _normalize_merchant_result(result):
        def clean_text(value, limit):
            return str(value or "").strip()[:limit]

        def clean_list(value):
            if not isinstance(value, list):
                return []
            return [
                clean_text(item, 160)
                for item in value[:5]
                if clean_text(item, 160)
            ]

        response_type = clean_text(result.get("response_type"), 32)
        if response_type not in {"business_analysis", "assistant_info", "out_of_scope"}:
            response_type = "business_analysis"
        headline = clean_text(result.get("headline"), 30) or (
            "关于小智" if response_type == "assistant_info" else "经营分析完成"
        )
        reply = clean_text(result.get("reply"), 240) or "已根据当前经营数据完成分析。"
        return {
            "response_type": response_type,
            "headline": headline,
            "reply": reply,
            "findings": clean_list(result.get("findings")),
            "recommendations": clean_list(result.get("recommendations")),
            "evidence": clean_list(result.get("evidence")),
        }
