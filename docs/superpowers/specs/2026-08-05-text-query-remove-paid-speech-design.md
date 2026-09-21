# Text Query With Dormant Speech Compatibility Design

## Goal

Make typed text the normal interaction path for the browser and WeChat Mini Program. Hide microphone controls so the competition demo does not expose an unavailable or paid speech workflow, while retaining the existing backend speech code and endpoints for compatibility and future configuration.

## User Experience

- Rename the visible `语音助手`/`语音交互` area to `智能查询`.
- Keep one text input and send button in both browser and Mini Program.
- Keep typed requests for cart contents, total price, device status, clear cart, and checkout.
- Keep the existing microphone controls in source as dormant compatibility code, but render them hidden and non-focusable.
- Use query-oriented copy such as `输入要查询的内容或操作指令` and `文字指令已完成`.
- A normal typed Mini Program request must render the text reply without calling paid TTS.

## Backend Boundary

- Keep `POST /api/voice/command` as a compatibility endpoint for typed text. It performs only local deterministic parsing and never calls an external provider.
- Keep `voice.py` because it contains the local text normalization, intent matching, and response formatting used by typed queries.
- Keep `POST /api/voice/transcribe` and `GET /api/voice/speak` unchanged for future or explicitly configured clients.
- Keep the Baidu voice-service imports, lazy provider singleton, validation, provider error mapping, and provider tests unchanged.
- Document that normal typed operation does not require `BAIDU_ASR_*` or `BAIDU_TTS_*` credentials and does not contact the provider.

## Frontend Boundary

- Browser: keep the existing Web Speech Recognition and local `speechSynthesis` methods dormant behind the hidden microphone button; keep typed submission to `/api/voice/command`.
- Mini Program: keep recorder lifecycle, recording upload, audio download/playback, and speech-specific state dormant for compatibility; hide both recording buttons and keep typed submission to `/api/voice/command`.
- Do not remove generic Mini Program upload/download helpers while the retained compatibility methods use them.
- Internal compatibility names such as `voiceText`, `voiceReply`, or `/api/voice/command` may remain; no visible UI may claim that microphone input is available.

## Error Handling

- Empty text remains rejected in the UI and API.
- Unknown typed commands continue to return the existing local help response.
- Cart mutation conflicts from clear/checkout continue to display as text.
- Speech endpoints remain available, but are only used by explicitly invoked compatibility code and still report provider configuration errors normally.

## Testing

- Add source/API tests that require text-query controls, hidden non-focusable microphone controls, and no paid TTS call from the normal Mini Program text path.
- Preserve all local intent and typed-command behavior tests.
- Preserve tests for ASR/TTS provider configuration, recording upload, and synthesized audio because those compatibility endpoints remain supported.
- Verify browser JavaScript, Mini Program JavaScript, complete pytest regression, and `git diff --check`.

## Compatibility And Deployment

- No K230, WiFi video, serial, database, cart, or order behavior changes.
- Existing clients posting text to `/api/voice/command` continue to work.
- No API key or paid account is required for the normal typed demo path.
- Restart Flask and rebuild/reload the Mini Program so the updated text-query labels and hidden controls are loaded.
