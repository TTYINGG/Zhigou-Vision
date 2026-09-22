<script setup>
import { computed, ref, onMounted, onUnmounted, watch } from "vue";
import { useRoute, onBeforeRouteLeave } from "vue-router";
import { api, notify } from "../api";
import StoreModel from "../components/StoreModel.vue";
const view = ref("3d"),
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
const dirty = computed(
  () => layout.value && JSON.stringify(layout.value) !== baseline.value,
);
const floor = computed(() =>
  layout.value?.floors.find((f) => f.id === floorId.value),
);
const objects = computed(() =>
  [...(layout.value?.shelves || []), ...(layout.value?.walls || [])].filter(
    (s) => s.floor_id === floorId.value,
  ),
);
const object = computed(() =>
  [...(layout.value?.shelves || []), ...(layout.value?.walls || [])].find(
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
async function load(force = false) {
  if (
    dirty.value &&
    !force &&
    !confirm("重新载入将放弃未保存的地图修改，是否继续？")
  )
    return;
  try {
    data.value = await api("/store-map");
    layout.value = JSON.parse(JSON.stringify(data.value.layout));
    baseline.value = JSON.stringify(layout.value);
    floorId.value = layout.value.floors[0].id;
    selected.value = "";
    error.value = "";
    if (search.value && matches.value[0]) locate(matches.value[0]);
  } catch (e) {
    error.value = e.message;
  }
}
function locate(p) {
  if (p.map_floor_id) floorId.value = p.map_floor_id;
  selected.value = p.map_shelf_id || "";
  level.value = p.map_level;
  if (!p.map_shelf_id) notify(p.map_message || "商品尚未配置位置", true);
}
function addObject() {
  const wall = kind.value === "walls";
  const o = {
    id: crypto.randomUUID(),
    name: wall ? "新墙体" : "新货架",
    floor_id: floorId.value,
    x: 1,
    z: 1,
    width: wall ? 2 : 1.5,
    depth: wall ? 0.2 : 1,
    height: 2,
    rotation: 0,
    color: wall ? "#87958c" : "#89b89c",
    ...(wall ? {} : { zone: "新区域", levels: 3, kind: "standard" }),
  };
  layout.value[kind.value].push(o);
  selected.value = o.id;
}
function removeObject() {
  if (!confirm("确认移除选中物体？关联商品的货架需先在商品管理中迁移商品。"))
    return;
  for (const k of ["shelves", "walls"])
    layout.value[k] = layout.value[k].filter((o) => o.id !== selected.value);
  selected.value = "";
}
function addFloor() {
  const id = crypto.randomUUID();
  layout.value.floors.push({
    id,
    name: `${layout.value.floors.length + 1}楼`,
    width: 20,
    depth: 16,
  });
  floorId.value = id;
  selected.value = "";
}
function removeFloor() {
  if (layout.value.floors.length === 1) {
    notify("至少保留一个楼层", true);
    return;
  }
  if (!confirm("确认删除当前楼层及其物体？关联商品的货架会由服务器校验。"))
    return;
  const id = floorId.value;
  layout.value.floors = layout.value.floors.filter((f) => f.id !== id);
  for (const k of ["shelves", "walls"])
    layout.value[k] = layout.value[k].filter((o) => o.floor_id !== id);
  floorId.value = layout.value.floors[0].id;
  selected.value = "";
}
async function save() {
  busy.value = true;
  error.value = "";
  try {
    await api("/admin/store-layout", {
      method: "PUT",
      body: { layout: layout.value, revision: data.value.revision },
    });
    baseline.value = JSON.stringify(layout.value);
    notify("地图布局已保存");
    await load(true);
  } catch (e) {
    error.value = e.message;
  } finally {
    busy.value = false;
  }
}
function saveModule() {
  if (!moduleName.value.trim()) return notify("请填写布局模板名称", true);
  if (!objects.value.length) return notify("不能保存空楼层模板", true);
  if (layout.value.modules.length >= 20)
    return notify("最多保存20个布局模板", true);
  const copy = (key) =>
    layout.value[key]
      .filter((o) => o.floor_id === floorId.value)
      .map((o) => ({ ...o, floor_id: "floor-1" }));
  const id = crypto.randomUUID();
  layout.value.modules.push({
    id,
    name: moduleName.value.trim(),
    width: floor.value.width,
    depth: floor.value.depth,
    shelves: copy("shelves"),
    walls: copy("walls"),
  });
  moduleId.value = id;
  moduleName.value = "";
  notify("模板已加入，请保存地图修改");
}
function applyModule() {
  const module = layout.value.modules.find((m) => m.id === moduleId.value);
  if (!module) return;
  if (layout.value.floors.length >= 20) return notify("最多创建20个楼层", true);
  const id = crypto.randomUUID(),
    suffix = id.slice(0, 6);
  layout.value.floors.push({
    id,
    name: module.name,
    width: module.width,
    depth: module.depth,
  });
  for (const key of ["shelves", "walls"])
    for (const item of module[key] || [])
      layout.value[key].push({
        ...item,
        id: crypto.randomUUID(),
        floor_id: id,
        ...(key === "shelves"
          ? { zone: `${item.zone.slice(0, 45)}-${suffix}` }
          : {}),
      });
  floorId.value = id;
  selected.value = "";
  notify("已创建模板楼层，请关联商品并保存地图修改");
}
function removeModule() {
  if (!moduleId.value || !confirm("确认删除此布局模板？已创建的楼层不受影响。"))
    return;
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
onBeforeRouteLeave(
  () => !dirty.value || confirm("地图有未保存修改，确认离开？"),
);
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
    {{ error }} <button @click="load()">重新载入</button>
  </p>
  <template v-if="layout"
    ><div class="toolbar">
      <select v-model="view" aria-label="地图视图">
        <option value="3d">三维视图</option>
        <option value="2d">平面视图</option></select
      ><select v-model="floorId" aria-label="选择楼层">
        <option v-for="f in layout.floors" :key="f.id" :value="f.id">
          {{ f.name }}
        </option></select
      ><input
        v-model="search"
        placeholder="搜索商品，定位货架"
        aria-label="地图商品搜索"
      /><button @click="load()">重新载入</button
      ><RouterLink v-if="editable" to="/manage/products" class="secondary"
        >商品位置关联 →</RouterLink
      ><button
        v-if="editable"
        class="primary"
        :disabled="busy || !dirty"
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
        <StoreModel
          v-if="view === `3d`"
          :layout="layout"
          :floor-id="floorId"
          :selected="selected"
          :level="level"
          @select="
            selected = $event;
            level = null;
          "
        /><svg
          v-else-if="floor"
          :viewBox="`-1 -1 ${floor.width + 2} ${floor.depth + 2}`"
          role="img"
          aria-label="门店楼层地图"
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
            @click="selected = o.id"
            @keydown.enter="selected = o.id"
            :transform="transform(o)"
            class="map-object"
          >
            <rect
              :x="o.x"
              :y="o.z"
              :width="o.width"
              :height="o.depth"
              :fill="o.color"
              :stroke="selected === o.id ? '#103c2a' : '#ffffff'"
              :stroke-width="selected === o.id ? 0.13 : 0.04"
              rx=".08"
            />
            <text
              :x="o.x + o.width / 2"
              :y="o.z + o.depth / 2"
              text-anchor="middle"
              dominant-baseline="middle"
              font-size=".3"
              fill="#163b2a"
            >
              {{ o.name }}
            </text>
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
            <label>名称<input v-model="object.name" /></label
            ><label v-if="object.zone !== undefined"
              >区域<input v-model="object.zone" /></label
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
              }}<input
                type="number"
                step="0.1"
                v-model.number="object[key]" /></label
            ><label v-if="object.levels"
              >层数<input
                type="number"
                min="1"
                max="10"
                v-model.number="object.levels" /></label
            ><label>颜色<input type="color" v-model="object.color" /></label
            ><label v-if="object.kind"
              >货架类型<select v-model="object.kind">
                <option value="standard">标准货架</option>
                <option value="double">双面货架</option>
                <option value="fridge">冷柜</option>
                <option value="display">展台</option>
              </select></label
            ><button class="danger-text wide" @click="removeObject">
              移除选中物体
            </button>
          </div></template
        ><template v-else-if="selected"
          ><p class="muted">{{ object?.zone }}</p>
          <button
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
          <button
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
        <input
          v-model="moduleName"
          aria-label="布局模板名称"
          placeholder="将当前楼层保存为布局模板"
          maxlength="80"
        /><button @click="saveModule">保存为模板</button>
      </div>
      <div class="toolbar">
        <select v-model="moduleId" aria-label="选择布局模板">
          <option value="">选择已保存的布局模板</option>
          <option v-for="m in layout.modules" :key="m.id" :value="m.id">
            {{ m.name }}
          </option></select
        ><button :disabled="!moduleId" @click="applyModule">
          从模板创建楼层</button
        ><button
          :disabled="!moduleId"
          class="danger-text"
          @click="removeModule"
        >
          删除模板
        </button>
      </div>
      <p class="muted small">
        布局模板复用货架和墙体；新楼层的商品位置请在商品管理中关联。
      </p>
      <div class="toolbar">
        <select v-model="kind" aria-label="新增物体类型">
          <option value="shelves">货架</option>
          <option value="walls">墙体</option></select
        ><button @click="addObject">新增物体</button
        ><button @click="addFloor">新增楼层</button
        ><button class="danger-text" @click="removeFloor">删除当前楼层</button>
      </div>
      <div class="form-grid" v-if="floor">
        <label>楼层名称<input v-model="floor.name" /></label
        ><label
          >楼层宽度（米）<input
            type="number"
            min="3"
            max="200"
            v-model.number="floor.width" /></label
        ><label
          >楼层深度（米）<input
            type="number"
            min="3"
            max="200"
            v-model.number="floor.depth" /></label
        ><label
          >入口所在楼层<select v-model="layout.entrance.floor_id">
            <option v-for="f in layout.floors" :key="f.id" :value="f.id">
              {{ f.name }}
            </option>
          </select></label
        ><label
          >入口横向位置<input
            type="number"
            step="0.1"
            v-model.number="layout.entrance.x" /></label
        ><label
          >入口纵向位置<input
            type="number"
            step="0.1"
            v-model.number="layout.entrance.z"
        /></label>
      </div></section
  ></template>
  <p v-else-if="!error" class="empty">正在加载门店地图…</p>
</template>
