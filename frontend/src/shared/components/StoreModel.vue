<script setup>
import { ref, onMounted, onUnmounted, watch } from "vue";
import "../../../../shared/store-model/store-model.js";
const props = defineProps(["layout", "floorId", "selected", "level"]),
  emit = defineEmits(["select"]);
const canvas = ref(null);
let model,
  observer,
  motionPreference,
  drag = null;
function update() {
  if (model) {
    model.setLayout(props.layout);
    model.setFloor(props.floorId);
    model.select(props.selected, props.level || null);
  }
}
function updateAnimation() {
  model?.stopAnimation();
  if (!document.hidden && !motionPreference?.matches) model?.startAnimation(window);
}
function resize() {
  const rect = canvas.value.getBoundingClientRect(),
    ratio = Math.min(window.devicePixelRatio || 1, 2);
  canvas.value.width = Math.round(rect.width * ratio);
  canvas.value.height = Math.round(rect.height * ratio);
  model.ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  model.resize(rect.width, rect.height);
}
function down(e) {
  if(!e.isPrimary)return;
  drag = {
    id:e.pointerId,
    x: e.clientX,
    y: e.clientY,
    startX: e.clientX,
    startY: e.clientY,
    moved: false,
  };
  canvas.value.setPointerCapture(e.pointerId);
}
function move(e) {
  if (!drag || drag.id!==e.pointerId) return;
  drag.moved ||=
    Math.hypot(e.clientX - drag.startX, e.clientY - drag.startY) > 5;
  if(drag.moved)model.orbit(e.clientX - drag.x, e.clientY - drag.y);
  drag.x = e.clientX;
  drag.y = e.clientY;
}
function up(e) {
  if(!drag||drag.id!==e.pointerId)return;
  if (drag && !drag.moved) {
    const rect = canvas.value.getBoundingClientRect(),
      id = model.hitTest(e.clientX - rect.left, e.clientY - rect.top);
    if (id) emit("select", id);
  }
  drag = null;
}
onMounted(() => {
  model = new window.StoreModel(canvas.value.getContext("2d"), 1, 1);
  update();
  motionPreference = window.matchMedia("(prefers-reduced-motion: reduce)");
  motionPreference.addEventListener("change", updateAnimation);
  document.addEventListener("visibilitychange", updateAnimation);
  updateAnimation();
  observer = new ResizeObserver(resize);
  observer.observe(canvas.value);
});
onUnmounted(() => {
  observer?.disconnect();
  model?.stopAnimation();
  motionPreference?.removeEventListener("change", updateAnimation);
  document.removeEventListener("visibilitychange", updateAnimation);
});
watch(
  () => [props.layout, props.floorId, props.selected, props.level],
  update,
  { deep: true },
);
</script>
<template>
  <div class="store-model">
    <canvas
      ref="canvas"
      aria-label="三维门店模型，可拖动旋转或使用下方按钮"
      @pointerdown="down"
      @pointermove="move"
      @pointerup="up"
      @pointercancel="drag = null"
      @wheel.prevent="model.zoomBy($event.deltaY < 0 ? 1.1 : 1 / 1.1)"
    />
    <div class="toolbar">
      <button @click="model.orbit(-30, 0)" aria-label="向左旋转">↶</button
      ><button @click="model.orbit(30, 0)" aria-label="向右旋转">↷</button
      ><button @click="model.zoomBy(1.18)" aria-label="放大">＋</button
      ><button @click="model.zoomBy(1 / 1.18)" aria-label="缩小">－</button
      ><button @click="model.reset()">重置视角</button>
    </div>
  </div>
</template>
<style scoped>
.store-model {
  width: 100%;
}
canvas {
  width: 100%;
  height: 440px;
  display: block;
  touch-action: none;
}
.toolbar {
  justify-content: center;
  margin-bottom: 0;
}
@media (max-width: 760px) {
  canvas {
    height: 310px;
  }
}
</style>
