"""Document preserved JSON payloads and token auth for Swagger's Try it out."""

from fastapi.openapi.utils import get_openapi

from zhigou.core.access_control import allowed_roles

EXAMPLES = {
    "/api/auth/login": {
        "identifier": "your-account",
        "password": "your-password",
        "browser_session": True,
    },
    "/api/auth/register": {
        "username": "new-user",
        "nickname": "新用户",
        "password": "your-password",
    },
    "/api/auth/profile": {"nickname": "新昵称", "phone": ""},
    "/api/auth/password": {
        "old_password": "old-password",
        "new_password": "new-password",
    },
    "/api/checkout": {"checkout_token": "unique-checkout-token"},
    "/api/orders/{order_number}/pay": {"payment_method": "wechat_demo"},
    "/api/shopping/plan": {"purpose": "准备早餐", "use_knowledge": True},
    "/api/voice/command": {"text": "购物车里有什么？"},
    "/api/member/redeem": {"gift_id": 1},
    "/api/admin/ai/query": {"text": "今日销售情况怎么样？"},
    "/api/admin/users": {
        "username": "new-merchant",
        "nickname": "商家",
        "password": "your-password",
        "role": "merchant",
    },
    "/api/admin/users/{user_id}/role": {"role": "merchant"},
    "/api/admin/knowledge": {
        "title": "早餐建议",
        "source": "本店资料",
        "content": "早餐可以选择苹果。",
    },
    "/api/admin/products": {
        "sku": "SKU-NEW",
        "recognition_label": "new-label",
        "recognition_mode": "vision",
        "name": "新商品",
        "price_cents": 500,
        "stock_quantity": 20,
        "stock_warning": 5,
    },
    "/api/admin/gifts": {
        "gift_code": "GIFT-NEW",
        "name": "积分礼品",
        "description": "礼品介绍",
        "points_cost": 10,
        "stock_quantity": 20,
    },
    "/api/admin/inventory/{product_id}/adjust": {
        "change_quantity": 10,
        "reason": "手动补货",
    },
    "/api/video/control": {"command": "START"},
}


def install_openapi(app):
    def schema():
        if app.openapi_schema:
            return app.openapi_schema
        document = get_openapi(title=app.title, version=app.version, routes=app.routes)
        schemes = document.setdefault("components", {}).setdefault(
            "securitySchemes", {}
        )
        schemes["UserToken"] = {
            "type": "apiKey",
            "in": "header",
            "name": "X-User-Token",
        }
        for path, operations in document["paths"].items():
            for method, operation in operations.items():
                if method not in {"get", "post", "put", "patch", "delete", "head"}:
                    continue
                if allowed_roles(path, method.upper()) is not None:
                    operation["security"] = [{"UserToken": []}]
                    operation.setdefault("responses", {}).update(
                        {
                            "401": {"description": "请先登录"},
                            "403": {"description": "当前角色无权限"},
                        }
                    )
                if method in {"post", "put", "patch"}:
                    if path == "/api/voice/transcribe":
                        content = {
                            "multipart/form-data": {
                                "schema": {
                                    "type": "object",
                                    "properties": {
                                        "audio": {"type": "string", "format": "binary"}
                                    },
                                    "required": ["audio"],
                                }
                            }
                        }
                    else:
                        content = {
                            "application/json": {
                                "schema": {"type": "object"},
                                "example": EXAMPLES.get(path, {}),
                            }
                        }
                    operation["requestBody"] = {"content": content, "required": False}
        app.openapi_schema = document
        return document

    app.openapi = schema
