const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const Tools=require('../wxapp/utils/layout-tools'),StoreModel=require('../wxapp/utils/store-model');
const layout=JSON.parse(fs.readFileSync(path.join(__dirname,'../backend/src/zhigou/resources/store_layout.json'),'utf8'));
layout.floors=[{id:'floor-1',name:'一楼',width:20,depth:16},{id:'upper',name:'二楼',width:40,depth:40}];layout.walls=[];layout.modules=[];
layout.shelves.forEach(s=>{s.floor_id='floor-1';s.rotation=0;});
const captured=Tools.capture(layout,'floor-1','零售区组合');
const placed=Tools.instantiate(layout,captured,'upper',{x:20,z:20},37);
assert(placed.shelves.every(s=>s.rotation===37&&s.floor_id==='upper'&&Tools.inside(s,layout.floors[1])));
assert(placed.shelves.every(s=>!layout.shelves.some(old=>old.id===s.id||old.name===s.name)));
assert.throws(()=>Tools.instantiate(layout,captured,'upper',{x:0,z:0},37),/边界/);
assert.equal(layout.shelves.length,8,'Module insertion must not mutate the draft until validated');
const object={x:0,z:0,width:4,depth:1,rotation:45};assert(!Tools.inside(object,layout.floors[0]));Tools.clampPosition(object,layout.floors[0]);assert(Tools.inside(object,layout.floors[0]));
const ctx={clearRect(){},beginPath(){},closePath(){},fill(){},stroke(){},fillRect(){},fillText(){},moveTo(){},lineTo(){},measureText:t=>({width:t.length*7})};
const model=new StoreModel(ctx,600,500);model.setLayout({...layout,shelves:placed.shelves});model.setFloor('upper');
const shelf=placed.shelves[0],centre=model.objectProject(shelf.x+shelf.width/2,0,shelf.z+shelf.depth/2,shelf);
assert.deepEqual(centre,model.project(shelf.x+shelf.width/2,0,shelf.z+shelf.depth/2));
const face=model.hits.at(-1);assert.equal(model.hitTest(face.points.reduce((s,p)=>s+p.x,0)/4,face.points.reduce((s,p)=>s+p.y,0)/4),face.id);

function loadPage(name,service){let definition;const api={getSessionContext:()=> 'test',isSessionCurrent:context=>context==='test',subscribeSession:()=>()=>{},toUserMessage:e=>e.message};const helperModule={exports:{}};vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../wxapp/utils/session-page.js'),'utf8'),{module:helperModule,require:()=>api,console});const file=path.join(__dirname,'../wxapp/pages',name,'index.js');vm.runInNewContext(fs.readFileSync(file,'utf8'),{Page:d=>definition=d,require:specifier=>specifier.endsWith('/session-page')?helperModule.exports:specifier.endsWith('/supermarket')?service:specifier.endsWith('/layout-tools')?Tools:specifier.endsWith('/store-model')?StoreModel:api,wx:{enableAlertBeforeUnload(){},disableAlertBeforeUnload(){},pageScrollTo(){},showModal:({success})=>success({confirm:true})},console});const page={...definition,data:JSON.parse(JSON.stringify(definition.data)),setData(updates){Object.entries(updates).forEach(([key,value])=>{const parts=key.split('.');let target=this.data;parts.slice(0,-1).forEach(part=>target=target[part]);target[parts.at(-1)]=value;});}};return page;}
(async()=>{
 let stored,revision=1;
 const page=loadPage('store-editor',{saveMap:async(l,r)=>{assert.equal(r,revision);stored=Tools.clone(l);return {layout:stored,revision:++revision};}});
 Object.assign(page,{layout:Tools.clone(layout),floorId:'floor-1',revision,selectedId:layout.shelves[0].id,saved:JSON.stringify(layout),undo:[],redo:[],model});page.refresh();
 page.setData({'selected.rotation':37});page.applyObject();assert.equal(page.object().rotation,37);assert(page.data.dirty);
 page.history({currentTarget:{dataset:{action:'undo'}}});assert.equal(page.object().rotation,0);page.history({currentTarget:{dataset:{action:'redo'}}});assert.equal(page.object().rotation,37);
 page.setData({moduleName:'组合'});page.capture();assert.equal(page.layout.modules.length,1);
 page.addFloor();assert.equal(page.layout.floors.length,3);page.setData({tool:'standard'});page.place({x:10,z:8});const added=page.object();assert(added);page.setData({'selected.rotation':47});page.applyObject();assert.equal(added.rotation,47);
 const point=model.project(added.x+added.width/2,1,added.z+added.depth/2);page.model.hitTest=()=>added.id;page.touchStart({touches:[point]});page.touchMove({touches:[{x:point.x+20,y:point.y+20}]});page.touchEnd();assert(Tools.inside(page.object(),page.floor()));
 await page.save();assert(!page.data.dirty);assert.equal(stored.floors.length,3);assert.equal(stored.modules.length,1);
 const conflict=loadPage('store-editor',{saveMap:async()=>{throw Error('布局已被其他窗口修改');}});Object.assign(conflict,{layout:Tools.clone(layout),floorId:'floor-1',selectedId:null,revision:0,saved:'',undo:[],redo:[],model});conflict.refresh();await conflict.save();assert(conflict.data.dirty);assert.match(conflict.data.error,/其他窗口/);
 const demo=loadPage('rag-demo',{plan:async(p,enabled)=>({purpose:p,items:enabled?[{id:1}]:[],rag:{enabled}})});await demo.run();assert.equal(demo.data.baseline.items.length,0);assert.equal(demo.data.enhanced.items.length,1);assert(!demo.data.busy);
 console.log('Module rotation/placement, geometry picking, mini editor drag/undo/save/conflict and RAG comparison passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
