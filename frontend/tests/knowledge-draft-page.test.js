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

test('native current discovery restores server form and late save does not alter a hidden page',async()=>{
  let paths=[];const saved=proposal(6);saved.input={budget_cents:1234,rows:[{ingredient_key:'egg',included:true,key:'egg',unit_code:'piece',quantity:3}]};
  api.request=async path=>{paths.push(path);return {api_version:'1.0.2',bridge_version:'1.1.0',proposal:saved};};
  const instance=page();instance.onLoad({});await instance.onShow();
  assert.equal(paths[0],'/api/shopping/task-drafts/current');assert.equal(instance.data.form.rows[0].quantity,'3');assert.equal(instance.data.form.budget,'12.34');assert.equal(instance.data.form.acknowledged,false);
  const pending=deferred();api.request=()=>pending.promise;const saving=instance.saveInput();instance.onHide();pending.resolve({api_version:'1.0.2',bridge_version:'1.1.0',proposal:{...saved,revision:2}});await saving;
  assert.equal(instance.data.proposal.revision,1);assert.equal(instance.data.message,'');instance.onUnload();
});

test('native history discards another account response and stale archive confirmation cannot write',async()=>{
  const pending=deferred();let writes=0;api.request=()=>pending.promise;
  const instance=page();instance.visible=true;instance.data.proposal=proposal(1);instance.data.form=core.form(instance.data.proposal);
  const loading=instance.loadHistory();instance.onHide();pending.resolve({api_version:'1.0.2',bridge_version:'1.1.0',proposals:[{id:1,status:'draft',revision:1,purpose:'顾客隐私'}],next_cursor:null});await loading;
  assert.deepEqual(instance.data.history,[]);
  instance.visible=true;global.wx.showModal=options=>{global.archiveModal=options;};api.request=async()=>{writes++;};
  const archiving=instance.archive();instance.onHide();global.archiveModal.success({confirm:true});await archiving;assert.equal(writes,0);instance.onUnload();
});
