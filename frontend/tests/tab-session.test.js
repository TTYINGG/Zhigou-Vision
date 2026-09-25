import test from "node:test";
import assert from "node:assert/strict";
import { claimTabSession } from "../src/shared/tab-session.js";

const storage = (value = null) => ({ value,
  getItem() { return this.value; }, setItem(key, next) { this.value = next; },
});
function lockManager() {
  const held = new Set();
  return {
    async request(name, options, callback) {
      if (held.has(name)) return callback(null);
      held.add(name);
      try { return await callback({ name }); }
      finally { held.delete(name); }
    },
  };
}

test("copied storage cannot reuse an owned selector without asking the original tab", async () => {
  const locks = lockManager(), originalStorage = storage("1".repeat(32));
  const original = await claimTabSession(originalStorage, locks, () => "2".repeat(32));
  const copy = await claimTabSession(storage(original.selector), locks, () => "3".repeat(32));
  assert.notEqual(copy.selector, original.selector);
  // Original renderer need not process a message or meet a response deadline.
  original.release(); copy.release();
});

test("refresh reclaims a released selector", async () => {
  const locks = lockManager(), saved = storage();
  const first = await claimTabSession(saved, locks, () => "1".repeat(32));
  first.release();
  await Promise.resolve();
  const refreshed = await claimTabSession(saved, locks, () => "2".repeat(32));
  assert.equal(refreshed.selector, first.selector);
  refreshed.release();
});

test("without Web Locks copied storage is discarded instead of sharing a session", async () => {
  const saved = storage("1".repeat(32));
  const tab = await claimTabSession(saved, undefined, () => "2".repeat(32));
  assert.equal(tab.selector, "2".repeat(32));
  assert.equal(saved.value, tab.selector);
});

test("lock manager failure fails closed", async () => {
  await assert.rejects(claimTabSession(storage("1".repeat(32)), {
    request: async () => { throw new Error("unavailable"); },
  }, () => "2".repeat(32)), /unavailable/);
});
