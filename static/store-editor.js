/* Merchant layout drafts, manipulation and optimistic persistence. */
const $ = id => document.getElementById(id);
const copy = value => JSON.parse(JSON.stringify(value));
const canvas = $("editor-canvas");
const model = new StoreModel(canvas.getContext("2d"),1,1);
const kinds = {wall:"墙体",standard:"普通货架",double:"双面货架",fridge:"冷柜",display:"展示台"};
const presets = {
  wall:{width:4,depth:.2,height:2.8,color:"#bcc6bc"},
  standard:{width:3,depth:1.2,height:2.2,levels:4,color:"#87ad77"},
  double:{width:3.6,depth:1.8,height:2.3,levels:4,color:"#c6ac70"},
  fridge:{width:2.4,depth:1.2,height:2.1,levels:3,color:"#80b5c5"},
  display:{width:2,depth:1.5,height:.8,levels:1,color:"#bba0c7"},
};
let layout, revision=0, saved="", products=[], selectedId=null, floorId=null, tool="select", dragging=null, saving=false;
let undoStack=[],redoStack=[];
function uid(){return crypto.randomUUID();}
function allObjects(){return [...layout.shelves,...layout.walls];}
function currentFloor(){return layout.floors.find(floor=>floor.id===floorId);}
function selected(){return allObjects().find(obj=>obj.id===selectedId);}
function state(){return {layout:copy(layout),floorId,selectedId};}
function checkpoint(){undoStack.push(state());if(undoStack.length>50)undoStack.shift();redoStack=[];}
function dirty(){return layout && JSON.stringify(layout)!==saved;}
function status(message,error=false){$("edit-status").textContent=message;$("edit-status").classList.toggle("error",error);}
function round(value){return Math.round(value*100)/100;}
function snap(value){const step=$("snap-grid").checked ? 0.5 : 0.1;return round(Math.round(value/step)*step);}
function resize(){const rect=canvas.getBoundingClientRect(),ratio=Math.min(devicePixelRatio||1,2);canvas.width=Math.round(rect.width*ratio);canvas.height=Math.round(rect.height*ratio);model.ctx.setTransform(ratio,0,0,ratio,0,0);model.resize(rect.width,rect.height);}
new ResizeObserver(resize).observe(canvas);
function updateSaveState(){
  $("save-state").textContent=saving?"正在保存…":dirty()?"有未保存的修改":`已保存 · 版本 ${revision}`;
  $("save-layout").disabled=!layout||saving||!dirty();$("undo").disabled=!undoStack.length||saving;$("redo").disabled=!redoStack.length||saving;
}
function renderFloorOptions(){
  ["floor-select","object-floor"].forEach(id=>{$(id).replaceChildren();layout.floors.forEach(floor=>$(id).add(new Option(floor.name,floor.id)));});
  $("floor-select").value=floorId;
}
function refresh(includeInspector=true){
  if(!layout)return;
  if(!layout.floors.some(floor=>floor.id===floorId))floorId=layout.floors[0].id;
  model.floorId=floorId;model.setLayout(layout);model.select(selectedId,null);
  const floor=currentFloor();
  $("floor-title").textContent=`${floor.name} · ${floor.width} × ${floor.depth} 米`;
  $("object-count").textContent=`${allObjects().filter(obj=>obj.floor_id===floorId).length} 个组件`;
  $("store-name").value=layout.name;$("is-demo").checked=layout.is_demo;
  const moduleValue=$("module-select").value;$("module-select").replaceChildren();(layout.modules||[]).forEach(m=>$("module-select").add(new Option(m.name,m.id)));if((layout.modules||[]).some(m=>m.id===moduleValue))$("module-select").value=moduleValue;
  renderFloorOptions();$("floor-name").value=floor.name;$("floor-width").value=floor.width;$("floor-depth").value=floor.depth;
  $("object-list").replaceChildren();
  allObjects().filter(obj=>obj.floor_id===floorId).forEach(obj=>{const button=document.createElement("button");button.type="button";button.classList.toggle("active",obj.id===selectedId);button.textContent=obj.name;const small=document.createElement("small");small.textContent=`${obj.zone||"墙体"} · ${obj.width} × ${obj.depth} 米`;button.append(small);button.onclick=()=>selectObject(obj.id);$("object-list").append(button);});
  if(includeInspector)renderInspector();updateSaveState();
}
function renderInspector(){
  const obj=selected();$("object-form").hidden=!obj;$("empty-selection").hidden=Boolean(obj);if(!obj)return;
  const isWall=layout.walls.some(wall=>wall.id===obj.id);
  $("object-type").textContent=kinds[isWall?"wall":obj.kind]||"货架";
  ["name","x","z","width","depth","height","color","rotation"].forEach(key=>$("object-"+key).value=obj[key] ?? 0);
  $("object-floor").value=obj.floor_id;$("object-zone").value=obj.zone||"";$("object-levels").value=obj.levels||1;
  $("zone-field").hidden=isWall;$("levels-field").hidden=isWall;$("object-zone").required=!isWall;
  const linked=products.filter(product=>product.map_shelf_id===obj.id);
  $("linked-products").textContent=isWall?"墙体可用于外墙、隔墙与通道分隔。":`关联 ${linked.length} 件在售商品。移动或重命名时保持关联；删除已关联货架前需先迁移商品。`;
}
function selectObject(id){if(saving)return;selectedId=id;const obj=selected();if(obj)floorId=obj.floor_id;setTool("select");refresh();}
function setTool(value){tool=value;document.querySelectorAll("[data-tool]").forEach(button=>button.classList.toggle("active",button.dataset.tool===value));status(value==="select"?"点击选中组件，直接拖动摆放；点击空白取消选择。":value==="orbit"?"在画布上拖动，旋转查看空间。":value==="entrance"?"点击地面，设置此楼层的入口位置。":`点击地面放置${kinds[value]}。`);}
function inside(obj,floor){return LayoutTools.inside(obj,floor);}
function place(kind,point){
  const floor=currentFloor();if(point.x<0||point.z<0||point.x>floor.width||point.z>floor.depth){status("请点击楼层地面内部放置组件。",true);return;}
  checkpoint();
  if(kind==="entrance"){layout.entrance={floor_id:floorId,x:Math.min(floor.width,snap(point.x)),z:Math.min(floor.depth,snap(point.z))};refresh();setTool("select");return;}
  const preset=copy(presets[kind]);preset.width=Math.min(preset.width,floor.width);preset.depth=Math.min(preset.depth,floor.depth);
  let number=1;while(allObjects().some(obj=>obj.name===`${floor.name}-${kinds[kind]}${number}`))number++;
  const obj={...preset,id:uid(),name:`${floor.name}-${kinds[kind]}${number}`,floor_id:floorId,x:round(Math.max(0,Math.min(floor.width-preset.width,snap(point.x-preset.width/2)))),z:round(Math.max(0,Math.min(floor.depth-preset.depth,snap(point.z-preset.depth/2))))};
  if(kind==="wall")layout.walls.push(obj);else{obj.kind=kind;obj.zone=`${floor.name}商品区`;layout.shelves.push(obj);}
  selectedId=obj.id;setTool("select");refresh();status(`已放置${obj.name}，可拖动或修改右侧属性。`);
}
function localPoint(event){const rect=canvas.getBoundingClientRect();return {x:event.clientX-rect.left,y:event.clientY-rect.top};}
canvas.addEventListener("pointerdown",event=>{
  if(!layout||saving)return;const point=localPoint(event);canvas.setPointerCapture(event.pointerId);
  if(tool==="module"){try{const module=layout.modules.find(m=>m.id===$("module-select").value);if(!module)throw Error("请先选择模块");const result=LayoutTools.instantiate(layout,module,floorId,model.groundPoint(point.x,point.y),Number($("module-angle").value)||0);checkpoint();layout.shelves.push(...result.shelves);layout.walls.push(...result.walls);refresh();setTool("select");status("模块已放置，保存布局后生效。");}catch(error){status(error.message,true);}return;}
  if(presets[tool]||tool==="entrance"){place(tool,model.groundPoint(point.x,point.y));return;}
  const hit=tool==="select"?model.hitTest(point.x,point.y):null;
  if(tool==="select"){selectedId=hit;refresh();}
  const obj=selected();dragging={mode:tool==="orbit"?"orbit":obj?"move":"none",last:point,start:point,ground:model.groundPoint(point.x,point.y),origin:obj?{x:obj.x,z:obj.z}:null,started:false};
});
canvas.addEventListener("pointermove",event=>{
  if(!dragging||saving)return;const point=localPoint(event);
  if(dragging.mode==="orbit")model.orbit(point.x-dragging.last.x,point.y-dragging.last.y);
  if(dragging.mode==="move"&&Math.hypot(point.x-dragging.start.x,point.y-dragging.start.y)>3){
    if(!dragging.started){checkpoint();dragging.started=true;}
    const obj=selected(),floor=currentFloor(),ground=model.groundPoint(point.x,point.y);
    obj.x=snap(dragging.origin.x+ground.x-dragging.ground.x);obj.z=snap(dragging.origin.z+ground.z-dragging.ground.z);LayoutTools.clampPosition(obj,floor);
    model.setLayout(layout);model.select(obj.id,null);$("object-x").value=obj.x;$("object-z").value=obj.z;updateSaveState();
  }
  dragging.last=point;
});
function finishDrag(){if(dragging?.started)refresh();dragging=null;}
canvas.addEventListener("pointerup",finishDrag);canvas.addEventListener("pointercancel",finishDrag);
canvas.addEventListener("wheel",event=>{event.preventDefault();model.zoomBy(event.deltaY<0?1.1:1/1.1);},{passive:false});
document.querySelectorAll("[data-tool]").forEach(button=>button.onclick=()=>{if(layout&&!saving)setTool(button.dataset.tool);});
$("zoom-plus").onclick=()=>model.zoomBy(1.18);$("zoom-minus").onclick=()=>model.zoomBy(1/1.18);$("reset-camera").onclick=()=>model.reset();
$("top-view").onclick=()=>{model.yaw=0;model.tilt=1.2;model.draw();$("top-view").classList.add("active");$("perspective-view").classList.remove("active");};
$("perspective-view").onclick=()=>{model.reset();$("perspective-view").classList.add("active");$("top-view").classList.remove("active");};
$("floor-select").onchange=event=>{if(saving)return;floorId=event.target.value;selectedId=null;refresh();};
$("add-floor").onclick=()=>{if(!layout||saving)return;if(layout.floors.length>=20){status("最多支持20个楼层。",true);return;}checkpoint();const floor=currentFloor();let n=layout.floors.length+1;while(layout.floors.some(f=>f.name===`${n}楼`))n++;const added={id:uid(),name:`${n}楼`,width:floor.width,depth:floor.depth};layout.floors.push(added);floorId=added.id;selectedId=null;refresh();status(`已增加${added.name}，请从左侧选择组件开始搭建。`);};
$("delete-floor").onclick=()=>{if(!layout||saving)return;if(layout.floors.length===1){status("至少保留一个楼层。",true);return;}checkpoint();layout.shelves=layout.shelves.filter(obj=>obj.floor_id!==floorId);layout.walls=layout.walls.filter(obj=>obj.floor_id!==floorId);layout.floors=layout.floors.filter(floor=>floor.id!==floorId);if(layout.entrance.floor_id===floorId)layout.entrance={floor_id:layout.floors[0].id,x:layout.floors[0].width/2,z:layout.floors[0].depth};floorId=layout.floors[0].id;selectedId=null;refresh();status("已从草稿删除该楼层及组件，可撤销；已关联商品的货架需迁移商品后才能保存删除。")};
$("floor-form").onsubmit=event=>{event.preventDefault();if(!layout||saving)return;const floor={...currentFloor(),name:$("floor-name").value.trim(),width:Number($("floor-width").value),depth:Number($("floor-depth").value)};if(!floor.name||!$("store-name").value.trim()){status("超市名称和楼层名称不能为空。",true);return;}if(allObjects().filter(obj=>obj.floor_id===floorId).some(obj=>!inside(obj,floor))){status("缩小后会有组件超出边界，请先移动组件。",true);return;}checkpoint();Object.assign(currentFloor(),floor);layout.name=$("store-name").value.trim();layout.is_demo=$("is-demo").checked;if(layout.entrance.floor_id===floorId){layout.entrance.x=Math.min(layout.entrance.x,floor.width);layout.entrance.z=Math.min(layout.entrance.z,floor.depth);}refresh();status("楼层设置已应用到草稿，点击保存布局后生效。");};
$("object-form").onsubmit=event=>{
  event.preventDefault();if(!selected()||saving)return;const previous=selected(),obj={...previous};
  ["name","color","floor_id"].forEach(key=>{obj[key]=$(key==="floor_id"?"object-floor":"object-"+key).value.trim();});
  ["x","z","width","depth","height","rotation"].forEach(key=>obj[key]=Number($("object-"+key).value));
  if(layout.shelves.includes(previous)){obj.zone=$("object-zone").value.trim();obj.levels=Number($("object-levels").value);if(!obj.zone||Math.min(obj.width,obj.depth)<.6){status("货架区域不能为空，长宽至少0.6米。",true);return;}if(layout.shelves.some(item=>item.id!==obj.id&&item.zone===obj.zone&&item.name===obj.name)){status("该区域已有同名货架，请换一个名称。",true);return;}}
  if(!obj.name||!inside(obj,layout.floors.find(floor=>floor.id===obj.floor_id))){status("组件名称不能为空，位置和尺寸须在楼层范围内。",true);return;}
  checkpoint();Object.assign(previous,obj);floorId=obj.floor_id;refresh();status("属性已应用；移动、改名会随布局保存同步到关联商品。");
};
$("rotate-object").onclick=()=>{const obj=selected();if(!obj||saving)return;try{const next=LayoutTools.clampPosition({...obj,rotation:((obj.rotation||0)+90)%360},currentFloor());checkpoint();Object.assign(obj,next);refresh();status("已旋转90°，正面方向已更新。");}catch(error){status(error.message,true);}};
$("capture-module").onclick=()=>{if(!layout||saving)return;try{if((layout.modules||[]).length>=20)throw Error("最多20个模块");const module=LayoutTools.capture(layout,floorId,$("module-name").value);checkpoint();(layout.modules ||= []).push(module);refresh();$("module-select").value=module.id;status("已加入模块库，点击保存布局持久保存。");}catch(error){status(error.message,true);}};
$("place-module").onclick=()=>{if(!layout||saving)return;if(!$("module-select").value){status("请先保存或选择一个模块",true);return;}setTool("module");status("点击地面放置整组模块，以点击处为模块中心。");};
$("delete-module").onclick=()=>{if(!layout||saving||!$("module-select").value)return;checkpoint();layout.modules=layout.modules.filter(m=>m.id!==$("module-select").value);refresh();status("模块已从库中移除，已放置的组件保留。");};
$("duplicate-object").onclick=()=>{const obj=selected();if(!obj||saving)return;checkpoint();const next={...copy(obj),id:uid()};let n=1;while(allObjects().some(item=>item.name===`${obj.name.slice(0,45)}-副本${n}`))n++;next.name=`${obj.name.slice(0,45)}-副本${n}`;const floor=currentFloor();next.x=round(Math.min(floor.width-next.width,next.x+.5));next.z=round(Math.min(floor.depth-next.depth,next.z+.5));LayoutTools.clampPosition(next,floor);(layout.walls.includes(obj)?layout.walls:layout.shelves).push(next);selectedId=next.id;refresh();status("已复制组件，副本不继承商品关联。");};
$("delete-object").onclick=()=>{if(!selected()||saving)return;checkpoint();layout.shelves=layout.shelves.filter(obj=>obj.id!==selectedId);layout.walls=layout.walls.filter(obj=>obj.id!==selectedId);selectedId=null;refresh();status("组件已从草稿删除，可点击撤销恢复。");};
function restore(value){layout=copy(value.layout);floorId=value.floorId;selectedId=value.selectedId;refresh();}
$("undo").onclick=()=>{if(!undoStack.length||saving)return;redoStack.push(state());restore(undoStack.pop());status("已撤销上一步。");};
$("redo").onclick=()=>{if(!redoStack.length||saving)return;undoStack.push(state());restore(redoStack.pop());status("已重做。");};
window.addEventListener("keydown",event=>{if(/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName))return;if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==="z"){event.preventDefault();$(event.shiftKey?"redo":"undo").click();}});
window.addEventListener("beforeunload",event=>{if(dirty()){event.preventDefault();event.returnValue="";}});
$("save-layout").onclick=async()=>{
  if(!dirty()||saving)return;saving=true;updateSaveState();
  try{const response=await fetch("/api/admin/store-layout",{method:"PUT",headers:{"Content-Type":"application/json"},body:JSON.stringify({layout,revision}),signal:AbortSignal.timeout(15000)});const data=await response.json();if(!response.ok)throw new Error(data.error||"保存失败，请重试");layout=data.layout;revision=data.revision;saved=JSON.stringify(layout);refresh();status("布局已保存，顾客地图和小程序重新加载后即可看到新结构。");}
  catch(error){status(error.message||"网络异常，草稿已保留，请重试保存。",true);}
  finally{saving=false;updateSaveState();}
};
async function initialize(){try{const response=await fetch("/api/store-map",{signal:AbortSignal.timeout(10000)});const data=await response.json();if(!response.ok)throw new Error(data.error||"无法加载布局");layout=data.layout;revision=data.revision;products=data.products;saved=JSON.stringify(layout);floorId=layout.floors[0].id;refresh();resize();setTool("select");}catch(error){status(error.message||"加载失败，请刷新页面重试",true);$("save-state").textContent="加载失败";}}
initialize();
