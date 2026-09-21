# Smart Cart Voice Assistant Design

## Status

Approved direction: browser-side voice commands with local TTS, keeping the K230 unchanged.

## Goals

1. Let the judge ask the cart a few simple questions out loud.
2. Speak concise answers back on the PC side.
3. Keep the K230 focused on vision only.
4. Avoid fragile cloud dependencies in the default path.

## Constraints

- Do not add any new workload to the K230 firmware.
- Do not replace the existing camera preview or cart workflow.
- Keep the voice feature limited to a small set of competition-safe commands.
- If voice recognition is unavailable, the page must still work with typed input.
- If speech playback is unavailable, the page must still show the response text.

## Recommended Approach

Use the browser as the voice front end:

1. The browser captures speech with the Web Speech API when available.
2. The browser sends the transcript to Flask.
3. Flask maps the transcript to one of a few fixed intents.
4. Flask returns a short response text and any cart action result.
5. The browser speaks the response with `speechSynthesis`.

This keeps the system stable and easy to explain in a defense. The board still does recognition and camera preview exactly as before.

## Command Set

Keep the command set small and explicit:

- `现在购物车里有什么`
- `总价多少`
- `清空购物车`
- `帮我结算`
- `当前设备状态`

Anything outside these phrases should return a friendly help prompt instead of guessing.

## Data Flow

1. User presses a microphone button in the dashboard.
2. Browser starts speech capture.
3. Browser converts speech to text and submits it to the backend.
4. Backend normalizes the text and resolves an intent.
5. Backend reads current cart state, runs a cart action if needed, and builds a reply.
6. Browser renders the transcript and speaks the reply aloud.

## Backend Contract

Add one new endpoint:

- `POST /api/voice/command`

Request body:

```json
{"text":"现在购物车里有什么"}
```

Response body:

```json
{
  "intent": "cart_summary",
  "text": "当前购物车有苹果两个，香蕉一个，总价 9.80 元。",
  "action": "none",
  "state": { ... }
}
```

For actions:

- `clear_cart`
- `checkout`

The route should reuse the existing runtime and database logic instead of duplicating cart math.

## Frontend UI

Add a compact voice strip near the cart panel:

- microphone toggle
- transcript line
- assistant response line
- optional manual input fallback

The voice UI should feel secondary to the cart and camera panels. It should not steal space from the camera preview or order log.

## TTS Behavior

Default playback should use the browser voice engine:

- no extra Python packages
- no new board-side audio pipeline
- no extra network requirement beyond what the browser voice engine itself needs

If playback is unsupported, the response still appears as text.

## Error Handling

- Mic permission denied: show a clear fallback message and keep manual input available.
- Recognition unavailable: let the user type a command.
- Unknown command: do not change cart state; show a help prompt.
- Empty cart on checkout: return the existing empty-cart error in spoken form.
- TTS failure: keep the response text visible.

## Testing

Add tests for:

- command parsing and intent resolution
- cart summary text generation
- clear and checkout command behavior
- frontend rendering of transcript and response state
- voice feature does not break camera sync, cart sync, or offline/online device state

## Non-Goals

- Open-ended chat
- Remote cloud assistant
- K230-side audio capture or playback
- Continuous always-on listening

## Rollout

Ship the voice feature behind the existing dashboard first. After it is stable, the command list can be expanded slightly, but only if the tests stay green and the demo remains easy to control.
