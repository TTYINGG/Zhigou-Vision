const canvas = document.getElementById("store-model");
const model = new StoreModel(canvas.getContext("2d"), 1, 1);
let mapData = null, selectedProduct = null, filteredShelf = null, drag = null;
const productList = document.getElementById("map-products");
const selection = document.getElementById("selection");
function node(tag, text, className) { const el=document.createElement(tag);el.textContent=text;if(className)el.className=className;return el; }
function resizeModel() {
  const rect=canvas.getBoundingClientRect(), ratio=Math.min(window.devicePixelRatio || 1,2);
  canvas.width=Math.round(rect.width*ratio);canvas.height=Math.round(rect.height*ratio);
  model.ctx.setTransform(ratio,0,0,ratio,0,0);model.resize(rect.width,rect.height);
}
new ResizeObserver(resizeModel).observe(canvas);
canvas.addEventListener("pointerdown",event=>{drag={x:event.clientX,y:event.clientY,startX:event.clientX,startY:event.clientY,moved:false};canvas.setPointerCapture(event.pointerId);});
canvas.addEventListener("pointermove",event=>{if(!drag)return;const dx=event.clientX-drag.x,dy=event.clientY-drag.y;drag.moved=drag.moved||Math.hypot(event.clientX-drag.startX,event.clientY-drag.startY)>5;model.orbit(dx,dy);drag.x=event.clientX;drag.y=event.clientY;});
canvas.addEventListener("pointerup",event=>{if(drag&&!drag.moved){const rect=canvas.getBoundingClientRect();const id=model.hitTest(event.clientX-rect.left,event.clientY-rect.top);if(id)selectShelf(id);}drag=null;});
canvas.addEventListener("pointercancel",()=>{drag=null;});
canvas.addEventListener("wheel",event=>{event.preventDefault();model.zoomBy(event.deltaY<0?1.1:1/1.1);},{passive:false});
document.getElementById("rotate-left").onclick=()=>model.orbit(-30,0);
document.getElementById("rotate-right").onclick=()=>model.orbit(30,0);
document.getElementById("zoom-in").onclick=()=>model.zoomBy(1.18);
document.getElementById("zoom-out").onclick=()=>model.zoomBy(1/1.18);
document.getElementById("reset-view").onclick=()=>model.reset();
document.getElementById("product-search").addEventListener("input",renderProducts);
document.getElementById("map-floor").addEventListener("change",event=>{model.setFloor(event.target.value);selectedProduct=null;filteredShelf=null;selection.replaceChildren(node("p","已切换楼层，点击货架或商品查看位置。"));renderFloorControls();renderProducts();});
function renderFloorControls(){
  const select=document.getElementById("map-floor");select.replaceChildren();mapData.layout.floors.forEach(floor=>select.add(new Option(floor.name,floor.id)));select.value=model.floorId;
  const buttons=document.getElementById("shelf-buttons");buttons.replaceChildren();
  const all=node("button","全部商品");all.onclick=()=>{filteredShelf=null;renderProducts();};buttons.append(all);
  mapData.layout.shelves.filter(shelf=>shelf.floor_id===model.floorId).forEach(shelf=>{const button=node("button",`${shelf.zone.replace("演示","")} · ${shelf.name}`);button.dataset.shelf=shelf.id;button.onclick=()=>selectShelf(shelf.id);buttons.append(button);});
  updateShelfButtons();
}
function updateShelfButtons() {document.querySelectorAll("[data-shelf]").forEach(button=>button.classList.toggle("active",button.dataset.shelf===model.shelfId));}
function selectProduct(product) {
  selectedProduct=product.id;filteredShelf=null;
  model.select(product.map_shelf_id,product.map_level);
  renderFloorControls();
  selection.replaceChildren(node("h3",product.name),node("p",product.map_message),node("strong",`${product.price_display} / ${product.unit || "销售单位待补充"}`),node("p",`库存 ${product.stock_quantity} · ${product.stock_quantity ? "在售" : "暂时缺货"}`));
  const url=new URL(window.location.href);url.searchParams.set("product_id",String(product.id));history.replaceState(null,"",url);
  updateShelfButtons();renderProducts();
}
function selectShelf(id) {
  if(!mapData)return;
  const shelf=mapData.layout.shelves.find(item=>item.id===id);if(!shelf)return;
  selectedProduct=null;filteredShelf=id;model.select(id,null);
  renderFloorControls();
  selection.replaceChildren(node("h3",shelf.name),node("p",`${shelf.zone} · 共 ${shelf.levels} 层（从下往上）`),node("p","下方列出这个货架上的商品，点击商品可进一步定位层数。"));
  const url=new URL(window.location.href);url.searchParams.delete("product_id");history.replaceState(null,"",url);
  updateShelfButtons();renderProducts();
}
function renderProducts() {
  if(!mapData)return;
  const query=document.getElementById("product-search").value.trim().toLowerCase();
  const products=mapData.products.filter(product=>(!filteredShelf||product.map_shelf_id===filteredShelf)&&[product.name,product.zone,product.shelf,product.category].some(value=>String(value||"").toLowerCase().includes(query)))
    .sort((a,b)=>Number(Boolean(b.map_shelf_id))-Number(Boolean(a.map_shelf_id))||a.id-b.id);
  document.getElementById("product-count").textContent=`${products.length} 件商品 · ${products.filter(product=>product.map_shelf_id).length} 件已关联货架`;
  productList.replaceChildren();
  products.forEach(product=>{
    const button=node("button","","product-button");button.type="button";button.classList.toggle("active",selectedProduct===product.id);
    const info=document.createElement("span");info.append(node("b",product.name),node("small",product.map_shelf_id?`${product.map_floor_name} · ${product.location_display}`:"尚未关联地图位置"));
    button.append(info,node("span",product.price_display));button.onclick=()=>selectProduct(product);productList.append(button);
  });
  if(!products.length)productList.append(node("p","没有找到对应商品，请尝试其他名称或货架。","muted"));
}
async function loadMap() {
  try {
    const response=await fetch("/api/store-map",{signal:AbortSignal.timeout(10000)});const data=await response.json();if(!response.ok)throw new Error(data.error||"地图加载失败");
    mapData=data;model.setLayout(data.layout);resizeModel();
    document.getElementById("layout-label").textContent=data.layout.is_demo?"演示布局 · 非实际门店平面图":data.layout.name;
    const legend=document.getElementById("legend"),zones=new Map();
    data.layout.shelves.forEach(shelf=>zones.set(shelf.zone,shelf.color));
    zones.forEach((color,name)=>{const label=node("span",name.replace("演示",""));const dot=document.createElement("i");dot.style.background=color;label.prepend(dot);legend.append(label);});
    renderFloorControls();
    const productId=Number(new URLSearchParams(window.location.search).get("product_id"));
    const product=data.products.find(item=>item.id===productId);
    if(product)selectProduct(product);else {renderProducts();if(productId)selection.replaceChildren(node("p","该商品不存在或已下架，请选择其他商品。"));}
  } catch(error) {document.getElementById("map-error").textContent=error.message||"无法加载地图，请检查服务连接";document.getElementById("layout-label").textContent="地图暂不可用";}
}
loadMap();
