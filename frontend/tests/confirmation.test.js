import { test } from 'node:test';
import assert from 'node:assert/strict';
import { effectScope } from 'vue';
import { confirmation, settleConfirmation, useConfirm } from '../src/shared/confirmation.js';

test('confirmation waits for a decision and cancellation does not approve', async () => {
  const scope = effectScope();
  const ask = scope.run(() => useConfirm());
  const result = ask('清空购物车？', { title: '清空购物车', danger: true });
  assert.equal(confirmation.value.title, '清空购物车');
  settleConfirmation(false);
  assert.equal(await result, false);
  assert.equal(confirmation.value, null);
  scope.stop();
});

test('overlapping requests cannot approve two actions', async () => {
  const scope = effectScope();
  const ask = scope.run(() => useConfirm());
  const first = ask('创建订单？');
  assert.equal(await ask('创建订单？'), false);
  settleConfirmation(true);
  settleConfirmation(true);
  assert.equal(await first, true);
  scope.stop();
});

test('leaving the requesting page cancels its pending action', async () => {
  const scope = effectScope();
  const ask = scope.run(() => useConfirm());
  const result = ask('删除？');
  scope.stop();
  assert.equal(await result, false);
  assert.equal(confirmation.value, null);
});
