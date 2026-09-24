<script setup>
import { useConfirm } from "@/shared/confirmation";
import { ref, onMounted } from "vue";
import { api, post, act } from "@/shared/api";
import { rewardImage, fallbackImage } from "@/shared/assets";
import DataTable from "@/shared/components/DataTable.vue";
const confirmAction = useConfirm();
const data = ref(null),
  error = ref(""),
  busy = ref(false);
async function load() {
  try {
    data.value = await api("/member/summary");
    error.value = "";
  } catch (e) {
    error.value = e.message;
  }
}
async function redeem(gift) {
  if (!await confirmAction(`使用 ${gift.points_cost} 积分兑换「${gift.name}」？`, { title: "积分兑换", confirmText: "确认兑换" })) return;
  busy.value = true;
  const result = await act(
    () => post("/member/redeem", { gift_id: gift.id }),
    "兑换成功",
  );
  if (result) await load();
  busy.value = false;
}
onMounted(load);
</script>
<template>
  <p v-if="error" class="error-message">
    {{ error }} <button @click="load">重试</button>
  </p>
  <template v-if="data"
    ><section class="welcome compact">
      <div>
        <p>我的可用积分</p>
        <h2>{{ data.user.points }} <small>积分</small></h2>
        <p>{{ data.points_rule }}</p>
      </div>
    </section>
    <h2>积分商城</h2>
    <div class="shortcut-grid">
      <article v-for="gift in data.gifts" :key="gift.id" class="panel">
        <img
          class="reward-image"
          :src="rewardImage(gift.id)"
          :alt="`${gift.name}图片`"
          loading="lazy"
          @error="
            $event.target.onerror = null;
            $event.target.src = fallbackImage;
          "
        />
        <h3>{{ gift.name }}</h3>
        <p class="muted">{{ gift.description }}</p>
        <p>{{ gift.points_cost }} 积分 · 剩余 {{ gift.stock_quantity }} 件</p>
        <button
          class="primary"
          :disabled="
            busy ||
            data.user.points < gift.points_cost ||
            gift.stock_quantity < 1
          "
          @click="redeem(gift)"
        >
          {{
            gift.stock_quantity < 1
              ? "暂时缺货"
              : data.user.points < gift.points_cost
                ? "积分不足"
                : "立即兑换"
          }}
        </button>
      </article>
    </div>
    <section class="panel">
      <h2>兑换记录</h2>
      <DataTable
        :rows="data.redemptions"
        :columns="[
          { key: 'gift_name', label: '礼品' },
          { key: 'points_cost', label: '使用积分' },
          { key: 'created_at', label: '兑换时间' },
        ]"
      />
    </section>
    <section class="panel">
      <h2>积分流水</h2>
      <DataTable
        :rows="data.points_ledger"
        :columns="[
          { key: 'reason', label: '说明' },
          { key: 'change_points', label: '积分变动' },
          { key: 'created_at', label: '时间' },
        ]"
      /></section
  ></template>
</template>
