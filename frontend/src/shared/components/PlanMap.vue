<script setup>
import { ref, onMounted, onUnmounted, watch } from 'vue';
import '../../../../shared/store-model/store-model.js';
const props=defineProps({layout:Object, floorId:String, selected:String, routes:{type:Array,default:()=>[]}});
const emit=defineEmits(['select','error']);
const canvas=ref(null); let model, observer, drag;
function update() {
  if(!model) return;
  model.setLayout(props.layout); model.setFloor(props.floorId);
  const selected=[...(props.layout?.shelves||[]),...(props.layout?.walls||[]),...(props.layout?.fixtures||[])].find(item=>item.id===props.selected&&item.floor_id===props.floorId);
  model.select(selected?.id||null,null);
  try { model.setRoutes(props.routes); } catch(error) { emit('error',error.message); }
}
function resize() {
  const rect=canvas.value.getBoundingClientRect(), ratio=Math.min(window.devicePixelRatio||1,2);
  canvas.value.width=Math.round(rect.width*ratio);canvas.value.height=Math.round(rect.height*ratio);
  model.ctx.setTransform(ratio,0,0,ratio,0,0);model.resize(rect.width,rect.height);
}
function down(e) { if(!e.isPrimary)return; drag={id:e.pointerId,x:e.clientX,y:e.clientY,startX:e.clientX,startY:e.clientY,moved:false};canvas.value.setPointerCapture(e.pointerId); }
function move(e) {
  if(!drag||drag.id!==e.pointerId)return;
  drag.moved ||= Math.hypot(e.clientX-drag.startX,e.clientY-drag.startY)>5;
  if(drag.moved)model.orbit(e.clientX-drag.x);drag.x=e.clientX;drag.y=e.clientY;
}
function up(e) {
  if(!drag||drag.id!==e.pointerId)return;
  if(!drag.moved && Math.hypot(e.clientX-drag.startX,e.clientY-drag.startY)<=5) {
    const rect=canvas.value.getBoundingClientRect(),id=model.hitTest(e.clientX-rect.left,e.clientY-rect.top);if(id)emit('select',id);
  }
  drag=null;
}
onMounted(()=>{model=new window.StoreModel.PlanView(canvas.value.getContext('2d'),1,1);update();observer=new ResizeObserver(resize);observer.observe(canvas.value);});
onUnmounted(()=>{observer?.disconnect();drag=null;});
watch(()=>[props.layout,props.floorId,props.selected,props.routes],update,{deep:true});
</script>
<template>
  <div class="plan-map">
    <canvas ref="canvas" aria-label="门店二维平面图，可拖动旋转，路线保持门店坐标" @pointerdown="down" @pointermove="move" @pointerup="up" @pointercancel="drag=null" @wheel.prevent="model.zoomBy($event.deltaY<0?1.1:1/1.1)" />
    <div class="toolbar"><button @click="model.orbit(-30)" aria-label="向左旋转平面图">↶</button><button @click="model.orbit(30)" aria-label="向右旋转平面图">↷</button><button @click="model.zoomBy(1.18)" aria-label="放大平面图">＋</button><button @click="model.zoomBy(1/1.18)" aria-label="缩小平面图">－</button><button @click="model.reset()">重置平面图</button></div>
    <p class="muted">起点与到达需主动确认；设备画面不会更新店内位置。</p>
  </div>
</template>
<style scoped>canvas{display:block;width:100%;height:440px;touch-action:none}.toolbar{justify-content:center}p{font-size:12px}@media(max-width:650px){canvas{height:330px}}</style>
