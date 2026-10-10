/* Shared canvas renderer: orthographic 3D shelves, orbit, zoom and hit testing. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.StoreModel = factory();
})(typeof window !== "undefined" ? window : this, function () {
  function clamp(value, low, high) { return Math.max(low, Math.min(high, value)); }
  function shade(hex, multiplier) {
    const value = parseInt(hex.slice(1), 16);
    return `rgb(${[16, 8, 0].map(shift => Math.round(clamp(((value >> shift) & 255) * multiplier, 0, 255))).join(",")})`;
  }
  function contains(point, polygon) {
    let inside = false;
    for (let i = 0, j = polygon.length - 1; i < polygon.length; j = i++) {
      const a = polygon[i], b = polygon[j];
      if ((a.y > point.y) !== (b.y > point.y) && point.x < (b.x - a.x) * (point.y - a.y) / (b.y - a.y) + a.x) inside = !inside;
    }
    return inside;
  }
  const EPSILON = 1e-7;
  const dot = (a,b) => a.x*b.x + a.y*b.y + a.z*b.z;
  function planeOf(points) {
    const a=points[0], b=points[1], c=points[2];
    const u={x:b.x-a.x,y:b.y-a.y,z:b.z-a.z}, v={x:c.x-a.x,y:c.y-a.y,z:c.z-a.z};
    const n={x:u.y*v.z-u.z*v.y,y:u.z*v.x-u.x*v.z,z:u.x*v.y-u.y*v.x};
    const length=Math.hypot(n.x,n.y,n.z);
    n.x/=length;n.y/=length;n.z/=length;
    return {normal:n,offset:dot(n,a)};
  }
  function sideOf(face,plane) {
    let positive=false,negative=false;
    face.worldPoints.forEach(p=>{const d=dot(plane.normal,p)-plane.offset;positive ||= d>EPSILON;negative ||= d < -EPSILON;});
    return positive && negative ? 'split' : positive ? 'positive' : negative ? 'negative' : 'coplanar';
  }
  function splitFace(face,plane) {
    const positive=[],negative=[],points=face.worldPoints;
    points.forEach((a,index)=>{
      const b=points[(index+1)%points.length], da=dot(plane.normal,a)-plane.offset, db=dot(plane.normal,b)-plane.offset;
      if(da>=-EPSILON)positive.push(a);
      if(da<=EPSILON)negative.push(a);
      if((da>EPSILON && db < -EPSILON)||(da < -EPSILON && db>EPSILON)) {
        const t=da/(da-db),p={x:a.x+(b.x-a.x)*t,y:a.y+(b.y-a.y)*t,z:a.z+(b.z-a.z)*t};
        positive.push(p);negative.push(p);
      }
    });
    return [{...face,worldPoints:positive},{...face,worldPoints:negative}];
  }
  // A BSP partitions intersecting polygons, so an entire long board is never
  // incorrectly placed in front of an object based on its centre alone.
  function buildTree(faces) {
    if(!faces.length)return null;
    let plane,best=Infinity;
    const candidates=Math.min(7,faces.length);
    for(let i=0;i<candidates;i++) {
      const candidate=faces[Math.floor(i*faces.length/candidates)].plane;
      let positive=0,negative=0,splits=0;
      faces.forEach(face=>{const side=sideOf(face,candidate);if(side==='positive')positive++;else if(side==='negative')negative++;else if(side==='split')splits++;});
      const cost=Math.abs(positive-negative)+splits*3;
      if(cost<best){best=cost;plane=candidate;}
    }
    const positive=[],negative=[],coplanar=[];
    faces.forEach(face=>{
      const side=sideOf(face,plane);
      if(side==='split'){const parts=splitFace(face,plane);positive.push(parts[0]);negative.push(parts[1]);}
      else if(side==='positive')positive.push(face);
      else if(side==='negative')negative.push(face);
      else coplanar.push(face);
    });
    return {plane,faces:coplanar,positive:buildTree(positive),negative:buildTree(negative)};
  }
  function orderedFaces(tree,direction,result=[]) {
    if(!tree)return result;
    const fromPositive=dot(tree.plane.normal,direction)>=0;
    orderedFaces(fromPositive?tree.negative:tree.positive,direction,result);
    tree.faces.forEach(face=>{if(dot(face.plane.normal,direction)>EPSILON)result.push(face);});
    orderedFaces(fromPositive?tree.positive:tree.negative,direction,result);
    return result;
  }
  class StoreModel {
    constructor(ctx, width, height) {
      this.ctx = ctx; this.width = width; this.height = height;
      this.yaw = -0.45; this.tilt = 0.63; this.zoom = 1;
      this.layout = null; this.shelfId = null; this.level = null; this.hits = [];
    }
    startAnimation(host) {
      this.stopAnimation();
      if (!host?.requestAnimationFrame || !host?.cancelAnimationFrame) return;
      this.animationHost = host;
      let lastDraw = -Infinity;
      const frame = timestamp => {
        if (this.animationHost !== host) return;
        if (this.shelfId && timestamp - lastDraw >= 80) {
          this.draw();
          lastDraw = timestamp;
        }
        this.animationTimer = host.requestAnimationFrame(frame);
      };
      this.animationTimer = host.requestAnimationFrame(frame);
    }
    stopAnimation() {
      if (this.animationHost && this.animationTimer != null)
        this.animationHost.cancelAnimationFrame(this.animationTimer);
      this.animationHost = null;
      this.animationTimer = null;
    }
    resize(width, height) { this.width = width; this.height = height; this.draw(); }
    setLayout(layout) { this.layout = layout; if (!layout) { this.draw(); return; } if (!(layout.floors || []).some(floor => floor.id === this.floorId)) this.floorId = (layout.floors || [])[0]?.id || "floor-1"; this.draw(); }
    setFloor(id) { this.floorId = id; this.shelfId = null; this.level = null; this.draw(); }
    select(shelfId, level) { this.shelfId = shelfId || null; this.level = level || null; const shelf = this.layout && [...this.layout.shelves, ...(this.layout.walls || []), ...(this.layout.fixtures || [])].find(item => item.id === shelfId); if (shelf && shelf.floor_id) this.floorId = shelf.floor_id; this.draw(); }
    orbit(dx, dy) { this.yaw += dx * 0.009; this.tilt = clamp(this.tilt + dy * 0.004, 0.28, 1.2); this.draw(); }
    zoomBy(factor) { this.zoom = clamp(this.zoom * factor, 0.65, 2.4); this.draw(); }
    reset() { this.yaw = -0.45; this.tilt = 0.63; this.zoom = 1; this.draw(); }
    objectProject(x,y,z,obj) {
      const p=this.objectPoint(x,y,z,obj);
      return this.project(p.x,p.y,p.z);
    }
    objectPoint(x,y,z,obj) {
      if(!obj)return {x,y,z};
      const a=(obj.rotation||0)*Math.PI/180,cx=obj.x+obj.width/2,cz=obj.z+obj.depth/2,dx=x-cx,dz=z-cz;
      return {x:cx+dx*Math.cos(a)-dz*Math.sin(a),y,z:cz+dx*Math.sin(a)+dz*Math.cos(a)};
    }
    project(x, y, z) {
      const layout = this.viewLayout || this.layout;
      const px = x - layout.width / 2, pz = z - layout.depth / 2;
      const horizontal = px * Math.cos(this.yaw) - pz * Math.sin(this.yaw);
      const depth = px * Math.sin(this.yaw) + pz * Math.cos(this.yaw);
      const {scale, centerY} = this.projection;
      return {x: this.width / 2 + horizontal * scale, y: this.height / 2 + (depth * Math.sin(this.tilt) - y * Math.cos(this.tilt) - centerY) * scale, depth: depth * Math.cos(this.tilt) + y * Math.sin(this.tilt)};
    }
    groundPoint(x,y) {
      const layout = this.viewLayout, {scale,centerY} = this.projection;
      const horizontal=(x-this.width/2)/scale;
      const depth=((y-this.height/2)/scale+centerY)/Math.sin(this.tilt);
      return {x:horizontal*Math.cos(this.yaw)+depth*Math.sin(this.yaw)+layout.width/2,z:-horizontal*Math.sin(this.yaw)+depth*Math.cos(this.yaw)+layout.depth/2};
    }
    polygon(points, fill, stroke, lineWidth) {
      const ctx = this.ctx;
      ctx.beginPath(); ctx.moveTo(points[0].x, points[0].y);
      points.slice(1).forEach(point => ctx.lineTo(point.x, point.y)); ctx.closePath();
      if (fill) { ctx.fillStyle = fill; ctx.fill(); }
      if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = lineWidth || 1; ctx.stroke(); }
    }
    box(x, y, z, width, height, depth, color, faces, shelfId, highlighted = false) {
      const object = this.objectById.get(shelfId);
      const vertices = [[x,y,z],[x+width,y,z],[x+width,y,z+depth],[x,y,z+depth],
        [x,y+height,z],[x+width,y+height,z],[x+width,y+height,z+depth],[x,y+height,z+depth]].map(point => this.objectPoint(...point,object));
      [[0,4,5,1],[1,5,6,2],[2,6,7,3],[3,7,4,0],[4,7,6,5],[0,1,2,3]].forEach((indices, index) => {
        const worldPoints = indices.map(i => vertices[i]);
        faces.push({worldPoints, plane:planeOf(worldPoints), color: shade(color, [0.75,0.87,0.94,0.8,1.08,.65][index]), shelfId, highlighted});
      });
    }
    draw() {
      const ctx = this.ctx;
      ctx.clearRect(0,0,this.width,this.height); this.hits = [];
      if (!this.layout) return;
      const floor = (this.layout.floors || []).find(item => item.id === this.floorId);
      const onFloor = item => !item.floor_id || item.floor_id === this.floorId;
      const layout = this.viewLayout = {...this.layout, width:floor?.width || this.layout.width,depth:floor?.depth || this.layout.depth,shelves:this.layout.shelves.filter(onFloor),walls:(this.layout.walls || []).filter(onFloor),fixtures:(this.layout.fixtures || []).filter(onFloor)};
      const maxHeight = Math.max(2, ...[...layout.shelves,...layout.walls,...layout.fixtures].map(shelf => shelf.height));
      const horizontalSpan = Math.abs(layout.width*Math.cos(this.yaw)) + Math.abs(layout.depth*Math.sin(this.yaw));
      const depthSpan = Math.abs(layout.width*Math.sin(this.yaw)) + Math.abs(layout.depth*Math.cos(this.yaw));
      const verticalSpan = depthSpan*Math.sin(this.tilt) + maxHeight*Math.cos(this.tilt);
      this.projection = {scale:Math.min(this.width/(horizontalSpan+2.5),this.height/(verticalSpan+3.5))*this.zoom,centerY:-maxHeight*Math.cos(this.tilt)/2};
      const project = (x,y,z) => this.project(x,y,z);
      this.polygon([[0,0,0],[layout.width,0,0],[layout.width,0,layout.depth],[0,0,layout.depth]].map(p => project(...p)), "#e9f0e9", "#c0d1c3", 1.5);
      ctx.strokeStyle = "#d4e0d5"; ctx.lineWidth = 0.6;
      for (let x=1; x<layout.width; x++) { const a=project(x,0,0),b=project(x,0,layout.depth); ctx.beginPath();ctx.moveTo(a.x,a.y);ctx.lineTo(b.x,b.y);ctx.stroke(); }
      for (let z=1; z<layout.depth; z++) { const a=project(0,0,z),b=project(layout.width,0,z); ctx.beginPath();ctx.moveTo(a.x,a.y);ctx.lineTo(b.x,b.y);ctx.stroke(); }
      this.objectById=new Map([...layout.shelves,...layout.walls,...layout.fixtures].map(obj=>[obj.id,obj]));
      const faces = [], labels = [];
      layout.walls.forEach(wall => {
        this.box(wall.x,0,wall.z,wall.width,wall.height,wall.depth,wall.id===this.shelfId?"#eab54e":wall.color,faces,wall.id);
      });
      layout.fixtures.forEach(fixture => {
        const color = fixture.id===this.shelfId ? "#eab54e" : fixture.color;
        this.box(fixture.x,0,fixture.z,fixture.width,fixture.height,fixture.depth,color,faces,fixture.id);
        if(fixture.kind==="checkout") this.box(fixture.x+.1,fixture.height,fixture.z+.1,fixture.width-.2,.08,fixture.depth-.2,"#313f42",faces,fixture.id);
        if(fixture.kind==="freezer") this.box(fixture.x+.08,fixture.height-.13,fixture.z+.08,fixture.width-.16,.12,fixture.depth-.16,"#c7e3e9",faces,fixture.id);
        labels.push({point:project(fixture.x+fixture.width/2,fixture.height+.25,fixture.z+fixture.depth/2),text:fixture.name,highlight:fixture.id===this.shelfId});
      });
      layout.shelves.forEach(shelf => {
        const project=(x,y,z)=>this.objectProject(x,y,z,shelf);
        const selected = shelf.id === this.shelfId;
        const color = selected ? "#16b8cc" : shelf.color;
        const {x,z,width,depth,height,levels} = shelf;
        if(shelf.kind === "fridge") this.box(x,0,z,width,height,.1,"#8fb2b9",faces,shelf.id);
        if(shelf.kind === "double") this.box(x+width/2-.04,0,z,.08,height,depth,"#9cae93",faces,shelf.id);
        this.polygon([[x-.25,0.01,z-.25],[x+width+.25,0.01,z-.25],[x+width+.25,0.01,z+depth+.25],[x-.25,0.01,z+depth+.25]].map(p=>project(...p)), selected ? "#c6f4fa" : "#d6e1d4", selected ? "#0891b2" : null, 2);
        // Four uprights and a board for every level; level one is at the bottom.
        [[x,z],[x+width-.09,z],[x,z+depth-.09],[x+width-.09,z+depth-.09]].forEach(([px,pz]) => this.box(px,0,pz,.09,height,.09,"#648171",faces,shelf.id));
        for (let level=1;level<=levels;level++) {
          const bottom=Math.min(.12,height*.08), pitch=(height-bottom)/levels;
          const boardHeight=Math.min(.08,pitch*.16), base=bottom+(level-1)*pitch;
          const targeted = selected && level === this.level;
          this.box(x,base,z,width,boardHeight,depth,targeted ? "#ffb300" : selected ? "#16b8cc" : "#c2d1bb",faces,shelf.id,targeted || (selected && !this.level));
          const columns = width < 1.2 ? 1 : 4, padding = Math.max(.11,Math.min(.16,width*.1));
          for (let column=0;column<columns;column++) {
            const boxWidth = (width-2*padding)/columns*.8;
            const inset=Math.max(.11,depth*.12);
            const start=x+padding+column*(width-2*padding)/columns,end=start+boxWidth;
            const spans=shelf.kind==='double'
              ? [[start,Math.min(end,x+width/2-.05)],[Math.max(start,x+width/2+.05),end]]
              : [[start,end]];
            spans.forEach(([left,right])=>{if(right-left>EPSILON)this.box(left,base+boardHeight,z+inset,right-left,(pitch-boardHeight)*.72,depth-2*inset,targeted ? "#ffb300" : color,faces,shelf.id,targeted || (selected && !this.level));});
          }
        }
      });
      const geometryKey=JSON.stringify([layout.shelves,layout.walls,layout.fixtures,this.shelfId,this.level]);
      if(geometryKey!==this.geometryKey){this.geometryTree=buildTree(faces);this.geometryKey=geometryKey;}
      const direction={x:Math.sin(this.yaw)*Math.cos(this.tilt),y:Math.sin(this.tilt),z:Math.cos(this.yaw)*Math.cos(this.tilt)};
      ctx.globalAlpha=1;
      orderedFaces(this.geometryTree,direction).forEach(face => {
        const points=face.worldPoints.map(p=>project(p.x,p.y,p.z));
        // No fragment outlines: split edges are internal, not physical seams.
        this.polygon(points,face.color);
        if (face.highlighted) {
          // Tint the visible surfaces only; preserve depth and a steady base colour.
          const pulse = this.animationHost ? (1 - Math.cos(Date.now() * Math.PI * 2 / 2800)) / 2 : 0.5;
          this.polygon(points, `rgba(255,255,210,${0.08 + pulse * 0.48})`);
        }
        this.hits.push({id:face.shelfId,points});
      });
      ctx.globalAlpha = 1;
      labels.sort((a,b)=>Number(Boolean(a.highlight))-Number(Boolean(b.highlight))).forEach(label => {
        if(this.occluded(label.point))return;
        ctx.font = `${label.highlight ? "bold " : ""}${this.width < 500 ? 10 : 12}px sans-serif`;
        const width = ctx.measureText(label.text).width + 14;
        ctx.fillStyle=label.highlight ? "#245943" : "rgba(255,255,255,0.93)";
        ctx.fillRect(label.point.x-width/2,label.point.y-12,width,21);
        ctx.fillStyle=label.highlight ? "#ffffff" : "#3d624a";ctx.textAlign="center";ctx.textBaseline="middle";
        ctx.fillText(label.text,label.point.x,label.point.y-1);
      });
      if (layout.entrance && (!layout.entrance.floor_id || layout.entrance.floor_id === this.floorId)) {
        const point=project(layout.entrance.x,0,layout.entrance.z);
        ctx.fillStyle="#2c7159";ctx.font="bold 12px sans-serif";ctx.textAlign="center";
        ctx.fillText("↑ 入口 / 出口",point.x,point.y+13);
      }
    }
    hitTest(x,y) {
      for (let index=this.hits.length-1;index>=0;index--) if (contains({x,y},this.hits[index].points)) return this.hits[index].id;
      return null;
    }
    occluded(point) {
      return this.hits.some(face=>{
        if(!contains(point,face.points))return false;
        const [a,b,c]=face.points;
        const area=(b.x-a.x)*(c.y-a.y)-(b.y-a.y)*(c.x-a.x);
        if(Math.abs(area)<EPSILON)return false;
        const u=((point.x-a.x)*(c.y-a.y)-(point.y-a.y)*(c.x-a.x))/area;
        const v=((b.x-a.x)*(point.y-a.y)-(b.y-a.y)*(point.x-a.x))/area;
        return a.depth+u*(b.depth-a.depth)+v*(c.depth-a.depth)>point.depth+EPSILON;
      });
    }
  }
  // Rendering input, not an API schema. The contract adapter must explicitly
  // pass server floor IDs and validated x/z vertices; never shelf centres.
  class PlanView extends StoreModel {
    constructor(ctx, width, height) { super(ctx,width,height); this.yaw=0; this.routes=[]; }
    reset() { this.yaw=0; this.zoom=1; this.draw(); }
    orbit(dx) { this.yaw+=dx*.009; this.draw(); }
    setLayout(layout) { this.routes=[]; super.setLayout(layout); }
    setRoutes(segments) {
      this.routes=[];this.draw();
      if (!Array.isArray(segments)) throw new TypeError('路线分段必须是数组');
      const copy=segments.map(segment=>{
        const floor=this.layout?.floors?.find(item=>item.id===segment.floorId);
        if (!floor || !Array.isArray(segment.points) || !segment.points.length)
          throw new TypeError('路线缺少有效楼层或坐标');
        const points=segment.points.map(point=>{
          if (!Number.isFinite(point.x) || !Number.isFinite(point.z) || point.x<0 || point.z<0 || point.x>floor.width || point.z>floor.depth)
            throw new TypeError('路线坐标无效或超出楼层范围');
          return {x:point.x,z:point.z};
        });
        return {floorId:segment.floorId,points};
      });
      this.routes=copy; this.draw();
    }
    project(x,y,z) {
      const layout=this.viewLayout, px=x-layout.width/2,pz=z-layout.depth/2,scale=this.projection.scale;
      return {x:this.width/2+(px*Math.cos(this.yaw)-pz*Math.sin(this.yaw))*scale,
        y:this.height/2+(px*Math.sin(this.yaw)+pz*Math.cos(this.yaw))*scale};
    }
    groundPoint(x,y) {
      const layout=this.viewLayout,px=(x-this.width/2)/this.projection.scale,pz=(y-this.height/2)/this.projection.scale;
      return {x:layout.width/2+px*Math.cos(this.yaw)+pz*Math.sin(this.yaw),
        z:layout.depth/2-px*Math.sin(this.yaw)+pz*Math.cos(this.yaw)};
    }
    draw() {
      const ctx=this.ctx; ctx.clearRect(0,0,this.width,this.height); this.hits=[];
      const floor=this.layout?.floors?.find(item=>item.id===this.floorId);
      if (!floor || !(floor.width>0) || !(floor.depth>0)) { this.viewLayout=null; return; }
      this.viewLayout={...this.layout,width:floor.width,depth:floor.depth};
      const w=Math.abs(floor.width*Math.cos(this.yaw))+Math.abs(floor.depth*Math.sin(this.yaw));
      const h=Math.abs(floor.width*Math.sin(this.yaw))+Math.abs(floor.depth*Math.cos(this.yaw));
      this.projection={scale:Math.min(this.width/(w+2),this.height/(h+2))*this.zoom};
      const project=(x,z)=>this.project(x,0,z);
      this.polygon([[0,0],[floor.width,0],[floor.width,floor.depth],[0,floor.depth]].map(([x,z])=>project(x,z)),'#edf3ef','#aec5b6',1);
      const objects=[...(this.layout.shelves||[]),...(this.layout.walls||[]),...(this.layout.fixtures||[])];
      objects.filter(item=>item.floor_id===this.floorId).forEach(item=>{
        const points=[[item.x,item.z],[item.x+item.width,item.z],[item.x+item.width,item.z+item.depth],[item.x,item.z+item.depth]]
          .map(([x,z])=>this.objectProject(x,0,z,item));
        if (!points.every(p=>Number.isFinite(p.x)&&Number.isFinite(p.y))) return;
        this.polygon(points,item.id===this.shelfId?'#16b8cc':item.color||'#8fa799','#ffffff',1);
        this.hits.push({id:item.id,points});
        const centre=this.objectProject(item.x+item.width/2,0,item.z+item.depth/2,item);
        ctx.font='11px sans-serif';ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillStyle='#173e32';
        ctx.fillText(item.name||'',centre.x,centre.y);
      });
      (this.routes||[]).filter(segment=>segment.floorId===this.floorId).forEach(segment=>{
        const points=segment.points.map(p=>project(p.x,p.z));
        // Separate subpaths preserve breaks and cross-floor boundaries. No
        // smoothing, inferred connections, local routing or collision claims.
        ctx.beginPath();ctx.moveTo(points[0].x,points[0].y);
        points.slice(1).forEach(point=>ctx.lineTo(point.x,point.y));
        ctx.strokeStyle='#087f78';ctx.lineWidth=4;ctx.stroke();
        ctx.fillStyle='#087f78';ctx.fillRect(points[0].x-3,points[0].y-3,6,6);
      });
      const entrance=this.layout.entrance;
      if(entrance?.floor_id===this.floorId && Number.isFinite(entrance.x)&&Number.isFinite(entrance.z)) {
        const p=project(entrance.x,entrance.z);ctx.fillStyle='#245943';ctx.font='12px sans-serif';ctx.textAlign='center';ctx.fillText('入口 / 出口',p.x,p.y);
      }
    }
  }
  StoreModel.PlanView=PlanView;
  return StoreModel;
});
