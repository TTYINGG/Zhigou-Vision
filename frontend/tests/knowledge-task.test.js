import test from 'node:test';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
const require=createRequire(import.meta.url);
let core;try{core=require('../../wxapp/utils/knowledge-task-core.js');}catch{core={};}
const proposal={id:1,revision:1,scenario:{id:'eggs'},scenario_candidates:[],ingredients:[{key:'egg',title:'鸡蛋',state:'needed',bindings:[{key:'egg',title:'鸡蛋',unit_code:'piece',product_ids:[1]}]},{key:'salt',title:'盐',state:'omitted_owned',bindings:[]}]};
test('never invents units or quantities; omitted items cannot become requirements',()=>{assert.equal(typeof core.form,'function');const f=core.form(proposal);assert.equal(f.rows[0].binding,'');assert.equal(f.rows[0].quantity,'');assert.throws(()=>core.body(proposal,f,'key'));f.rows[0].binding=core.bindingId(proposal.ingredients[0].bindings[0]);f.rows[0].quantity='2';f.acknowledged=true;assert.deepEqual(core.body(proposal,f,'key').requirements.map(r=>r.key),['egg']);});
test('unknown units, ambiguous scenario, fractional quantities and missing acknowledgement block confirmation',()=>{assert.equal(typeof core.body,'function');for(const change of [p=>p.ingredients[0].bindings=[],p=>{p.scenario=null;p.scenario_candidates=[{id:'a'},{id:'b'}];}]){const p=structuredClone(proposal);change(p);const f=core.form(p);f.acknowledged=true;assert.throws(()=>core.body(p,f,'k'));}const f=core.form(proposal);f.rows[0].binding=core.bindingId(proposal.ingredients[0].bindings[0]);f.rows[0].quantity='1.5';f.acknowledged=true;assert.throws(()=>core.body(proposal,f,'k'));});
test('retry freezes exact payload and key, while context isolation prevents another account draft restoration',()=>{assert.equal(typeof core.pending,'function');const f=core.form(proposal);f.rows[0].binding=core.bindingId(proposal.ingredients[0].bindings[0]);f.rows[0].quantity='2';f.acknowledged=true;const a=core.pending(proposal,f,null,()=> 'key');f.rows[0].quantity='9';assert.deepEqual(core.pending(proposal,f,a,()=> 'other'),a);assert.notEqual(core.storageKey('user1',1),core.storageKey('user2',1));});
test('same ingredient key with two verified units sends the selected unit and products',()=>{const p=structuredClone(proposal);p.ingredients[0].bindings.push({key:'egg',title:'盒鸡蛋',unit_code:'box',product_ids:[2]});const f=core.form(p);f.rows[0].binding=core.bindingId(p.ingredients[0].bindings[1]);f.rows[0].quantity='2';f.acknowledged=true;assert.deepEqual(core.body(p,f,'key').requirements[0],{key:'egg',title:'盒鸡蛋',unit_code:'box',required_quantity:2,accepted_product_ids:[2],preferred_product_ids:[],locked_product_id:null,mandatory:true});});
test('recompile carries compatible input and requires fresh acknowledgement',()=>{const p=structuredClone(proposal),f=core.form(p);f.rows[0].binding=core.bindingId(p.ingredients[0].bindings[0]);f.rows[0].quantity='3';f.budget='30';f.acknowledged=true;const next=core.mergeForm(p,f);assert.equal(next.rows[0].quantity,'3');assert.equal(next.rows[0].binding,f.rows[0].binding);assert.equal(next.budget,'30');assert.equal(next.acknowledged,false);p.ingredients[0].bindings=[];assert.equal(core.mergeForm(p,f).rows[0].binding,'');});
test('recompile preserves visible owned and excluded ingredient overrides',()=>{const p=structuredClone(proposal);p.ingredients.push({key:'meat',state:'omitted_excluded'});assert.deepEqual(core.overrides(p),{owned_ingredient_keys:['salt'],excluded_ingredient_keys:['meat']});});
test('mini program storage survives process revision changes but remains bound to the login session',()=>{const first=core.sessionScope('https://store.example|session-one|4');const restarted=core.sessionScope('https://store.example|session-one|0');const other=core.sessionScope('https://store.example|session-two|0');assert.equal(core.storageKey(first,1),core.storageKey(restarted,1));assert.notEqual(core.storageKey(first,1),core.storageKey(other,1));});
test('saved server input restores quantities but never acknowledgement',()=>{
 const p={...structuredClone(proposal),status:'draft',input:{budget_cents:2500,rows:[{ingredient_key:'egg',included:true,key:'egg',unit_code:proposal.ingredients[0].bindings[0].unit_code,quantity:3}]}};
 const f=core.form(p);assert.equal(f.budget,'25.00');assert.equal(f.rows[0].quantity,'3');assert.equal(f.acknowledged,false);
 const saved=core.saveBody(p,f);assert.equal(saved.input.rows[0].quantity,3);assert.ok(!('acknowledged' in saved.input));
});
test('newer server revision wins and unknown confirmation keeps its original request',()=>{
 const p={...structuredClone(proposal),revision:2,status:'draft',input:{budget_cents:null,rows:[]}},local=core.form(p);local.rows[0].quantity='9';
 assert.equal(core.restore(p,{revision:1,form:local}).form.rows[0].quantity,'');
 const pending={expected_revision:1,idempotency_key:'original'};assert.deepEqual(core.restore(p,{revision:1,form:local,pending}).pending,pending);
});

test('saved incomplete quantity survives local restore with unit still unknown',()=>{
 const p={...structuredClone(proposal),status:'draft',input:{budget_cents:null,rows:[{ingredient_key:'egg',included:true,key:null,unit_code:null,quantity:3}]}};
 const saved=core.form(p),restored=core.restore(p,{revision:p.revision,form:saved}).form;
 assert.equal(restored.rows[0].quantity,'3');assert.equal(restored.rows[0].binding,'');assert.equal(restored.acknowledged,false);
});
