const assert=require('node:assert/strict');const storage={},timers=new Map();let counter=0,definition,navigations=0,toasts=0;
global.setTimeout=fn=>{const id=++counter;timers.set(id,fn);return id;};global.clearTimeout=id=>timers.delete(id);
global.getApp=()=>({globalData:{}});global.wx={getStorageSync:k=>storage[k]||'',setStorageSync:(k,v)=>storage[k]=v,removeStorageSync:k=>delete storage[k],showToast:()=>toasts++,navigateTo:()=>navigations++,showModal:o=>{global.modal=o;}};
const api=require('../wxapp/utils/api');global.Page=d=>definition=d;require('../wxapp/pages/cart/index');
const p={...definition,data:JSON.parse(JSON.stringify(definition.data)),setData(v){Object.assign(this.data,v)}};
const flush=async()=>{for(let i=0;i<12;i++)await Promise.resolve();};
(async()=>{
  api.setBaseUrl('http://example.com');api.setAuthToken('A');p.onLoad();p.visible=true;p.visibilityToken=1;p.data.cart={items:[{product_id:12,quantity:1}]};
  let resolveWrite,posts=0;api.request=()=>{posts++;return new Promise(r=>resolveWrite=r);};
  p.checkout();p.onHide();resolveWrite({cart:{items:[]},order:{order_number:'ACK-A',payment_status:'pending'}});await flush();assert.equal(navigations,0);assert.equal(toasts,0);assert.equal(p.pendingMutation,false);assert.equal(p.data.cart.items.length,1,'hidden response cannot replace visible draft');
  p.visible=true;p.visibilityToken++;p.data.mutationBusy=false;p.removeItem({currentTarget:{dataset:{id:12}}});p.onHide();modal.success({confirm:true});await flush();assert.equal(posts,1,'stale remove confirmation cannot submit');
  p.visible=true;p.visibilityToken++;const clearing=p.clearCart();p.onHide();modal.success({confirm:true});await clearing;assert.equal(posts,1,'stale clear confirmation cannot submit and must settle');
  p.onUnload();assert.equal(timers.size,0);console.log('Mini-app cart checkout and remove lifecycle passed');
})().catch(e=>{console.error(e);process.exitCode=1;});
