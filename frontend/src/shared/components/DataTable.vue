<script setup>
import { money } from "@/shared/api";
import { fallbackImage, productImage, rewardImage } from "@/shared/assets";
defineProps({
  rows: { type: Array, default: () => [] },
  columns: { type: Array, default: () => [] },
  empty: { type: String, default: "暂无记录" },
});
function display(row, col) {
  const v = row[col.key];
  if (col.key === "stock_status")
    return v === "low" ? "库存偏低" : v === "normal" ? "库存充足" : "—";
  return col.money
    ? money(v)
    : typeof v === "boolean"
      ? v
        ? "已启用"
        : "已停用"
      : (v ?? "—");
}
</script>
<template>
  <div class="table-wrap">
    <table>
      <thead>
        <tr>
          <th v-for="col in columns" :key="col.key">{{ col.label }}</th>
          <th v-if="$slots.actions">操作</th>
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="(row, index) in rows"
          :key="row.id || row.order_number || index"
        >
          <td v-for="col in columns" :key="col.key">
            <img
              v-if="col.image"
              class="table-thumbnail"
              :src="col.image === 'reward' ? rewardImage(row.id) : productImage(row)"
              :alt="`${row.name || '商品'}图片`"
              loading="lazy"
              @error="
                $event.target.onerror = null;
                $event.target.src = fallbackImage;
              "
            />
            <template v-else>{{ display(row, col) }}</template>
          </td>
          <td v-if="$slots.actions">
            <div class="row-actions"><slot name="actions" :row="row" /></div>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="columns.length + 1" class="empty">{{ empty }}</td>
        </tr>
      </tbody>
    </table>
  </div>
</template>
