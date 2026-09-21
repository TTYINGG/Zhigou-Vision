# Stable 11 FPS and China Order Time Design

## Goal

Make WiFi video target a sustainable 11 FPS across the K230, Flask service, and WeChat Mini Program, while displaying all existing and future order timestamps in China Standard Time (UTC+8).

## Video Design

- Add 11 to the K230 runtime FPS ladder and accepted target values.
- Change the K230 and host default target from 12 FPS to 11 FPS.
- Keep startup at 10 FPS. Healthy delivery promotes to 11 FPS; encoding or transport pressure can demote to 10 FPS or the internal 8 FPS floor.
- Preserve 12, 15, and 20 FPS as explicit compatibility or test targets, but present 11 FPS as the recommended Mini Program setting.
- Change Mini Program polling defaults to 11 FPS. Polling remains serialized so a new image request starts only after the previous request and image decode complete.
- Keep the current preview resolution, JPEG quality, YOLO input size, latest-frame replacement, and reconnect behavior unchanged.

Measured FPS is expected to fluctuate around the configured target. The real-board acceptance range is primarily 10.5 to 11.5 FPS over a ten-minute run, with a continuously increasing frame sequence and no recognition, heartbeat, or UI freeze.

## Order Time Design

- Continue storing SQLite `CURRENT_TIMESTAMP` values as naive UTC. No destructive database migration is needed.
- Convert `orders.created_at` from UTC to fixed China Standard Time (UTC+8) when building API order dictionaries.
- Apply the conversion to checkout responses, order lists, and order details, so browser and Mini Program views agree.
- Existing orders are corrected automatically when read. Sorting remains based on stored UTC values and is unaffected.
- Return an unexpected or malformed historical timestamp unchanged instead of failing the entire order API.
- Keep the external display format `YYYY-MM-DD HH:MM:SS` for compatibility with current pages and cached order records.

## Compatibility

- Existing databases are not rewritten.
- Existing 10, 12, 15, and 20 FPS control requests remain valid.
- The K230, Flask host, and Mini Program must be deployed from the same revision before selecting 11 FPS.
- Mini Program cached orders refresh from the corrected API and then contain the corrected display time.

## Testing

- Device source tests prove the default target is 11, promotion from 10 reaches 11, demotion works, and control command 11 is accepted.
- Host protocol and API tests prove 11 is accepted and reported while unsupported values remain rejected.
- Mini Program source tests prove the default polling target and settings option are 11 FPS.
- Database tests insert a known UTC timestamp and prove list, detail, and checkout serialization use UTC+8, including rollover to the next date.
- Existing full regression tests must pass before deployment.
- Final validation requires a real K230 ten-minute run because desktop tests cannot prove hardware frame stability.

## Deployment Gate

1. Temporarily run the updated device script in CanMV IDE and verify LCD, YOLO, WiFi, and traceback-free startup.
2. Save the verified script as `/sdcard/main.py`, reset the board, and close CanMV IDE.
3. Start one Flask process and rebuild the Mini Program.
4. Select 11 FPS and monitor `/api/video/status` for ten minutes.
5. Verify a newly completed order and at least one historical order show China Standard Time.
