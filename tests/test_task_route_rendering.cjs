const {test}=require('node:test'),assert=require('node:assert/strict');
const StoreModel=require('../wxapp/utils/store-model');
test('shared plan model preserves x/z through rotation and zoom, and never joins floors',()=>{
  const lines=[];let vertices=[];
  const ctx={clearRect(){lines.length=0;},beginPath(){vertices=[];},moveTo(x,y){vertices.push({x,y});},lineTo(x,y){vertices.push({x,y});},closePath(){},fill(){},stroke(){if(this.strokeStyle==='#087f78')lines.push([...vertices]);},fillRect(){},fillText(){}};
  const model=new StoreModel.PlanView(ctx,640,440),layout={floors:[{id:'f1',width:10,depth:8},{id:'f2',width:10,depth:8}],shelves:[{id:'rotated',floor_id:'f1',x:3,z:3,width:2,depth:1,rotation:45,name:'货架',color:'#bbbbbb'}],walls:[],fixtures:[]};
  model.setLayout(layout);const routes=[{floorId:'f1',points:[{x:1,z:1},{x:2,z:1},{x:2,z:2}]},{floorId:'f2',points:[{x:8,z:8}]}];model.setRoutes(routes);
  for(const angle of [0,1,2,3]){model.orbit(angle*35);model.zoomBy(1.1);for(const p of routes[0].points){const screen=model.project(p.x,0,p.z),back=model.groundPoint(screen.x,screen.y);assert.ok(Math.abs(p.x-back.x)<1e-9);assert.ok(Math.abs(p.z-back.z)<1e-9);}assert.deepEqual(lines[0],routes[0].points.map(p=>model.project(p.x,0,p.z)));assert.equal(lines.length,1);}
  const centre=model.objectProject(4,0,3.5,layout.shelves[0]);assert.equal(model.hitTest(centre.x,centre.y),'rotated');
  routes[0].points[0].x=9;assert.equal(model.routes[0].points[0].x,1,'renderer owns a defensive copy');
  model.setFloor('f2');assert.equal(lines.length,1);assert.equal(lines[0].length,1);assert.equal(model.hits.length,0);
  assert.throws(()=>model.setRoutes([{floorId:'missing',points:[{x:1,z:1}]}]),/楼层/);
  assert.throws(()=>model.setRoutes([{floorId:'f1',points:[{x:11,z:1}]}]),/范围/);
  model.setLayout(null);assert.equal(model.hits.length,0);assert.equal(lines.length,0);
});
