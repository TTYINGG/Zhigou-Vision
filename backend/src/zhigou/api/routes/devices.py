"""Native FastAPI endpoints; business behavior preserved from the original API.

The database, inference protocols and hardware runtime are shared domain services.
All web pages are owned by frontend/. No Flask or template renderer is used here.
"""

from fastapi import APIRouter

from zhigou.api.http import Response, g, jsonify, request
from zhigou.application.runtime import (
    VIDEO_STREAM_BOUNDARY,
    VIDEO_STREAM_WAIT_TIMEOUT_SECONDS,
    apply_no_cache,
    parse_optional_uint32_arg,
)


def register_routes(
    main_app,
    *,
    api_error,
    current_user,
    runtime,
    build_video_frame_response,
    camera_store,
    get_browser_video_config,
    get_current_video_frame,
    get_video_status,
    parse_video_control_payload,
    video_receiver,
    video_receiver_is_running,
):
    router = APIRouter(tags=["devices"])

    def frame_access_error():
        user = current_user()
        with runtime.lock:
            if runtime.device_binding_for(user["id"], getattr(g, "device_client_id", None)) == "busy":
                return api_error("设备正由其他登录会话使用", "DEVICE_BUSY", 409)
        return None

    @router.get("/api/video/config")
    def api_video_config():
        return jsonify(get_browser_video_config())

    @router.get("/api/video/status")
    def api_video_status():
        return apply_no_cache(jsonify(get_video_status()))

    @router.get("/api/video/latest")
    @router.get("/api/video/frame")
    def api_video_latest():
        denied = frame_access_error()
        if denied is not None:
            return denied
        try:
            requested_sequence = parse_optional_uint32_arg(
                request.args.get("sequence"), "sequence"
            )
        except ValueError as exc:
            return api_error(str(exc), "INVALID_REQUEST", 400)
        current = get_current_video_frame()
        if current is None:
            return api_error("video frame unavailable", "VIDEO_FRAME_UNAVAILABLE", 404)
        jpeg_bytes, sequence, width, height = current
        if requested_sequence is not None and requested_sequence == sequence:
            return apply_no_cache(Response(status=204))
        return build_video_frame_response(jpeg_bytes, sequence, width, height)

    @router.get("/api/video/stream")
    def api_video_stream():
        denied = frame_access_error()
        if denied is not None:
            return denied
        user = current_user()
        client_id = getattr(g, "device_client_id", None)
        try:
            requested_sequence = parse_optional_uint32_arg(
                request.args.get("sequence"), "sequence"
            )
        except ValueError as exc:
            return api_error(str(exc), "INVALID_REQUEST", 400)

        def generate():
            after_sequence = requested_sequence
            while True:
                with runtime.lock:
                    if runtime.device_binding_for(user["id"], client_id) == "busy":
                        break
                if not video_receiver_is_running():
                    break
                if after_sequence is None:
                    current = get_current_video_frame()
                    if current is None:
                        current = video_receiver.wait_for_frame_snapshot(
                            after_sequence=0, timeout=VIDEO_STREAM_WAIT_TIMEOUT_SECONDS
                        )
                        if current is None:
                            if not video_receiver_is_running():
                                break
                            continue
                else:
                    current = video_receiver.wait_for_frame_snapshot(
                        after_sequence=after_sequence,
                        timeout=VIDEO_STREAM_WAIT_TIMEOUT_SECONDS,
                    )
                    if current is None:
                        if not video_receiver_is_running():
                            break
                        continue
                jpeg_bytes, sequence, width, height = current
                headers = [
                    f"--{VIDEO_STREAM_BOUNDARY}",
                    "Content-Type: image/jpeg",
                    f"X-Video-Sequence: {sequence}",
                ]
                if width is not None:
                    headers.append(f"X-Video-Width: {width}")
                if height is not None:
                    headers.append(f"X-Video-Height: {height}")
                headers.extend(["Cache-Control: no-store, max-age=0", "", ""])
                yield ("\r\n".join(headers).encode("ascii") + jpeg_bytes + b"\r\n")
                after_sequence = sequence

        response = Response(
            generate(),
            mimetype=f"multipart/x-mixed-replace; boundary={VIDEO_STREAM_BOUNDARY}",
        )
        return apply_no_cache(response)

    @router.post("/api/video/control")
    def api_video_control():
        payload = request.get_json(silent=True)
        try:
            command, target_fps = parse_video_control_payload(payload)
        except ValueError as exc:
            return api_error(str(exc), "INVALID_REQUEST", 400)
        result = video_receiver.send_control(command, target_fps=target_fps)
        if not result.get("accepted"):
            reason = result.get("reason")
            message = "video control rejected"
            if reason:
                message = f"{message}: {reason}"
            return api_error(message, "VIDEO_CONTROL_REJECTED", 409)
        return jsonify(result)

    @router.get("/api/camera/frame")
    def api_camera_frame():
        denied = frame_access_error()
        if denied is not None:
            return denied
        current = camera_store.get_frame()
        if current is None:
            return api_error("camera frame unavailable", "VIDEO_FRAME_UNAVAILABLE", 404)
        jpeg_bytes, sequence = current
        response = Response(jpeg_bytes, mimetype="image/jpeg")
        response.headers["Cache-Control"] = "no-store, max-age=0"
        response.headers["X-Camera-Sequence"] = str(sequence)
        return response

    main_app.include_router(router)
