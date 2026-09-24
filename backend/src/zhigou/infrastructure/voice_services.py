import base64
import json
import os
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen


class VoiceServiceError(RuntimeError):
    """Base error for optional speech providers."""


class VoiceServiceConfigurationError(VoiceServiceError):
    """Raised when the required provider credentials are unavailable."""


class VoiceServiceRequestError(VoiceServiceError):
    """Raised when a provider request or response is invalid."""


class BaiduVoiceService:
    ASR_TOKEN_URL = "https://aip.baidubce.com/oauth/2.0/token"
    TTS_TOKEN_URL = "https://aip.baidubce.com/oauth/2.0/token"
    ASR_URL = "https://vop.baidu.com/server_api"
    TTS_URL = "https://tsn.baidu.com/text2audio"

    def __init__(
        self,
        asr_api_key,
        asr_secret_key,
        tts_api_key,
        tts_secret_key,
        opener=None,
        clock=None,
        timeout_seconds=6,
    ):
        self.asr_api_key = str(asr_api_key or "")
        self.asr_secret_key = str(asr_secret_key or "")
        self.tts_api_key = str(tts_api_key or "")
        self.tts_secret_key = str(tts_secret_key or "")
        self.opener = opener or urlopen
        self.clock = clock or time.time
        self.timeout_seconds = float(timeout_seconds)
        self._tokens = {}

    @classmethod
    def from_environment(cls):
        return cls(
            os.getenv("BAIDU_ASR_API_KEY"),
            os.getenv("BAIDU_ASR_SECRET_KEY"),
            os.getenv("BAIDU_TTS_API_KEY"),
            os.getenv("BAIDU_TTS_SECRET_KEY"),
        )

    def transcribe(self, audio_bytes, audio_format="wav", sample_rate=16000):
        if not isinstance(audio_bytes, (bytes, bytearray)) or not audio_bytes:
            raise VoiceServiceRequestError("audio payload is empty")
        audio_format = str(audio_format or "wav").lower().strip()
        if audio_format not in {"wav", "pcm", "amr", "m4a", "mp3"}:
            raise VoiceServiceRequestError("unsupported audio format")
        try:
            sample_rate = int(sample_rate)
        except (TypeError, ValueError) as exc:
            raise VoiceServiceRequestError("invalid audio sample rate") from exc
        if sample_rate not in {8000, 16000}:
            raise VoiceServiceRequestError("unsupported audio sample rate")

        token = self._get_token("asr")
        payload = json.dumps(
            {
                "format": audio_format,
                "rate": sample_rate,
                "channel": 1,
                "cuid": "smart-cart",
                "token": token,
                "len": len(audio_bytes),
                "speech": base64.b64encode(bytes(audio_bytes)).decode("ascii"),
            },
            separators=(",", ":"),
        ).encode("utf-8")
        request = Request(
            f"{self.ASR_URL}?dev_pid=1537",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        body, _ = self._request(request)
        response = self._json_response(body, "ASR")
        if response.get("err_no") != 0:
            raise VoiceServiceRequestError(
                response.get("err_msg") or "Baidu ASR request failed"
            )
        result = response.get("result")
        if not isinstance(result, list) or not result or not str(result[0]).strip():
            raise VoiceServiceRequestError("Baidu ASR returned no transcript")
        return str(result[0]).strip()

    def synthesize(self, text, voice=0, speed=5):
        text = str(text or "").strip()
        if not text:
            raise VoiceServiceRequestError("speech text is empty")
        if len(text) > 500:
            raise VoiceServiceRequestError("speech text is too long")

        token = self._get_token("tts")
        payload = urlencode(
            {
                "tex": text,
                "tok": token,
                "cuid": "smart-cart",
                "ctp": 1,
                "lan": "zh",
                "aue": 3,
                "per": int(voice),
                "spd": int(speed),
                "pit": 5,
                "vol": 5,
            }
        ).encode("utf-8")
        request = Request(
            self.TTS_URL,
            data=payload,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        body, content_type = self._request(request)
        if "audio" not in content_type.lower() and body.lstrip().startswith(b"{"):
            response = self._json_response(body, "TTS")
            raise VoiceServiceRequestError(
                response.get("err_msg") or response.get("error_msg") or "Baidu TTS request failed"
            )
        if not body:
            raise VoiceServiceRequestError("Baidu TTS returned empty audio")
        return body

    def _get_token(self, service):
        if service == "asr":
            api_key, secret_key = self.asr_api_key, self.asr_secret_key
        else:
            api_key, secret_key = self.tts_api_key, self.tts_secret_key
        if not api_key or not secret_key:
            raise VoiceServiceConfigurationError(
                f"Baidu {service.upper()} credentials are not configured"
            )

        cached = self._tokens.get(service)
        if cached and cached[1] > self.clock():
            return cached[0]

        query = urlencode(
            {
                "grant_type": "client_credentials",
                "client_id": api_key,
                "client_secret": secret_key,
            }
        )
        request = Request(f"{self.ASR_TOKEN_URL}?{query}", method="POST")
        body, _ = self._request(request)
        response = self._json_response(body, "token")
        token = response.get("access_token")
        if not isinstance(token, str) or not token:
            raise VoiceServiceRequestError(
                response.get("error_description") or "Baidu token response is invalid"
            )
        try:
            expires_in = max(60, int(response.get("expires_in", 3600)) - 60)
        except (TypeError, ValueError):
            expires_in = 3540
        self._tokens[service] = (token, self.clock() + expires_in)
        return token

    def _request(self, request):
        try:
            response = self.opener(request, timeout=self.timeout_seconds)
            try:
                status = response.getcode() if hasattr(response, "getcode") else 200
                body = response.read()
                content_type = response.getheader("Content-Type", "")
            finally:
                close = getattr(response, "close", None)
                if callable(close):
                    close()
        except VoiceServiceError:
            raise
        except Exception as exc:
            raise VoiceServiceRequestError(f"Baidu request failed: {exc}") from exc

        if status < 200 or status >= 300:
            raise VoiceServiceRequestError(f"Baidu request returned HTTP {status}")
        return bytes(body), str(content_type or "")

    @staticmethod
    def _json_response(body, service):
        try:
            response = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise VoiceServiceRequestError(
                f"Baidu {service} response is not valid JSON"
            ) from exc
        if not isinstance(response, dict):
            raise VoiceServiceRequestError(f"Baidu {service} response is not an object")
        return response
