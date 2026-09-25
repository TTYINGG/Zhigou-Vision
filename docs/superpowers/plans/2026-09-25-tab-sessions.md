# Independent browser tab sessions

Goal: Allow customer, merchant and administrator accounts in three ordinary tabs of one browser, preserving login on refresh and isolating logout.

Architecture: Store only a random selector in sessionStorage. Keep credentials in separate HttpOnly cookies selected by X-Browser-Session. Media GETs use the selector in a query parameter, never an authentication token. Explicit selectors never fall back to the legacy shared cookie. Existing API tokens and mini-app authentication remain supported. Web Locks arbitrate selector ownership independently of renderer responsiveness, preventing copied tabs from reusing a live session. Release the lock on pagehide; a refreshed document can reclaim it.

Implementation:
- Add backend regressions for three sessions in one cookie jar, permissions, logout, media and invalid selectors.
- Centralize cookie selection and adapt login/logout and authentication.
- Add frontend tab selector lifecycle, duplicate-tab detection, request and media helpers; adapt uploads and identity display.
- Verify three tabs in one Playwright context, refresh, isolated logout, cookie protection and existing shopping/device flows.
- Run backend, frontend, mini-app checks and production build; document usage and limits.

Boundaries: Tabs are a usability boundary, not an isolation boundary against same-origin malicious JavaScript. A shared physical device remains session-exclusive. Shared inventory and store data retain existing business concurrency rules. New tabs need login; detected copied tabs start a new session. Reload retains the tab selector when Web Locks is available (modern browsers on localhost/HTTPS). Without Web Locks, create a fresh selector per document rather than trusting possibly copied storage; reload then requires login and the login page explains this. Closing a tab does not promise server-side logout.
