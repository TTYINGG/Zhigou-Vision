// Explicit client contract fixture; live backend/native handler integration is covered by software-miniapp-real.spec.js.
const {test}=require('node:test'),assert=require('node:assert/strict');
let definition;const stored=new Map();
global.wx={getStorageSync:k=>stored.get(k)||'',setStorageSync:(k,v)=>stored.set(k,v),removeStorageSync:k=>stored.delete(k),showToast(){},navigateTo(){}};
global.Page=value=>definition=value;
global.getApp=()=>({globalData:{}});
const api=require('../wxapp/utils/api');require('../wxapp/pages/settings/index');
function page(){const p={...definition,data:structuredClone(definition.data),setData(v){Object.assign(this.data,v);}};p.onShow();return p;}
test('software service diagnostics use only health and recover from failure',async()=>{
 api.setBaseUrl('https://software-fixture.invalid');const calls=[];let fail=true;
 api.request=async path=>{calls.push(path);if(fail)throw Object.assign(new Error('network failure'),{code:'TIMEOUT'});return {ok:true,edition:'software'};};
 const p=page();await p.testConnection();assert.equal(p.data.resultOk,false);assert.equal(p.data.testing,false);
 fail=false;await p.testConnection();assert.equal(p.data.resultOk,true);assert.deepEqual(calls,['/api/health','/api/health']);p.onUnload();
});
test('late service response cannot update a hidden settings page',async()=>{
 let resolve;api.request=()=>new Promise(r=>resolve=r);const p=page(),pending=p.testConnection();p.onHide();resolve({ok:true});await pending;assert.equal(p.data.resultOk,true);assert.notEqual(p.data.result,'门店服务可访问，可登录后选购商品。');p.onUnload();
});
