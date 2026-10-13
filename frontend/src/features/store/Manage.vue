<script setup>
import { useConfirm } from "@/shared/confirmation";
import { computed, ref, onMounted } from "vue";
import { useRoute, onBeforeRouteLeave } from "vue-router";
import { api, post, act, session } from "@/shared/api";
import { roles } from "@/app/navigation";
import { management } from "@/features/store/management";
import DataTable from "@/shared/components/DataTable.vue";
const confirmAction = useConfirm();
const key = useRoute().path.split("/").pop(),
  config = management[key],
  data = ref(null),
  search = ref(""),
  filter = ref(""),
  loading = ref(true),
  error = ref(""),
  busy = ref(false),
  dialog = ref(null),
  form = ref({}),
  mapShelves = ref([]),
  imageFile = ref(null),
  formError = ref(""),
  detail = ref(null);
const formBaseline = ref("");
const draftDirty = computed(() => dialog.value && (JSON.stringify(form.value) !== formBaseline.value || imageFile.value));
async function canDiscard() {
  return !busy.value && (!draftDirty.value || await confirmAction("有未保存的修改，确认放弃？", { title: "放弃修改", confirmText: "放弃修改", danger: true }));
}
async function closeDialog() {
  if (await canDiscard()) dialog.value = null;
}
onBeforeRouteLeave(() => !session.user || canDiscard());
const rows = computed(() =>
  (data.value?.[config.key] || [])
    .map((r) => ({ ...r, roleLabel: roles[r.role] }))
    .filter(
      (r) =>
        JSON.stringify(r).toLowerCase().includes(search.value.toLowerCase()) &&
        (!filter.value || String(r.active) === filter.value),
    ),
);
const fields = computed(() =>
  dialog.value?.mode === "stock"
    ? [
        {
          key: "change_quantity",
          label: "调整数量（正数入库，负数出库）",
          type: "number",
        },
        { key: "reason", label: "调整原因", type: "text" },
      ]
    : dialog.value?.mode === "role"
      ? [
          {
            key: "role",
            label: "角色",
            type: "select",
            options: Object.entries(roles),
          },
        ]
      : config.fields?.filter((f) => !dialog.value?.row || !f.createOnly) || [],
);
async function load() {
  loading.value = true;
  error.value = "";
  try {
    data.value = await api(config.endpoint);
    if (key === "products") {
      try {
        const map = await api("/store-map");
        mapShelves.value = map.layout.shelves.map((shelf) => ({
          id: shelf.id,
          label: `${map.layout.floors.find((floor) => floor.id === shelf.floor_id)?.name || "1楼"} · ${shelf.zone} · ${shelf.name}`,
        }));
      } catch {
        mapShelves.value = [];
      }
    }
  } catch (e) {
    error.value = e.message;
  } finally {
    loading.value = false;
  }
}
async function edit(mode, row = null) {
  if (busy.value || (dialog.value && !await canDiscard())) return;
  formError.value = "";
  dialog.value = { mode, row };
  form.value = {};
  imageFile.value = null;
  for (const f of (config.fields || []).filter((f) => !row || !f.createOnly))
    form.value[f.key] =
      row?.[f.key] ??
      (f.type === "number" ? f.min || 0 : f.options?.[0]?.[0] || "");
  if (mode === "role") form.value = { role: row.role };
  if (mode === "stock") form.value = { change_quantity: 1, reason: "门店补货" };
  formBaseline.value = JSON.stringify(form.value);
}
function chooseImage(event) {
  if (busy.value) return;
  const file = event.target.files?.[0] || null;
  if (file && (!file.type.match(/^image\/(jpeg|png|webp)$/) || file.size > 3 * 1024 * 1024)) {
    formError.value = "请选择不超过 3 MB 的 JPG、PNG 或 WebP 图片";
    event.target.value = "";
    imageFile.value = null;
    return;
  }
  formError.value = "";
  imageFile.value = file;
}
async function uploadProductImage(productId, file) {
  const body = new FormData();
  body.append("file", file);
  return api(`/admin/products/${productId}/image`, { method: "POST", body });
}
async function save() {
  if (busy.value || !dialog.value) return;
  const submitted = { ...form.value };
  const submittedImage = imageFile.value;
  busy.value = true;
  formError.value = "";
  try {
    const { mode, row } = dialog.value;
    let path = config.endpoint,
      method = row ? "PUT" : "POST",
      body = submitted;
    if (mode === "stock") {
      if (!body.change_quantity) throw new Error("调整数量不能为0");
      path =
        key === "gifts"
          ? `/admin/gifts/${row.id}/stock`
          : `/admin/inventory/${row.id}/adjust`;
      method = "POST";
    } else if (mode === "role") path = `/admin/users/${row.id}/role`;
    else if (row) path += `/${row.id}`;
    if(key==='knowledge'&&row)body={...body,expected_revision:row.revision};
    if (key === "users" && mode !== "role" && !body.phone) body.phone = null;
    const result = await api(path, { method, body });
    if (key === "products" && submittedImage) {
      dialog.value.row = result.product;
      delete form.value.stock_quantity;
      await uploadProductImage(result.product.id, submittedImage);
    }
    dialog.value = null;
    await load();
  } catch (e) {
    formError.value = e.message;
  } finally {
    busy.value = false;
  }
}
async function toggle(row) {
  if (
    !await confirmAction(
      `确认${row.active ? "停用" : "启用"}「${row.name || row.nickname}」？`,
      { title: row.active ? "停用确认" : "启用确认", confirmText: row.active ? "确认停用" : "确认启用", danger: !!row.active },
    )
  )
    return;
  busy.value = true;
  const action =
    key === "users"
      ? row.active
        ? "deactivate"
        : "activate"
      : row.active
        ? "disable"
        : "enable";
  const result = await act(() =>
    post(`${config.endpoint}/${row.id}/${action}`),
  );
  if (result) await load();
  busy.value = false;
}
async function remove(row) {
  if (!await confirmAction(`确认删除资料「${row.title}」？`, { title: "删除资料", confirmText: "确认删除", danger: true })) return;
  busy.value = true;
  const result = await act(() =>
    api(`${config.endpoint}/${row.id}`, { method: "DELETE",body:{expected_revision:row.revision} }),
  );
  if (result) await load();
  busy.value = false;
}
async function showUser(row) {
  const result = await act(() => api(`/admin/users/${row.id}`), "");
  if (result) detail.value = result;
}
onMounted(load);
</script>
<template>
  <p v-if="config.hint" class="hint">{{ config.hint }}</p>
  <div v-if="data?.summary" class="metrics">
    <article>
      <span>账号总数</span><strong>{{ data.summary.user_count }}</strong>
    </article>
    <article>
      <span>活跃会员</span><strong>{{ data.summary.member_count }}</strong>
    </article>
    <article>
      <span>累计持有积分</span><strong>{{ data.summary.points_total }}</strong>
    </article>
  </div>
  <div class="toolbar">
    <input
      v-model="search"
      :placeholder="`搜索${config.label}`"
      :aria-label="`搜索${config.label}`"
    /><select
      v-if="['products', 'gifts', 'users'].includes(key)"
      v-model="filter"
      aria-label="状态筛选"
    >
      <option value="">全部状态</option>
      <option value="true">已启用</option>
      <option value="false">已停用</option></select
    ><button @click="load" :disabled="loading">刷新</button
    ><RouterLink v-if="key === 'inventory'" to="/manage/logs" class="secondary"
      >库存流水 →</RouterLink
    ><RouterLink v-if="key === 'logs'" to="/manage/inventory" class="secondary"
      >← 库存管理</RouterLink
    ><RouterLink v-if="key === 'knowledge'" to="/manage/rag" class="secondary"
      >检索演示 →</RouterLink
    ><button v-if="config.fields" class="primary" @click="edit('edit')">
      ＋ 新增{{ config.label }}
    </button>
  </div>
  <p v-if="error" class="error-message">{{ error }}</p>
  <p v-if="loading" class="empty">正在加载…</p>
  <section v-else class="panel">
    <DataTable :rows="rows" :columns="config.columns"
      ><template v-if="!['logs', 'members'].includes(key)" #actions="{ row }"
        ><button
          v-if="config.fields && key !== 'users'"
          @click="edit('edit', row)"
        >
          编辑</button
        ><button
          v-if="['inventory', 'gifts'].includes(key)"
          @click="edit('stock', row)"
        >
          调整库存</button
        ><button v-if="key === 'users'" @click="showUser(row)">详情</button
        ><button
          v-if="key === 'users'"
          :disabled="row.id === session.user.id"
          @click="edit('role', row)"
        >
          修改角色</button
        ><button
          v-if="['users', 'products', 'gifts'].includes(key)"
          :disabled="busy || (key === 'users' && row.id === session.user.id)"
          @click="toggle(row)"
        >
          {{ row.active ? "停用" : "启用" }}</button
        ><button
          v-if="key === 'knowledge'"
          :disabled="busy"
          class="danger-text"
          @click="remove(row)"
        >
          删除
        </button></template
      ></DataTable
    >
  </section>
  <div
    v-if="dialog"
    class="modal-backdrop"
    @click.self="closeDialog"
  >
    <section
      class="modal"
      role="dialog"
      aria-modal="true"
      aria-labelledby="edit-title"
    >
      <div class="section-heading">
        <h2 id="edit-title">
          {{
            dialog.mode === "stock"
              ? "调整库存"
              : dialog.mode === "role"
                ? "修改角色"
                : dialog.row
                  ? "编辑" + config.label
                  : "新增" + config.label
          }}
        </h2>
        <button :disabled="busy" @click="closeDialog" aria-label="关闭">
          ×
        </button>
      </div>
      <form @submit.prevent="save" class="form-grid">
        <label
          v-for="f in fields"
          :key="f.key"
          :class="{ wide: f.type === 'textarea' }"
          >{{ f.label
          }}<textarea :disabled="busy"
            v-if="f.type === 'textarea'"
            v-model="form[f.key]"
            :rows="f.key === 'content' ? 10 : 3"
            :required="key === 'knowledge'" /><select :disabled="busy"
            v-else-if="f.type === 'select'"
            v-model="form[f.key]"
          >
            <option
              v-for="[value, label] in f.options"
              :key="value"
              :value="value"
            >
              {{ label }}
            </option></select
          ><select :disabled="busy" v-else-if="f.type === 'shelf'" v-model="form[f.key]">
            <option value="">待上架（暂不关联货架）</option>
            <option v-for="shelf in mapShelves" :key="shelf.id" :value="shelf.id">{{ shelf.label }}</option>
          </select><input :disabled="busy"
            v-else-if="f.type === 'number'"
            v-model.number="form[f.key]"
            type="number"
            step="1"
            :min="f.min"
            required /><input :disabled="busy"
            v-else
            v-model="form[f.key]"
            :type="f.type"
            :minlength="f.minlength"
            :required="
              [
                'username',
                'nickname',
                'password',
                'name',
                'sku',
                'gift_code',
                'title',
                'source',
              ].includes(f.key)
            "
        /></label>
        <label v-if="key === 'products' && dialog.mode === 'edit'" class="wide">商品图片（可选）
          <input :disabled="busy" type="file" accept="image/jpeg,image/png,image/webp" @change="chooseImage" />
          <small>不上传时显示默认商品图片；支持 JPG、PNG、WebP，最大 3 MB。</small>
        </label>
        <p v-if="formError" role="alert" class="error-message wide">
          {{ formError }}
        </p>
        <div class="modal-actions wide">
          <button type="button" :disabled="busy" @click="closeDialog">
            取消</button
          ><button class="primary" :disabled="busy">
            {{ busy ? "保存中…" : "保存" }}
          </button>
        </div>
      </form>
    </section>
  </div>
  <div v-if="detail" class="modal-backdrop">
    <section
      class="modal"
      role="dialog"
      aria-modal="true"
      aria-label="账号详情"
    >
      <div class="section-heading">
        <h2>{{ detail.user.nickname }} · {{ roles[detail.user.role] }}</h2>
        <button @click="detail = null" aria-label="关闭">×</button>
      </div>
      <p>
        账号：{{ detail.user.username }} · 手机：{{
          detail.user.phone || "未填写"
        }}
        · 积分：{{ detail.user.points }}
      </p>
      <h3>最近订单</h3>
      <DataTable
        :rows="detail.orders"
        :columns="[
          { key: 'order_number', label: '订单' },
          { key: 'total_cents', label: '金额', money: true },
        ]"
        ><template #actions="{ row }"
          ><RouterLink :to="`/manage/orders/${row.order_number}`"
            >订单详情</RouterLink
          ></template
        ></DataTable
      >
      <h3>积分流水</h3>
      <DataTable
        :rows="detail.points_ledger"
        :columns="[
          { key: 'reason', label: '说明' },
          { key: 'change_points', label: '积分变动' },
        ]"
      />
    </section>
  </div>
</template>
