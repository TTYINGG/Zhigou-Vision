const api = require("../../utils/api");
const StoreModel = require("../../utils/store-model");
const sessionPage = require("../../utils/session-page");

Page(sessionPage.withSession({
  data: {view:'2d',loading:true,error:"",query:"",products:[],visibleProducts:[],shelves:[],floors:[],floorIndex:0,visibleShelves:[],selected:null,selectedShelf:null,isDemo:true},
  onLoad(options) {this.productId=Number(options.product_id || 0);if(options.view==='3d')this.setData({view:'3d'});},
  onReady() {
    this.createSelectorQuery().select("#store-model").fields({node:true,size:true}).exec(result=>{
      if(this.disposed)return;
      if(!result[0] || !result[0].node){this.setData({loading:false,error:"画布初始化失败，请升级微信后重试"});return;}
      this.visible = this.visible !== false;this.canvas=result[0].node;this.canvasWidth=result[0].width;this.canvasHeight=result[0].height;
      const ratio=Math.min((wx.getWindowInfo ? wx.getWindowInfo() : wx.getSystemInfoSync()).pixelRatio || 1,2);
      this.canvas.width=this.canvasWidth*ratio;this.canvas.height=this.canvasHeight*ratio;
      const ctx=this.canvas.getContext("2d");ctx.scale(ratio,ratio);
      this.model=new (this.data.view==='3d'?StoreModel:StoreModel.PlanView)(ctx,this.canvasWidth,this.canvasHeight);if(this.visible&&this.data.view==='3d')this.model.startAnimation(this.canvas);this.loadMap();
    });
  },
  onShow(){this.visible=true;if(this.model){if(this.data.view==='3d')this.model.startAnimation(this.canvas);this.loadMap();}},
  onHide(){this.visible=false;this.mapGeneration=(this.mapGeneration||0)+1;if(this.model)this.model.stopAnimation();},
  onUnload(){this.disposed=true;this.onHide();this.model=null;this.canvas=null;},
  onSessionReset(){this.mapGeneration=(this.mapGeneration||0)+1;if(this.model){this.model.stopAnimation();this.model.setLayout(null);if(this.visible)this.loadMap();}},
  changeView(event){
    const view=event.currentTarget.dataset.view;
    if(!this.model || !['2d','3d'].includes(view) || view===this.data.view)return;
    const old=this.model;old.stopAnimation();
    this.model=new (view==='2d'?StoreModel.PlanView:StoreModel)(old.ctx,this.canvasWidth,this.canvasHeight);
    if(old.layout){this.model.setLayout(old.layout);this.model.setFloor(old.floorId);this.model.select(old.shelfId,old.level);}
    this.setData({view});if(view==='3d'&&this.visible)this.model.startAnimation(this.canvas);
  },
  loadMap() {
    if(!this.model){this.onReady();return;}
    const session=api.getSessionContext(),generation=this.mapGeneration=(this.mapGeneration||0)+1;
    const current=()=>!this.disposed&&this.visible!==false&&api.isSessionCurrent(session)&&generation===this.mapGeneration;
    this.setData({loading:true,error:""});
    return api.request("/api/store-map",{timeout:10000}).then(data=>{
      if(!current())return;
      this.model.setLayout(data.layout);
      this.setData({products:data.products,shelves:data.layout.shelves,floors:data.layout.floors,isDemo:data.layout.is_demo,loading:false});
      this.updateFloorState();
      this.filterProducts();
      if(this.productId){const product=data.products.find(item=>item.id===this.productId);if(product)this.selectProduct(product);else this.setData({error:"该商品不存在或已下架"});}
    }).catch(error=>{if(current())this.setData({loading:false,error:api.toUserMessage(error)});});
  },
  updateQuery(event){this.setData({query:event.detail.value});this.filterProducts();},
  filterProducts(){
    const query=this.data.query.trim().toLowerCase(),shelf=this.data.selectedShelf;
    const visibleProducts=this.data.products.filter(item=>(!shelf || item.map_shelf_id===shelf.id)&&[item.name,item.zone,item.shelf,item.category].some(value=>String(value||"").toLowerCase().includes(query))).sort((a,b)=>Number(Boolean(b.map_shelf_id))-Number(Boolean(a.map_shelf_id))||a.id-b.id);
    this.setData({visibleProducts});
  },
  chooseProduct(event){const product=this.data.products.find(item=>item.id===Number(event.currentTarget.dataset.id));if(product)this.selectProduct(product);},
  selectProduct(product){this.model.select(product.map_shelf_id,product.map_level);this.setData({selected:product,selectedShelf:null});this.updateFloorState();this.filterProducts();},
  changeFloor(event){const floor=this.data.floors[Number(event.detail.value)];if(!floor)return;this.model.setFloor(floor.id);this.setData({selected:null,selectedShelf:null});this.updateFloorState();this.filterProducts();},
  updateFloorState(){this.setData({floorIndex:Math.max(0,this.data.floors.findIndex(floor=>floor.id===this.model.floorId)),visibleShelves:this.data.shelves.filter(shelf=>shelf.floor_id===this.model.floorId)});},
  chooseShelf(event){this.selectShelf(event.currentTarget.dataset.id);},
  selectShelf(id){const shelf=this.data.shelves.find(item=>item.id===id);if(!shelf)return;this.model.select(id,null);this.setData({selected:null,selectedShelf:shelf});this.filterProducts();},
  showAll(){this.model.select(null,null);this.setData({selected:null,selectedShelf:null});this.filterProducts();},
  touchStart(event){const touch=event.touches[0];this.drag={x:touch.x,y:touch.y,startX:touch.x,startY:touch.y,moved:event.touches.length>1};if(event.touches.length>1)this.pinchDistance=Math.hypot(event.touches[1].x-touch.x,event.touches[1].y-touch.y);},
  touchMove(event){
    if(!this.model||!this.drag)return;
    const touch=event.touches[0];
    if(event.touches.length>1){const distance=Math.hypot(event.touches[1].x-touch.x,event.touches[1].y-touch.y);if(this.pinchDistance>0)this.model.zoomBy(distance/this.pinchDistance);this.pinchDistance=distance;this.drag.moved=true;return;}
    this.drag.moved=this.drag.moved||Math.hypot(touch.x-this.drag.startX,touch.y-this.drag.startY)>5;
    if(this.drag.moved)this.model.orbit(touch.x-this.drag.x,touch.y-this.drag.y);this.drag.x=touch.x;this.drag.y=touch.y;
  },
  touchEnd(){if(this.model&&this.drag&&!this.drag.moved){const id=this.model.hitTest(this.drag.x,this.drag.y);if(id)this.selectShelf(id);}this.drag=null;this.pinchDistance=null;},
  touchCancel(){this.drag=null;this.pinchDistance=null;},
  rotateLeft(){if(this.model)this.model.orbit(-30,0);},rotateRight(){if(this.model)this.model.orbit(30,0);},
  zoomIn(){if(this.model)this.model.zoomBy(1.18);},zoomOut(){if(this.model)this.model.zoomBy(1/1.18);},resetView(){if(this.model)this.model.reset();},
}));
