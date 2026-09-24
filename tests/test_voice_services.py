import json

import pytest

from zhigou.infrastructure.voice_services import (
    BaiduVoiceService,
    VoiceServiceConfigurationError,
    VoiceServiceRequestError,
)


class FakeResponse:
    def __init__(self, body, content_type="application/json", status=200):
        self.body = body
        self.status = status
        self.headers = {"Content-Type": content_type}

    def read(self):
        return self.body

    def getcode(self):
        return self.status

    def getheader(self, name, default=None):
        return self.headers.get(name, default)

    def close(self):
        return None


class ResponseQueue:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []

    def __call__(self, request, timeout):
        self.requests.append((request, timeout))
        if not self.responses:
            raise AssertionError("unexpected HTTP request")
        return self.responses.pop(0)


def configured_service(opener):
    return BaiduVoiceService(
        asr_api_key="asr-api",
        asr_secret_key="asr-secret",
        tts_api_key="tts-api",
        tts_secret_key="tts-secret",
        opener=opener,
    )


def test_transcribe_rejects_missing_configuration():
    service = BaiduVoiceService("", "", "", "", opener=ResponseQueue())

    with pytest.raises(VoiceServiceConfigurationError):
        service.transcribe(b"wav-data")


def test_transcribe_decodes_success_response():
    queue = ResponseQueue(
        FakeResponse(b'{"access_token":"asr-token","expires_in":3600}'),
        FakeResponse('{"err_no":0,"result":["当前购物车有什么"]}'.encode("utf-8")),
    )

    assert configured_service(queue).transcribe(b"wav-data") == "当前购物车有什么"
    assert len(queue.requests) == 2
    assert queue.requests[1][0].full_url.startswith("https://vop.baidu.com/server_api")


def test_synthesize_returns_audio_bytes():
    queue = ResponseQueue(
        FakeResponse(b'{"access_token":"tts-token","expires_in":3600}'),
        FakeResponse(b"ID3-audio", content_type="audio/mpeg"),
    )

    assert configured_service(queue).synthesize("当前购物车为空") == b"ID3-audio"
    assert len(queue.requests) == 2
    assert queue.requests[1][0].full_url == "https://tsn.baidu.com/text2audio"


def test_transcribe_rejects_provider_error():
    queue = ResponseQueue(
        FakeResponse(b'{"access_token":"asr-token","expires_in":3600}'),
        FakeResponse('{"err_no":3301,"err_msg":"speech error"}'.encode("utf-8")),
    )

    with pytest.raises(VoiceServiceRequestError, match="speech error"):
        configured_service(queue).transcribe(b"wav-data")
