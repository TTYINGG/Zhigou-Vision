const assert = require('node:assert/strict');
const storage = {}; const pending = []; const app = {globalData:{}};
global.getApp = () => app;
global.wx = {getStorageSync:k=>storage[k]||'',setStorageSync:(k,v)=>storage[k]=v,removeStorageSync:k=>delete storage[k],request:o=>pending.push(o),uploadFile:o=>pending.push(o),downloadFile:o=>pending.push(o)};
const api = require('../wxapp/utils/api'); const cache = require('../wxapp/utils/order-cache');
async function main(){
 for (const invalid of ['http://user@host','http://host?x=1','http://host#fragment','http://host:0','http://host:99999']) assert.throws(()=>api.normalizeBaseUrl(invalid));
 assert.equal(api.normalizeBaseUrl('HTTPS://Example.COM:00443/'),'https://example.com');
 api.setBaseUrl('HTTP://Example.COM:80/'); api.setAuthToken('token-A');
 cache.putOrders([{order_number:'A',items:[{id:1}]}]); cache.putOrders([]);
 assert.deepEqual(cache.getOrders(),[], 'empty server list replaces cache');
 cache.putOrder({order_number:'A'}); api.clearAuthToken(); assert.deepEqual(cache.getOrders(),[], 'logout removes A');
 api.setAuthToken('token-B'); assert.deepEqual(cache.getOrders(),[], 'B cannot see A');
 api.setBaseUrl('http://EXAMPLE.com/'); assert.equal(api.getAuthToken(),'token-B','equivalent origin preserves session');
 for(const kind of ['request','requestBinary','upload','download']){
  const task = kind==='upload'?api.upload('/file','/local'):api[kind]('/file'); const sent=pending.shift();
  assert.equal(sent.header['X-User-Token'],'token-B'); api.clearAuthToken(); api.setAuthToken('token-B');
  sent.success({statusCode:200,data:{ok:true},tempFilePath:'/tmp/file'});
  await assert.rejects(task,e=>e.code==='SESSION_CHANGED',`${kind} rejects stale success`);
 }
 for (const kind of ['request','requestBinary','upload','download']) {
  const task=kind==='upload'?api.upload('/file','/local'):api[kind]('/file'); const sent=pending.shift();
  api.setBaseUrl('http://new.example');sent.fail({errMsg:'network fail'});
  await assert.rejects(task,e=>e.code==='SESSION_CHANGED',`${kind} rejects stale failure`);
  api.setBaseUrl('http://example.com');api.setAuthToken('token-B');
 }
 storage.smartCartUserToken='legacy-token';delete storage.smartCartUserScope;
 assert.equal(api.getAuthToken(),'','legacy unscoped token expires');
 assert.ok(!JSON.stringify(Object.keys(storage)).includes('token-B'));
 api.setBaseUrl('https://other.example'); assert.equal(api.getAuthToken(),'');
 for (const kind of ['request','requestBinary','upload','download']) {const options={header:{'x-user-token':'stale-token'}};const task=kind==='upload'?api.upload('/file','/local','file',options):api[kind]('/file',options);const sent=pending.shift();assert.ok(!Object.keys(sent.header).some(key=>key.toLowerCase()==='x-user-token'),'caller cannot inject stale auth header');sent.success({statusCode:200,data:{ok:true},tempFilePath:'/tmp/file'});await task;}
 const health=api.request('/api/health'); const sent=pending.shift(); assert.equal(sent.header['X-User-Token'],undefined);
 sent.success({statusCode:200,data:{ok:true}});await health;
 assert.equal(api.toUserMessage({code:'INVALID_CREDENTIALS',statusCode:401,message:'账号或密码错误'}),'账号或密码错误');
 assert.equal(api.isAuthError({code:'INVALID_CREDENTIALS',statusCode:401}),false);
 assert.equal(api.toUserMessage({code:'INVALID_CREDENTIALS',statusCode:401,message:'旧密码不正确'}),'旧密码不正确');
 assert.equal(api.toUserMessage({code:'AUTH_REQUIRED',statusCode:401}),'请先登录会员账号');
 assert.equal(api.toUserMessage(new Error('库存不足'),'order'),'库存不足');
 assert.equal(api.toUserMessage(new Error('TypeError: 无法读取 undefined'),'order'),'订单服务暂时不可用，请稍后重试');
 console.log('Mini-app session and cache reliability passed');
}
main().catch(e=>{console.error(e);process.exitCode=1;});
