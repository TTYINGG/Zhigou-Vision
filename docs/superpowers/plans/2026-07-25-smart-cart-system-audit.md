# Smart Cart System Audit Plan

> For agentic workers: execute the checklist with test-first changes and verify each boundary before claiming completion.

**Goal:** Trace and harden the complete K230-to-browser shopping-cart flow, with reliable device status, clear data provenance, and no regressions in cart or order behavior.

**Architecture:** The K230 emits authoritative JSON Lines over USB serial. The Flask app owns serial lifecycle and runtime state, the database module owns product/cart/order persistence, and the browser polls the state endpoint while the simulator uses a separate HTTP snapshot route. Hardware and simulator state must remain distinguishable.

**Tech Stack:** Python 3, Flask, pyserial, SQLite, vanilla JavaScript, pytest.

## Global Constraints

- Do not mark HTTP simulator traffic as hardware online.
- A serial snapshot must identify its serial port and source.
- Serial open/read failures must be visible through the state endpoint and dashboard.
- Preserve authoritative snapshot semantics: omitted products are removed from the cart.
- Keep order records independent from current-cart clearing.
- Verify with the complete Python test suite, compile checks, and API/browser checks where available.

## Tasks

- [x] Establish the current process/state baseline and identify stale-process or stale-state confusion.
- [x] Test and harden serial open, read, reconnect, stop, and snapshot provenance behavior.
- [x] Test and harden frontend polling, mutation ordering, status rendering, and simulator separation.
- [x] Test database cart replacement, checkout, clearing, and historical-order invariants.
- [x] Validate K230 JSON Lines output, five-frame stabilization, empty snapshots, and independent startup documentation.
- [x] Run full verification and document remaining real-hardware-only checks.

## Result

The source-level audit passed all 43 Python tests, compile checks, and whitespace checks. The remaining acceptance step is physical: start this checkout on the target computer, connect the K230 on COM3, and confirm a serial snapshot reports `connected: true`, `port: COM3`, and `last_snapshot_source: serial`.
