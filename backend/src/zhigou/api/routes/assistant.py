"""Native FastAPI endpoints; business behavior preserved from the original API.

The database, inference protocols and hardware runtime are shared domain services.
All web pages are owned by frontend/. No Flask or template renderer is used here.
"""

from pathlib import Path

from fastapi import APIRouter

from zhigou.api.http import Response, jsonify, request, status_response
from zhigou.application.runtime import (
    USER_QUERY_HELP_TEXT,
    VOICE_AUDIO_FORMATS,
    VOICE_MAX_AUDIO_BYTES,
    _is_ranked_item_mutation,
    _is_user_out_of_scope_query,
    _named_item_price_query,
    _ranked_item_query,
    _resolve_ranked_target_label,
    _should_skip_deepseek_for_unsafe_command,
    apply_no_cache,
    get_deepseek_service,
    get_voice_service,
)
from zhigou.infrastructure.deepseek_service import DeepSeekConfigurationError, DeepSeekRequestError
from zhigou.domain.voice import (
    format_cart_summary,
    format_device_summary,
    format_order_summary,
    format_total_summary,
    resolve_voice_intent,
)
from zhigou.infrastructure.voice_services import VoiceServiceConfigurationError, VoiceServiceRequestError


def register_routes(
    main_app,
    *,
    add_server_identity,
    api_error,
    current_user,
    database,
    runtime,
    voice_api_error,
):
    router = APIRouter(tags=["assistant"])

    @router.post("/api/voice/transcribe")
    def api_voice_transcribe():
        audio = request.files.get("audio")
        if audio is None:
            return voice_api_error("audio file is required", "INVALID_AUDIO", 400)
        filename = str(audio.filename or "")
        audio_format = Path(filename).suffix.lower().lstrip(".") or "wav"
        if audio_format not in VOICE_AUDIO_FORMATS:
            return voice_api_error("audio format is unsupported", "INVALID_AUDIO", 400)
        audio_bytes = audio.stream.read(VOICE_MAX_AUDIO_BYTES + 1)
        if not audio_bytes:
            return voice_api_error("audio file is empty", "INVALID_AUDIO", 400)
        if len(audio_bytes) > VOICE_MAX_AUDIO_BYTES:
            return voice_api_error("audio file is too large", "INVALID_AUDIO", 413)
        try:
            text = get_voice_service().transcribe(
                audio_bytes, audio_format=audio_format, sample_rate=16000
            )
        except VoiceServiceConfigurationError as exc:
            return voice_api_error(str(exc), "VOICE_NOT_CONFIGURED", 503)
        except VoiceServiceRequestError as exc:
            return voice_api_error(str(exc), "VOICE_PROVIDER_ERROR", 502)
        return apply_no_cache(jsonify({"text": text}))

    @router.get("/api/voice/speak")
    def api_voice_speak():
        text = str(request.args.get("text", "")).strip()
        if not text:
            return voice_api_error("speech text is empty", "VOICE_TEXT_EMPTY", 400)
        if len(text) > 500:
            return voice_api_error(
                "speech text is too long", "VOICE_TEXT_TOO_LONG", 400
            )
        try:
            audio_bytes = get_voice_service().synthesize(text, voice=0, speed=5)
        except VoiceServiceConfigurationError as exc:
            return voice_api_error(str(exc), "VOICE_NOT_CONFIGURED", 503)
        except VoiceServiceRequestError as exc:
            return voice_api_error(str(exc), "VOICE_PROVIDER_ERROR", 502)
        return apply_no_cache(Response(audio_bytes, mimetype="audio/mpeg"))

    @router.post("/api/voice/command")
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
            text, state["cart"].get("items", []), database.list_products()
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
                return api_error(
                    "confirmation token is invalid", "INVALID_REQUEST", 400
                )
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
                    reply = f"订单已创建，请完成模拟支付。订单号{order['order_number']}，应付{order['total_display']}。"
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
                        result_state = runtime.remove_cart_item(
                            current_item["product_id"]
                        )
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
            return status_response(jsonify(response_payload), status_code)
        intent = resolve_voice_intent(text)
        ai_result = None
        if intent is None and (not _should_skip_deepseek_for_unsafe_command(text)):
            try:
                ai_result = get_deepseek_service().understand(text, state)
            except (DeepSeekConfigurationError, DeepSeekRequestError):
                ai_result = None
            if ai_result is not None:
                intent = ai_result["intent"]
        ranked_target_label = _resolve_ranked_target_label(
            text, state["cart"].get("items", [])
        )
        if (
            ranked_target_label
            and _is_ranked_item_mutation(text)
            and (intent == "clear_cart")
        ):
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
                    "text": USER_QUERY_HELP_TEXT
                    + "涉及删除、清空或结算会在确认后执行。",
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
            if intent == "checkout" and (not cart_items):
                return status_response(
                    jsonify(
                        {
                            "intent": intent,
                            "action": intent,
                            "text": "购物车为空，无法下单",
                            "error_code": "CART_CONFLICT",
                            "state": state,
                        }
                    ),
                    409,
                )
            if intent == "clear_cart" and (not cart_items):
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
                if intent == "decrement_item" and quantity > int(
                    target_item["quantity"]
                ):
                    return jsonify(
                        {
                            "intent": intent,
                            "action": "none",
                            "text": f"{target_item['name']}当前只有{target_item['quantity']}件。",
                            "state": state,
                        }
                    )
            token = runtime.create_voice_confirmation(
                intent, target_label=target_label, quantity=quantity
            )
            if intent == "clear_cart":
                confirmation_text = (
                    f"购物车有{state['cart']['item_count']}件商品，确认清空吗？"
                )
            elif intent == "checkout":
                confirmation_text = f"购物车共{state['cart']['item_count']}件，合计{state['cart']['total_display']}，确认结算吗？"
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

    main_app.include_router(router)
