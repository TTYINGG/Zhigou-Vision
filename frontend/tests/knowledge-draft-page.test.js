import test from 'node:test';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
const require=createRequire(import.meta.url);
const api=require('../../wxapp/utils/api.js');
const core=require('../../wxapp/utils/knowledge-task-core.js');
const stored=new Map(),redirects=[];
global.wx={getStorageSync:key=>stored.get(key),setStorageSync:(key,value)=>stored.set(key,value),removeStorageSync:key=>stored.delete(key),redirectTo:options=>redirects.push(options.url)};
global.Page=definition=>{global.pageDefinition=definition;};
api.getSessionContext=()=> 'test-session|1';
api.isSessionCurrent=context=>context==='test-session|1';
api.subscribeSession=()=>()=>{};
require('../../wxapp/pages/knowledge-draft/index.js');
function deferred(){let resolve;const promise=new Promise(r=>{resolve=r;});return {promise,resolve};}
function page(){const instance={...global.pageDefinition,data:structuredClone(global.pageDefinition.data),setData(patch){Object.assign(this.data,patch);}};instance.onLoad({id:'1'});return instance;}
const proposal=id=>({id,revision:1,status:'draft',scenario:{id:'meal'},ingredients:[{key:'egg',title:'鸡蛋',state:'needed',bindings:[{key:'egg',title:'鸡蛋',unit_code:'piece',product_ids:[1]}]}]});
const response=id=>({api_version:'1.0.2',bridge_version:'1.0.0',proposal:proposal(id)});

test('late mini program read cannot overwrite a newer draft response',async()=>{
  const first=deferred(),second=deferred();let calls=0;api.request=()=>++calls===1?first.promise:second.promise;
  const instance=page();const one=instance.onShow(),two=instance.load();
  second.resolve(response(2));await two;first.resolve(response(1));await one;
  assert.equal(instance.data.proposal.id,2);
  instance.onUnload();
});

test('late mini program confirm cannot redirect after leaving the page',async()=>{
  redirects.length=0;const pending=deferred();api.request=()=>pending.promise;
  const instance=page();instance.visible=true;instance.data.proposal=proposal(1);instance.data.form=core.form(instance.data.proposal);
  instance.data.form.rows[0].binding=core.bindingId(instance.data.proposal.ingredients[0].bindings[0]);
  instance.data.form.rows[0].quantity='2';instance.data.form.acknowledged=true;
  const confirming=instance.submit();instance.onHide();pending.resolve({task:{id:9}});await confirming;
  assert.deepEqual(redirects,[]);instance.onUnload();
});
