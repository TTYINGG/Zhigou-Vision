const StoreModel=require('../../utils/store-model');
Component({
  properties:{layout:{type:Object,value:null},floorId:String,selected:String,routes:{type:Array,value:[]}},
  observers:{'layout,floorId,selected,routes'(){this.update();}},
  lifetimes:{
    ready(){this.createSelectorQuery().select('#plan').fields({node:true,size:true}).exec(items=>{
      if(this.disposed||!items[0]?.node)return;
      const {node,width,height}=items[0],ratio=Math.min((wx.getWindowInfo?wx.getWindowInfo():wx.getSystemInfoSync()).pixelRatio||1,2);
      node.width=width*ratio;node.height=height*ratio;const ctx=node.getContext('2d');ctx.scale(ratio,ratio);
      this.model=new StoreModel.PlanView(ctx,width,height);this.update();
    });},
    detached(){this.disposed=true;this.model=null;this.drag=null;},
  },
  methods:{
    update(){if(!this.model)return;const p=this.properties;this.model.setLayout(p.layout);this.model.setFloor(p.floorId);const selected=[...(p.layout?.shelves||[]),...(p.layout?.walls||[]),...(p.layout?.fixtures||[])].find(item=>item.id===p.selected&&item.floor_id===p.floorId);this.model.select(selected?.id||null,null);try{this.model.setRoutes(p.routes);}catch(e){this.triggerEvent('error',{message:e.message});}},
    start(e){const t=e.touches[0];this.drag={x:t.x,y:t.y,startX:t.x,startY:t.y,moved:e.touches.length>1};this.distance=e.touches.length>1?Math.hypot(e.touches[1].x-t.x,e.touches[1].y-t.y):null;},
    move(e){if(!this.model||!this.drag)return;const t=e.touches[0];
      if(e.touches.length>1){const distance=Math.hypot(e.touches[1].x-t.x,e.touches[1].y-t.y);if(this.distance>0)this.model.zoomBy(distance/this.distance);this.distance=distance;this.drag.moved=true;return;}
      this.drag.moved ||= Math.hypot(t.x-this.drag.startX,t.y-this.drag.startY)>5;
      if(this.drag.moved)this.model.orbit(t.x-this.drag.x);this.drag.x=t.x;this.drag.y=t.y;
    },
    end(){if(this.model&&this.drag&&!this.drag.moved){const id=this.model.hitTest(this.drag.x,this.drag.y);if(id)this.triggerEvent('select',{id});}this.drag=null;this.distance=null;},
    cancel(){this.drag=null;this.distance=null;},
    left(){this.model?.orbit(-30);},right(){this.model?.orbit(30);},zoomIn(){this.model?.zoomBy(1.18);},zoomOut(){this.model?.zoomBy(1/1.18);},reset(){this.model?.reset();},
  },
});
