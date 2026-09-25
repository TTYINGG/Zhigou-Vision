"""Choose a browser-tab cookie without exposing its credential to JavaScript."""

import re

from fastapi import HTTPException

from zhigou.api.http import request

MEDIA_PATHS = {"/api/camera/frame", "/api/video/frame", "/api/video/latest", "/api/video/stream"}


def browser_cookie_name():
    selector = request.headers.get("X-Browser-Session")
    query = request.args.get("browser_session")
    if query is not None:
        if request.method not in {"GET", "HEAD"} or request.path not in MEDIA_PATHS:
            raise HTTPException(400, {"error": "此接口不支持 URL 会话选择"})
        if selector is not None and selector != query:
            raise HTTPException(400, {"error": "会话标识不一致"})
        selector = query
    if selector is None:
        return "smartcart_session"
    if not re.fullmatch(r"[a-f0-9]{32}", selector):
        raise HTTPException(400, {"error": "无效的标签页会话标识"})
    return "smartcart_tab_" + selector


def authentication_token():
    cookie_name = browser_cookie_name()
    token = request.headers.get("X-User-Token")
    authorization = request.headers.get("Authorization", "")
    if not token and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    return token or request.cookies.get(cookie_name)
