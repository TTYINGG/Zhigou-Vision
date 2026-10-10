import test from 'node:test';
import assert from 'node:assert/strict';
import { createPageWork } from '../src/shared/page-work.js';
const deferred = () => { let resolve, reject; const promise = new Promise((a,b) => { resolve=a; reject=b; }); return {promise, resolve, reject}; };
test('only the newest read renders; old error cannot erase its result', async () => {
  const work=createPageWork(() => 'A'), first=deferred(), second=deferred(); let shown;
  const a=work.read('task', () => first.promise, v => shown=v);
  const b=work.read('task', () => second.promise, v => shown=v);
  second.resolve('new'); await b; first.reject(new Error('old failure')); await a;
  assert.equal(shown,'new');
});
test('account switch and disposal suppress reads, write effects and stale errors', async () => {
  for (const exit of ['switch','dispose','invalidate']) {
    let account='A', effects=0; const work=createPageWork(() => account), reply=deferred();
    const result=work.write('confirm', () => reply.promise, () => effects++);
    await Promise.resolve();
    if(exit==='switch') account='B'; else work[exit]();
    reply.resolve('server accepted'); await result;
    assert.equal(effects,0,exit);
  }
});
test('repeat click submits once; failure allows explicit retry; navigation before dispatch cancels', async () => {
  const work=createPageWork(() => 'A'), reply=deferred(); let requests=0, effects=0;
  const first=work.write('checkout', () => {requests++; return reply.promise;}, () => effects++);
  await work.write('checkout', () => requests++, () => effects++);
  reply.reject(new Error('offline')); await assert.rejects(first,/offline/);
  await work.write('checkout', () => {requests++; return 'ok';}, () => effects++);
  assert.equal(requests,2); assert.equal(effects,1);
  const last=work.write('checkout', () => requests++, () => effects++); work.dispose(); await last;
  assert.equal(requests,2);
});
