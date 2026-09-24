const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const StoreModel = require("../wxapp/utils/store-model");
const layout = JSON.parse(fs.readFileSync(path.join(__dirname,"../backend/src/zhigou/resources/store_layout.json"),"utf8"));
const ctx = {
  clearRect(){}, beginPath(){}, closePath(){}, fill(){}, stroke(){}, fillRect(){}, fillText(){},
  moveTo(x,y){assert(Number.isFinite(x)&&Number.isFinite(y));},
  lineTo(x,y){assert(Number.isFinite(x)&&Number.isFinite(y));},
  measureText(text){return {width:text.length*7};},
};
const model = new StoreModel(ctx,390,370);
model.setLayout(layout);
const initial = model.project(0,0,0);
for(let index=0;index<8;index++){
  model.orbit(45,3);
  assert(model.hits.length>0);
  // The last face is foremost: its centre must select its own shelf after orbiting.
  const face=model.hits[model.hits.length-1];
  const x=face.points.reduce((sum,p)=>sum+p.x,0)/face.points.length;
  const y=face.points.reduce((sum,p)=>sum+p.y,0)/face.points.length;
  assert.equal(model.hitTest(x,y),face.id);
}
assert.notDeepEqual(model.project(0,0,0),initial);
model.select("fruit-a01",2);assert.equal(model.level,2);
model.zoomBy(999);assert.equal(model.zoom,2.4);
model.zoomBy(0.001);assert.equal(model.zoom,0.65);
model.reset();assert.deepEqual(model.project(0,0,0),initial);
model.select(null,null);assert.equal(model.shelfId,null);
console.log("3D projection, orbit, shelf picking, selection and zoom bounds passed");

layout.floors=[{id:"floor-1",name:"1楼",width:20,depth:16},{id:"floor-2",name:"2楼",width:30,depth:20}];
layout.shelves.forEach(shelf=>{shelf.floor_id="floor-1";});
layout.shelves[0].floor_id="floor-2";
layout.walls=[{id:"test-wall",floor_id:"floor-2",x:0,z:0,width:15,depth:.2,height:3,color:"#bbbbbb"}];
model.setLayout(layout);model.select(layout.shelves[0].id,2);
assert.equal(model.floorId,"floor-2");assert.equal(model.viewLayout.shelves.length,1);
assert(model.hits.some(hit=>hit.id==="test-wall"));
for (const [x,z] of [[0,0],[5,8],[29,19]]) {
  const screen=model.project(x,0,z),world=model.groundPoint(screen.x,screen.y);
  assert(Math.abs(world.x-x)<1e-8&&Math.abs(world.z-z)<1e-8);
}
model.setFloor("floor-1");assert(!model.hits.some(hit=>hit.id==="test-wall"));
console.log("Floor switching, walls, auto-location and editor ground projection passed");
