const assert = require('node:assert/strict');
const StoreModel = require('../wxapp/utils/store-model');
const base = require('../backend/src/zhigou/resources/store_layout.json');
const ctx = {clearRect(){},beginPath(){},closePath(){},fill(){},stroke(){},fillRect(){},fillText(){},moveTo(){},lineTo(){},measureText(t){return {width:t.length*7};}};
function contains(x,y,points) {
  let inside=false;
  for(let i=0,j=points.length-1;i<points.length;j=i++) {
    const a=points[i],b=points[j];
    if((a.y>y)!==(b.y>y)&&x<(b.x-a.x)*(y-a.y)/(b.y-a.y)+a.x)inside=!inside;
  }
  return inside;
}
function depthAt(x,y,points) {
  const [a,b,c]=points;
  const det=(b.x-a.x)*(c.y-a.y)-(b.y-a.y)*(c.x-a.x);
  if(Math.abs(det)<1e-8)return -Infinity;
  const u=((x-a.x)*(c.y-a.y)-(y-a.y)*(c.x-a.x))/det;
  const v=((b.x-a.x)*(y-a.y)-(b.y-a.y)*(x-a.x))/det;
  return a.depth+u*(b.depth-a.depth)+v*(c.depth-a.depth);
}
class CapturedModel extends StoreModel {
  draw(){this.sourceFaces=[];super.draw();}
  box(...args){const faces=args[7],start=faces.length;super.box(...args);this.sourceFaces.push(...faces.slice(start));}
}
const scene={...base,shelves:base.shelves.slice(0,2).map((s,i)=>({...s,x:6+i*2,z:5+i,rotation:i?137:31,kind:i?'double':'fridge',levels:4})),walls:[{id:'wall',name:'遮挡墙',x:4,z:8,width:11,depth:.2,height:2.8,rotation:23,color:'#bbbbbb'}]};
const model=new CapturedModel(ctx,640,480);
model.setLayout(scene);
let checked=0;
for(const tilt of [.28,.63,1.2])for(let angle=0;angle<360;angle+=15) {
  model.yaw=angle*Math.PI/180;model.tilt=tilt;model.draw();
  const originals=model.sourceFaces.map(face=>({...face,points:face.worldPoints.map(p=>model.project(p.x,p.y,p.z))}));
  // Independent per-pixel depth oracle against the original, unsplit box faces.
  // A centre-depth painter fails this check, even when shelf IDs are identical.
  for(let y=75;y<410;y+=17)for(let x=70;x<580;x+=19) {
    const candidates=originals.filter(face=>contains(x,y,face.points));
    if(!candidates.length)continue;
    const nearest=Math.max(...candidates.map(face=>depthAt(x,y,face.points)));
    const painted=model.hits.filter(face=>contains(x,y,face.points)).at(-1);
    assert(painted,`Missing surface at ${angle}/${tilt}`);
    assert(Math.abs(depthAt(x,y,painted.points)-nearest)<1e-5,`Hidden face painted in front at ${angle}/${tilt}, ${x},${y}`);
    assert.equal(model.hitTest(x,y),painted.id);
    assert(model.occluded({x,y,depth:nearest-.1}));
    assert(!model.occluded({x,y,depth:nearest+.1}));
    checked++;
  }
  assert.equal(ctx.globalAlpha,1);
}
assert(checked>2000);
const cached=model.geometryTree;model.orbit(20,0);assert.equal(model.geometryTree,cached);
scene.shelves[0].rotation+=19;model.setLayout(scene);assert.notEqual(model.geometryTree,cached);
const tiny={...base,shelves:[{...base.shelves[0],width:.6,depth:.6,height:.3,levels:10,kind:'double'}],walls:[]};
const boxes=[];
const tinyModel=new StoreModel(ctx,640,480),originalBox=tinyModel.box;
tinyModel.box=function(...args){boxes.push(args);return originalBox.apply(this,args);};
tinyModel.setLayout(tiny);
const shelf=tiny.shelves[0],goods=boxes.filter(args=>args[6]===shelf.color);
assert(goods.length);
for(const [x,y,z,w,h,d] of goods) {
  assert(w>0&&h>0&&d>0);
  assert(x+w<=shelf.x+.25+1e-7 || x>=shelf.x+.35-1e-7,'Product crosses the centre divider');
  assert(z>=shelf.z+.1 && z+d<=shelf.z+shelf.depth-.1);
  const pitch=(shelf.height-Math.min(.12,shelf.height*.08))/shelf.levels;
  const level=Math.floor((y-Math.min(.12,shelf.height*.08))/pitch);
  assert(y+h<=Math.min(.12,shelf.height*.08)+(level+1)*pitch+1e-7,'Product crosses the next board');
}
console.log(`Occlusion, opaque walls, hidden labels and picking verified at ${checked} samples across 72 viewpoints; geometry cache invalidation passed.`);
