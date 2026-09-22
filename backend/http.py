"""Request-local state shared by synchronous domain services and ASGI routes.

No WSGI/Flask application is mounted. ContextVar isolates shopping state across
concurrent requests; hardware threads continue to use the bound device account.
"""

from contextvars import ContextVar
from types import SimpleNamespace

from fastapi import HTTPException, Request
from starlette.responses import JSONResponse, StreamingResponse
from starlette.responses import Response as RawResponse

context = ContextVar("shopping_request", default=None)


class StateProxy:
    def __getattr__(self, name):
        state = context.get()
        if state is None:
            raise AttributeError(name)
        return getattr(state, name)

    def __setattr__(self, name, value):
        setattr(context.get(), name, value)


g = StateProxy()


def has_request_context():
    return context.get() is not None


def jsonify(value):
    return JSONResponse(value)


def status_response(response, status):
    response.status_code = status
    return response


def Response(content=b"", status=200, mimetype=None):
    if not isinstance(content, (str, bytes, bytearray)):
        return StreamingResponse(content, status_code=status, media_type=mimetype)
    return RawResponse(content, status_code=status, media_type=mimetype)


class RequestProxy:
    def __getattr__(self, name):
        req = context.get().request
        aliases = {
            "args": req.query_params,
            "path": req.url.path,
            "host_url": str(req.base_url),
            "is_secure": req.url.scheme == "https",
            "content_length": len(context.get().body),
            "files": context.get().files,
        }
        return aliases[name] if name in aliases else getattr(req, name)

    def get_json(self, silent=True):
        return context.get().payload


request = RequestProxy()


async def request_context(req: Request):
    # Bound the actual received body, including chunked requests.
    body = bytearray()
    async for chunk in req.stream():
        body.extend(chunk)
        if len(body) > 12 * 1024 * 1024:
            raise HTTPException(413, "请求内容过大")
    req._body = bytes(body)
    payload, files = None, {}
    if body and "application/json" in req.headers.get("content-type", ""):
        try:
            payload = await req.json()
        except (ValueError, UnicodeDecodeError):
            raise HTTPException(400, "JSON 格式无效")
    elif "multipart/form-data" in req.headers.get("content-type", ""):
        form = await req.form()
        files = {
            key: SimpleNamespace(filename=value.filename, stream=value.file)
            for key, value in form.items()
            if hasattr(value, "file")
        }
    token = context.set(
        SimpleNamespace(request=req, payload=payload, body=body, files=files)
    )
    try:
        yield
    finally:
        context.reset(token)
        if files:
            await req.close()
