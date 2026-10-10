<script setup>
import { uuid } from "@/shared/uuid";
import { useConfirm } from "@/shared/confirmation";
import { computed, ref, onMounted, onUnmounted, watch } from "vue";
import { useRoute, onBeforeRouteLeave } from "vue-router";
import { api, notify, session } from "@/shared/api";
import StoreModel from "@/shared/components/StoreModel.vue";
import PlanMap from "@/shared/components/PlanMap.vue";
const confirmAction = useConfirm();
const view = ref(useRoute().path.startsWith('/manage') ? "3d" : "2d"),
  level = ref(null);
const moduleName = ref(""),
  moduleId = ref("");
const route = useRoute(),
  editable = route.path.startsWith("/manage"),
  data = ref(null),
  layout = ref(null),
  floorId = ref(""),
  selected = ref(""),
  search = ref(String(route.query.q || "")),
  error = ref(""),
  busy = ref(false),
  baseline = ref(""),
  kind = ref("shelves");
const snapToGrid = ref(true);
const locatedProduct = ref(null);
let dragging = null;
const palette = [
  { key: "standard", group: "shelves", label: "标准单面货架", note: "常温商品 · 3 层", color: "#81a996", width: 2.4, depth: 0.9, height: 2.1, levels: 3 },
  { key: "double", group: "shelves", label: "双面岛式货架", note: "双侧陈列 · 4 层", color: "#b0a27b", width: 2.8, depth: 1.4, height: 2.2, levels: 4 },
  { key: "fridge", group: "shelves", label: "立式冷藏柜", note: "饮品乳品 · 4 层", color: "#7baeb9", width: 2.2, depth: 0.9, height: 2.3, levels: 4 },
  { key: "display", group: "shelves", label: "端头促销台", note: "活动陈列 · 2 层", color: "#c79c78", width: 1.5, depth: 1.2, height: 1.35, levels: 2 },
  { key: "produce", group: "fixtures", label: "生鲜岛台", note: "区域地标", color: "#93ad75", width: 2.4, depth: 1.6, height: 0.9 },
  { key: "freezer", group: "fixtures", label: "卧式冷冻柜", note: "冷链设施", color: "#82b9c7", width: 2.2, depth: 1.1, height: 1.1 },
  { key: "checkout", group: "fixtures", label: "收银台", note: "结账动线", color: "#71848d", width: 2, depth: 1.1, height: 1.05 },
  { key: "service", group: "fixtures", label: "服务台", note: "咨询与售后", color: "#87aa9c", width: 2, depth: 1.1, height: 1.05 },
  { key: "basket", group: "fixtures", label: "购物篮站", note: "入口设施", color: "#bd9d72", width: 1, depth: 0.9, height: 0.85 },
  { key: "pillar", group: "fixtures", label: "结构柱", note: "建筑结构", color: "#a0a9a5", width: 0.7, depth: 0.7, height: 3 },
  { key: "wall", group: "walls", label: "隔断墙", note: "空间分区", color: "#87958c", width: 3, depth: 0.2, height: 2.8 },
];
const dirty = computed(
  () => layout.value && JSON.stringify(layout.value) !== baseline.value,
);
const floor = computed(() =>
  layout.value?.floors.find((f) => f.id === floorId.value),
);
const objects = computed(() =>
  [...(layout.value?.shelves || []), ...(layout.value?.walls || []), ...(layout.value?.fixtures || [])].filter(
    (s) => s.floor_id === floorId.value,
  ),
);
const object = computed(() =>
  [...(layout.value?.shelves || []), ...(layout.value?.walls || []), ...(layout.value?.fixtures || [])].find(
    (s) => s.id === selected.value,
  ),
);
const matches = computed(() =>
  (data.value?.products || []).filter((p) =>
    `${p.name}${p.zone}${p.shelf}`.includes(search.value),
  ),
);
const selectedProducts = computed(() =>
  (data.value?.products || []).filter((p) => p.map_shelf_id === selected.value),
);
function transform(o) {
  return `rotate(${o.rotation || 0} ${o.x + o.width / 2} ${o.z + o.depth / 2})`;
}
function mapPoint(event, svg) {
  // SVG may be letterboxed: its screen transform, rather than the bounding
  // rectangle, maps mouse/touch coordinates to the floor's x/z coordinates.
  const matrix = svg.getScreenCTM();
  if (!matrix) return null;
  const point = new DOMPoint(event.clientX,event.clientY).matrixTransform(matrix.inverse());
  return { x:point.x, z:point.y };
}
function selectObject(id) {
  if (busy.value) return;
  selected.value = id;
  level.value = null;
  locatedProduct.value = null;
}
function startDrag(event, item) {
  if (busy.value) return;
  selectObject(item.id);
  if (!editable || view.value !== "2d") return;
  const svg = event.currentTarget.ownerSVGElement;
  const point = mapPoint(event, svg);
  if (!point) return;
  dragging = { id: item.id, dx: point.x - item.x, dz: point.z - item.z };
  svg.setPointerCapture?.(event.pointerId);
}
function moveDrag(event) {
  if (busy.value || !dragging || !object.value || object.value.id !== dragging.id) return;
  const point = mapPoint(event, event.currentTarget);
  if (!point) return;
  const step = snapToGrid.value ? 0.5 : 0.05;
  object.value.x = Math.max(0, Math.min(floor.value.width - object.value.width, Math.round((point.x - dragging.dx) / step) * step));
  object.value.z = Math.max(0, Math.min(floor.value.depth - object.value.depth, Math.round((point.z - dragging.dz) / step) * step));
}
function stopDrag() { dragging = null; }
async function load(force = false) {
  if (busy.value) return;
  if (
    dirty.value &&
    !force &&
    !await confirmAction("重新载入将放弃未保存的地图修改，是否继续？", { title: "重新载入地图", confirmText: "放弃修改并载入", danger: true })
  )
    return;
  if (busy.value) return;
  busy.value = true;
  stopDrag();
  try {
    data.value = await api("/store-map");
    layout.value = JSON.parse(JSON.stringify(data.value.layout));
    baseline.value = JSON.stringify(layout.value);
    floorId.value = layout.value.floors[0].id;
    selected.value = "";
    level.value = null;
    locatedProduct.value = null;
    error.value = "";
    if (search.value && matches.value[0]) {
      locatedProduct.value = matches.value[0];
      floorId.value = matches.value[0].map_floor_id || floorId.value;
      selected.value = matches.value[0].map_shelf_id || "";
    }
  } catch (e) {
    error.value = e.message;
  } finally { busy.value = false; }
}
function locate(p) {
  if (busy.value) return;
  locatedProduct.value = p;
  if (p.map_floor_id) floorId.value = p.map_floor_id;
  selected.value = p.map_shelf_id || "";
  level.value = p.map_level;
  if (!p.map_shelf_id) notify(p.map_message || "商品尚未配置位置", true);
}
function addObject(preset = palette.find((item) => item.group === kind.value)) {
  if (busy.value) return;
  if (!preset || !floor.value) return;
  const index = layout.value[preset.group].length + 1;
  let position = null;
  search: for (let z = 0.5; z + preset.depth <= floor.value.depth; z += 0.5) {
    for (let x = 0.5; x + preset.width <= floor.value.width; x += 0.5) {
      if (!objects.value.some((item) => x < item.x + item.width + 0.25 && x + preset.width + 0.25 > item.x && z < item.z + item.depth + 0.25 && z + preset.depth + 0.25 > item.z)) {
        position = { x, z };
        break search;
      }
    }
  }
  if (!position) return notify("当前楼层没有足够的空位，请先调整已有组件", true);
  const o = {
    id: uuid(),
    name: `${preset.label}${index}`,
    floor_id: floorId.value,
    ...position,
    width: preset.width,
    depth: preset.depth,
    height: preset.height,
    rotation: 0,
    color: preset.color,
    ...(preset.group === "shelves" ? { zone: "新区域", levels: preset.levels, kind: preset.key } : preset.group === "fixtures" ? { kind: preset.key } : {}),
  };
  layout.value[preset.group].push(o);
  selected.value = o.id;
  view.value = "2d";
}
async function removeObject() {
  if (busy.value) return;
  if (!await confirmAction("确认移除选中物体？关联商品的货架需先在商品管理中迁移商品。", { title: "移除物体", confirmText: "确认移除", danger: true }))
    return;
  if (busy.value) return;
  for (const k of ["shelves", "walls", "fixtures"])
    layout.value[k] = layout.value[k].filter((o) => o.id !== selected.value);
  selected.value = "";
}
function addFloor() {
  if (busy.value) return;
  const id = uuid();
  layout.value.floors.push({
    id,
    name: `${layout.value.floors.length + 1}楼`,
    width: 20,
    depth: 16,
  });
  floorId.value = id;
  selected.value = "";
}
async function removeFloor() {
  if (busy.value) return;
  if (layout.value.floors.length === 1) {
    notify("至少保留一个楼层", true);
    return;
  }
  if (!await confirmAction("确认删除当前楼层及其物体？关联商品的货架会由服务器校验。", { title: "删除楼层", confirmText: "确认删除", danger: true }))
    return;
  if (busy.value) return;
  const id = floorId.value;
  layout.value.floors = layout.value.floors.filter((f) => f.id !== id);
  for (const k of ["shelves", "walls", "fixtures"])
    layout.value[k] = layout.value[k].filter((o) => o.floor_id !== id);
  floorId.value = layout.value.floors[0].id;
  selected.value = "";
}
async function save() {
  if (busy.value) return;
  stopDrag();
  const submitted = JSON.parse(JSON.stringify(layout.value));
  const revision = data.value.revision;
  busy.value = true;
  error.value = "";
  try {
    const result = await api("/admin/store-layout", {
      method: "PUT",
      body: { layout: submitted, revision },
    });
    layout.value = JSON.parse(JSON.stringify(result.layout));
    data.value = { ...data.value, layout: result.layout, revision: result.revision };
    baseline.value = JSON.stringify(layout.value);
    notify("地图布局已保存");
  } catch (e) {
    error.value = e.message;
  } finally {
    busy.value = false;
  }
}
function saveModule() {
  if (busy.value) return;
  if (!moduleName.value.trim()) return notify("请填写布局模板名称", true);
  if (!objects.value.length) return notify("不能保存空楼层模板", true);
  if (layout.value.modules.length >= 20)
    return notify("最多保存20个布局模板", true);
  const copy = (key) =>
    layout.value[key]
      .filter((o) => o.floor_id === floorId.value)
      .map((o) => ({ ...o, floor_id: "floor-1" }));
  const id = uuid();
  layout.value.modules.push({
    id,
    name: moduleName.value.trim(),
    width: floor.value.width,
    depth: floor.value.depth,
    shelves: copy("shelves"),
    walls: copy("walls"),
    fixtures: copy("fixtures"),
  });
  moduleId.value = id;
  moduleName.value = "";
  notify("模板已加入，请保存地图修改");
}
function applyModule() {
  if (busy.value) return;
  const module = layout.value.modules.find((m) => m.id === moduleId.value);
  if (!module) return;
  if (layout.value.floors.length >= 20) return notify("最多创建20个楼层", true);
  const id = uuid(),
    suffix = id.slice(0, 6);
  layout.value.floors.push({
    id,
    name: module.name,
    width: module.width,
    depth: module.depth,
  });
  for (const key of ["shelves", "walls", "fixtures"])
    for (const item of module[key] || [])
      layout.value[key].push({
        ...item,
        id: uuid(),
        floor_id: id,
        ...(key === "shelves"
          ? { zone: `${item.zone.slice(0, 45)}-${suffix}` }
          : {}),
      });
  floorId.value = id;
  selected.value = "";
  notify("已创建模板楼层，请关联商品并保存地图修改");
}
async function removeModule() {
  if (busy.value) return;
  if (!moduleId.value || !await confirmAction("确认删除此布局模板？已创建的楼层不受影响。", { title: "删除布局模板", confirmText: "确认删除", danger: true }))
    return;
  if (busy.value) return;
  layout.value.modules = layout.value.modules.filter(
    (m) => m.id !== moduleId.value,
  );
  moduleId.value = "";
}
function beforeUnload(e) {
  if (dirty.value) {
    e.preventDefault();
    e.returnValue = "";
  }
}
onBeforeRouteLeave(() => !session.user || (!busy.value && (!dirty.value || confirmAction(
  "地图有未保存修改，确认离开？",
  { title: "离开地图编辑", confirmText: "放弃修改并离开", danger: true },
))));
onMounted(() => {
  load();
  window.addEventListener("beforeunload", beforeUnload);
});
onUnmounted(() => window.removeEventListener("beforeunload", beforeUnload));
watch(
  () => route.query.q,
  (q) => {
    search.value = String(q || "");
    if (matches.value[0]) locate(matches.value[0]);
  },
);
</script>
<template>
  <p v-if="error" role="alert" class="error-message">
    {{ error }} <button :disabled="busy" @click="load()">重新载入</button>
  </p>
  <template v-if="layout"
    ><div class="toolbar">
      <select :disabled="busy" v-model="view" aria-label="地图视图">
        <option value="3d">三维视图</option>
        <option value="2d">平面视图</option></select
      ><select :disabled="busy" v-model="floorId" aria-label="选择楼层" @change="selectObject('')">
        <option v-for="f in layout.floors" :key="f.id" :value="f.id">
          {{ f.name }}
        </option></select
      ><input :disabled="busy"
        v-model="search"
        placeholder="搜索商品，定位货架"
        aria-label="地图商品搜索"
      /><button :disabled="busy" @click="load()">重新载入</button
      ><RouterLink v-if="editable" to="/manage/products" class="secondary"
        >商品位置关联 →</RouterLink
      ><button
        v-if="editable"
        class="primary"
        :disabled="busy || (busy || !dirty)"
        @click="save"
      >
        {{ busy ? "保存中…" : dirty ? "保存地图修改" : "地图已保存" }}
      </button>
    </div>
    <p class="hint">
      {{
        editable
          ? "选择物体编辑位置、尺寸与朝向；商品的区域和货架名称在商品管理中关联。"
          : "搜索商品后点击定位，或直接点击货架查看商品。"
      }}{{ layout.is_demo ? " 当前为演示布局。" : "" }}
    </p>
    <div class="map-layout">
      <section class="panel map-canvas">
        <div class="map-location" role="status" aria-live="polite">
          <strong>{{ locatedProduct?.name || object?.name || '商品位置' }}</strong>
          <span v-if="locatedProduct">{{ locatedProduct.map_message || locatedProduct.location_display || '商品尚未配置位置' }}</span>
          <span v-else-if="object">{{ floor?.name }} · {{ object.zone }} · {{ object.name }}<template v-if="object.levels"> · 共 {{ object.levels }} 层</template></span>
          <span v-else>选择商品或货架，查看具体位置</span>
          <small v-if="selected">青蓝色：目标货架 · 金黄色：商品所在层 · 层数从下往上计算</small>
        </div>
        <StoreModel
          v-if="view === `3d`"
          :layout="layout"
          :floor-id="floorId"
          :selected="selected"
          :level="level"
          @select="selectObject"
        /><PlanMap v-else-if="!editable" :layout="layout" :floor-id="floorId" :selected="selected" @select="selectObject" @error="error=$event" /><svg
          v-else-if="floor"
          :viewBox="`-1 -1 ${floor.width + 2} ${floor.depth + 2}`"
          role="img"
          aria-label="门店楼层地图"
          @pointermove="moveDrag"
          @pointerup="stopDrag"
          @pointercancel="stopDrag"
        >
          <defs>
            <pattern
              id="grid"
              width="1"
              height="1"
              patternUnits="userSpaceOnUse"
            >
              <path
                d="M 1 0 L 0 0 0 1"
                fill="none"
                stroke="#dce6de"
                stroke-width="0.025"
              />
            </pattern>
          </defs>
          <rect
            x="0"
            y="0"
            :width="floor.width"
            :height="floor.depth"
            fill="url(#grid)"
            stroke="#bbcfc1"
            stroke-width=".06"
          />
          <g
            v-for="o in objects"
            :key="o.id"
            tabindex="0"
            role="button"
            :aria-label="o.name"
            @click="selectObject(o.id)"
            @keydown.enter="selectObject(o.id)"
            @pointerdown="startDrag($event, o)"
            :transform="transform(o)"
            class="map-object"
          >
            <rect
              :x="o.x"
              :y="o.z"
              :width="o.width"
              :height="o.depth"
              :fill="selected === o.id ? '#16b8cc' : o.color"
              :class="{ 'map-selected': selected === o.id, 'map-fixture': layout.fixtures?.some((fixture) => fixture.id === o.id) }"
              :stroke="selected === o.id ? '#103c2a' : '#ffffff'"
              :stroke-width="selected === o.id ? 0.13 : 0.04"
              rx=".08"
            />

          </g>
          <g v-if="layout.entrance.floor_id === floorId">
            <circle
              :cx="layout.entrance.x"
              :cy="layout.entrance.z"
              r=".25"
              fill="#25634b"
            />
            <text
              :x="layout.entrance.x"
              :y="layout.entrance.z - 0.45"
              font-size=".35"
              text-anchor="middle"
            >
              入口
            </text>
          </g>
        </svg>
      </section>
      <aside class="panel map-inspector">
        <h2>{{ object?.name || "商品位置" }}</h2>
        <template v-if="editable && object"
          ><div class="form-grid">
            <label>名称<input :disabled="busy" v-model="object.name" /></label
            ><label v-if="object.zone !== undefined"
              >区域<input :disabled="busy" v-model="object.zone" /></label
            ><label
              v-for="[key, label] in [
                ['x', '横向位置（米）'],
                ['z', '纵向位置（米）'],
                ['width', '宽度（米）'],
                ['depth', '深度（米）'],
                ['height', '高度（米）'],
                ['rotation', '旋转角度'],
              ]"
              :key="key"
              >{{ label
              }}<input :disabled="busy"
                type="number"
                step="0.1"
                v-model.number="object[key]" /></label
            ><label v-if="object.levels"
              >层数<input :disabled="busy"
                type="number"
                min="1"
                max="10"
                v-model.number="object.levels" /></label
            ><label>颜色<input :disabled="busy" type="color" v-model="object.color" /></label
            ><label v-if="object.kind && object.levels"
              >货架类型<select :disabled="busy" v-model="object.kind">
                <option value="standard">标准货架</option>
                <option value="double">双面货架</option>
                <option value="fridge">冷柜</option>
              <option value="display">展台</option>
              </select></label
            ><label v-if="object.kind && !object.levels"
              >设施类型<select :disabled="busy" v-model="object.kind">
                <option value="checkout">收银台</option>
                <option value="service">服务台</option>
                <option value="basket">购物篮站</option>
                <option value="pillar">结构柱</option>
                <option value="freezer">卧式冷冻柜</option>
                <option value="produce">生鲜岛台</option>
              </select></label
            ><button :disabled="busy" class="danger-text wide" @click="removeObject">
              移除选中物体
            </button>
          </div></template
        ><template v-else-if="selected"
          ><p class="muted">{{ object?.zone }}</p>
          <button :disabled="busy"
            v-for="p in selectedProducts"
            :key="p.id"
            class="map-result"
            @click="locate(p)"
          >
            <b>{{ p.name }}</b
            ><small>{{ p.map_message }}</small>
          </button>
          <p v-if="!selectedProducts.length" class="muted">
            此货架暂无关联商品
          </p></template
        >
        <h3 v-if="search">搜索结果</h3>
        <div class="map-results" v-if="search || !selected">
          <button :disabled="busy"
            v-for="p in matches"
            :key="p.id"
            class="map-result"
            @click="locate(p)"
          >
            <b>{{ p.name }}</b
            ><small>{{ p.map_message }}</small>
          </button>
          <p v-if="!matches.length">没有匹配的商品</p>
        </div>
      </aside>
    </div>
    <section v-if="editable" class="panel">
      <h2>楼层与布局</h2>
      <div class="toolbar">
        <input :disabled="busy"
          v-model="moduleName"
          aria-label="布局模板名称"
          placeholder="将当前楼层保存为布局模板"
          maxlength="80"
        /><button :disabled="busy" @click="saveModule">保存为模板</button>
      </div>
      <div class="toolbar">
        <select :disabled="busy" v-model="moduleId" aria-label="选择布局模板">
          <option value="">选择已保存的布局模板</option>
          <option v-for="m in layout.modules" :key="m.id" :value="m.id">
            {{ m.name }}
          </option></select
        ><button :disabled="busy || (!moduleId)" @click="applyModule">
          从模板创建楼层</button
        ><button
          :disabled="busy || (!moduleId)"
          class="danger-text"
          @click="removeModule"
        >
          删除模板
        </button>
      </div>
      <p class="muted small">
        布局模板复用货架和墙体；新楼层的商品位置请在商品管理中关联。
      </p>
      <h3>门店组件库</h3>
      <p class="muted small">选择组件即可放置到空闲位置；平面视图可拖动，设施用于标记购物动线，货架可关联商品。</p>
      <div class="map-palette">
        <button :disabled="busy" v-for="preset in palette" :key="preset.key" class="map-palette-card" @click="addObject(preset)">
          <span class="map-palette-icon" :style="{ '--component-color': preset.color }">{{ preset.group === 'shelves' ? '▤' : preset.group === 'walls' ? '┃' : '▦' }}</span>
          <strong>{{ preset.label }}</strong><small>{{ preset.note }}</small>
        </button>
      </div>
      <div class="toolbar">
        <label class="map-snap"><input :disabled="busy" type="checkbox" v-model="snapToGrid" /> 0.5 米网格吸附</label>
        <button :disabled="busy" @click="addFloor">新增楼层</button
        ><button :disabled="busy" class="danger-text" @click="removeFloor">删除当前楼层</button>
      </div>
      <div class="form-grid" v-if="floor">
        <label>楼层名称<input :disabled="busy" v-model="floor.name" /></label
        ><label
          >楼层宽度（米）<input :disabled="busy"
            type="number"
            min="3"
            max="200"
            v-model.number="floor.width" /></label
        ><label
          >楼层深度（米）<input :disabled="busy"
            type="number"
            min="3"
            max="200"
            v-model.number="floor.depth" /></label
        ><label
          >入口所在楼层<select :disabled="busy" v-model="layout.entrance.floor_id">
            <option v-for="f in layout.floors" :key="f.id" :value="f.id">
              {{ f.name }}
            </option>
          </select></label
        ><label
          >入口横向位置<input :disabled="busy"
            type="number"
            step="0.1"
            v-model.number="layout.entrance.x" /></label
        ><label
          >入口纵向位置<input :disabled="busy"
            type="number"
            step="0.1"
            v-model.number="layout.entrance.z"
        /></label>
      </div></section
  ></template>
  <p v-else-if="!error" class="empty">正在加载门店地图…</p>
</template>

<style scoped>
.map-canvas { flex-direction: column; align-items: stretch; }
.map-location { display: flex; flex-direction: column; gap: 6px; padding: 14px 18px; margin-bottom: 12px; background: #effbfc; border: 1px solid #b5e5eb; border-radius: 12px; color: #164e63; overflow-wrap: anywhere; }
.map-location small { color: #526975; }
.map-selected { animation: shelf-pulse 2.8s ease-in-out infinite; }
@keyframes shelf-pulse { 0%, 100% { fill: #16b8cc; } 50% { fill: #a5f3fc; } }
@media (prefers-reduced-motion: reduce) { .map-selected { animation: none; } }
</style>
