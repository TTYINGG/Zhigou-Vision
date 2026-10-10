import test from 'node:test';
import assert from 'node:assert/strict';
import { uuid } from '../src/shared/uuid.js';
test('secure fallback generates UUIDv4 when randomUUID is unavailable', () => {
  const ids = new Set(Array.from({ length: 200 }, () => uuid({ getRandomValues: crypto.getRandomValues.bind(crypto) })));
  assert.equal(ids.size, 200);
  for (const id of ids) assert.match(id, /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
});
test('no insecure random fallback', () => assert.throws(() => uuid({}), /安全随机/));
