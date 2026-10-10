const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
function load({token='',summary=null,gifts=[],failure=null}){
 let definition,loginPage=null,cleared=false;
 const listeners=new Set();
 const api={getSessionContext:()=>token,isSessionCurrent:context=>context===token,isSessionChanged:e=>e.code==='SESSION_CHANGED',subscribeSession:listener=>{listeners.add(listener);return()=>listeners.delete(listener);},getAuthToken:()=>token,clearAuthToken:()=>{token='';cleared=true;listeners.forEach(fn=>fn());},isAuthError:e=>e.statusCode===401,toUserMessage:e=>e.message,request:async url=>{if(url==='/api/gifts'){if(failure)throw Error(failure);return {gifts};}if(summary instanceof Error&&token)throw summary;return token?summary:null;}};
 const helperModule={exports:{}};vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../wxapp/utils/session-page.js'),'utf8'),{module:helperModule,require:()=>api,console});
 vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../wxapp/pages/points-mall/index.js'),'utf8'),{Page:d=>definition=d,require:p=>p.endsWith('/session-page')?helperModule.exports:p.endsWith('/api')?api:{rewardImage:id=>'image-'+id},wx:{switchTab:({url})=>loginPage=url,showToast(){},navigateBack(){throw Error('商城不应在未登录时自动退出');}},console});
 const page={...definition,data:JSON.parse(JSON.stringify(definition.data)),setData:update=>Object.assign(page.data,update)};
 return {page,get loginPage(){return loginPage;},get cleared(){return cleared;}};
}
(async()=>{
 const gift={id:42,name:'新上架礼品',points_cost:10,stock_quantity:2};
 const guest=load({gifts:[gift]});await guest.page.loadMall();assert.equal(guest.page.data.gifts.length,1);assert.equal(guest.page.data.user,null);assert(!guest.page.data.loading);guest.page.redeemGift({currentTarget:{dataset:{id:42}}});assert.equal(guest.loginPage,'/pages/member/index');
 const member=load({token:'valid',summary:{user:{id:1,points:20},points_ledger:[],redemptions:[]},gifts:[gift]});await member.page.loadMall();assert.equal(member.page.data.user.id,1);assert.equal(member.page.data.gifts[0].id,42);
 const expired=load({token:'expired',summary:Object.assign(Error('登录过期'),{statusCode:401}),gifts:[gift]});await expired.page.loadMall();assert(expired.cleared);assert.equal(expired.page.data.gifts.length,1);assert(!expired.page.data.user);assert(!expired.page.data.loading);
 const empty=load({gifts:[]});await empty.page.loadMall();assert.equal(empty.page.data.gifts.length,0);assert(!empty.page.data.loading);
 const offline=load({failure:'连接失败'});await offline.page.loadMall();assert.equal(offline.page.data.error,'连接失败');assert(!offline.page.data.loading);
 console.log('Mall guest browsing, login entry, demo account, expired session, empty catalog and network failure passed');
})().catch(e=>{console.error(e);process.exitCode=1;});
