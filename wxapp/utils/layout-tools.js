/* Shared geometry and reusable floor modules for browser and mini program. */
(function(root,factory){if(typeof module==='object'&&module.exports)module.exports=factory();else root.LayoutTools=factory();})(typeof window!=='undefined'?window:this,function(){
  const clone=value=>JSON.parse(JSON.stringify(value));
  function uid(){return 'obj-'+Date.now().toString(36)+'-'+Math.random().toString(36).slice(2,12);}
  function spans(obj){const a=(obj.rotation||0)*Math.PI/180;return {x:Math.abs(obj.width*Math.cos(a))+Math.abs(obj.depth*Math.sin(a)),z:Math.abs(obj.width*Math.sin(a))+Math.abs(obj.depth*Math.cos(a))};}
  function inside(obj,floor){const s=spans(obj),x=obj.x+obj.width/2,z=obj.z+obj.depth/2;return [x,z,s.x,s.z].every(Number.isFinite)&&x-s.x/2>=-1e-6&&z-s.z/2>=-1e-6&&x+s.x/2<=floor.width+1e-6&&z+s.z/2<=floor.depth+1e-6;}
  function clampPosition(obj,floor){const s=spans(obj);if(s.x>floor.width+1e-6||s.z>floor.depth+1e-6)throw Error('旋转后的组件超出楼层尺寸');obj.x=Math.max(s.x/2,Math.min(floor.width-s.x/2,obj.x+obj.width/2))-obj.width/2;obj.z=Math.max(s.z/2,Math.min(floor.depth-s.z/2,obj.z+obj.depth/2))-obj.depth/2;return obj;}
  function capture(layout,floorId,name){const floor=layout.floors.find(f=>f.id===floorId);const result={id:uid(),name:name.trim(),width:floor.width,depth:floor.depth,shelves:[],walls:[]};if(!result.name||result.name.length>80)throw Error('请输入1至80字模块名称');['shelves','walls'].forEach(key=>{result[key]=clone(layout[key].filter(o=>o.floor_id===floorId)).map(o=>({...o,floor_id:'floor-1'}));});if(!result.shelves.length&&!result.walls.length)throw Error('本层没有组件');return result;}
  function instantiate(layout,module,floorId,point,angle=0){
    const floor=layout.floors.find(f=>f.id===floorId),a=angle*Math.PI/180,result={shelves:[],walls:[]};
    const names=new Set([...layout.shelves,...layout.walls].map(o=>o.name));
    ['shelves','walls'].forEach(key=>module[key].forEach(source=>{const o=clone(source),dx=o.x+o.width/2-module.width/2,dz=o.z+o.depth/2-module.depth/2;
      o.id=uid();o.floor_id=floorId;o.rotation=((o.rotation||0)+angle)%360;o.x=point.x+dx*Math.cos(a)-dz*Math.sin(a)-o.width/2;o.z=point.z+dx*Math.sin(a)+dz*Math.cos(a)-o.depth/2;
      let n=1;const base=o.name.slice(0,40);while(names.has(base+'-模块'+n))n++;o.name=base+'-模块'+n;names.add(o.name);
      if(!inside(o,floor))throw Error('模块超出楼层边界，请靠近中心放置或扩大楼层');result[key].push(o);
    }));
    if(layout.shelves.length+result.shelves.length>200||layout.walls.length+result.walls.length>300)throw Error('超过地图组件数量上限');
    return result;
  }
  return {clone,uid,spans,inside,clampPosition,capture,instantiate};
});
