import { test } from 'node:test';
import assert from 'node:assert/strict';
import { effectScope } from 'vue';
import { confirmation, settleConfirmation, useConfirm, bindConfirmationRouter } from '../src/shared/confirmation.js';
import { createMemoryHistory, createRouter } from 'vue-router';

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

async function routedConfirmation() {
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/cart', component: {} }] });
  await router.push('/cart');
  const unbind = bindConfirmationRouter(router);
  const scope = effectScope();
  const ask = scope.run(() => useConfirm());
  return { router, ask, cleanup() { scope.stop(); unbind(); } };
}
function navigated(router) {
  return new Promise(resolve => { const remove = router.afterEach(() => { remove(); resolve(); }); });
}
test('operation approval returns to the source before executing and cannot be replayed', async () => {
  const { router, ask, cleanup } = await routedConfirmation();
  const opened = navigated(router);
  const result = ask('结算？', { presentation: 'page' });
  await opened;
  assert.ok(router.currentRoute.value.query.operation);
  settleConfirmation(true);
  assert.equal(await result, true);
  assert.equal(router.currentRoute.value.fullPath, '/cart');
  const forward = navigated(router);
  router.forward();
  await forward;
  assert.equal(confirmation.value, null);
  cleanup();
});
test('browser back cancels a pending operation', async () => {
  const { router, ask, cleanup } = await routedConfirmation();
  const opened = navigated(router);
  const result = ask('删除？', { presentation: 'page' });
  await opened;
  router.back();
  assert.equal(await result, false);
  cleanup();
});

 test('simple confirmations stay on the current page even with a router', async () => {
  const { router, ask, cleanup } = await routedConfirmation();
  const result = ask('清空购物车？');
  assert.equal(confirmation.value.presentation, 'dialog');
  assert.equal(router.currentRoute.value.fullPath, '/cart');
  settleConfirmation(false);
  assert.equal(await result, false);
  cleanup();
});
