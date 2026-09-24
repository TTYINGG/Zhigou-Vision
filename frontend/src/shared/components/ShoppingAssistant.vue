<script setup>
import { useConfirm } from "@/shared/confirmation";
import { ref } from "vue";
import { useRouter } from "vue-router";
import { post, act } from "@/shared/api";
const confirmAction = useConfirm();
const emit = defineEmits(["changed"]),
  text = ref(""),
  reply = ref(""),
  busy = ref(false),
  router = useRouter();
async function ask() {
  busy.value = true;
  let result = await act(
    () => post("/voice/command", { text: text.value }),
    "",
  );
  if (result?.confirmation_required) {
    const confirmed = await confirmAction(result.text, { title: "购物助手 · 操作确认" });
    result = await act(
      () =>
        post("/voice/command", {
          text: text.value,
          confirmation_token: result.confirmation_token,
          confirmed,
        }),
      "",
    );
  }
  if (result) {
    reply.value = result.text;
    emit("changed");
    if (result.payment_required && result.order)
      router.push(`/shop/orders/${result.order.order_number}`);
  }
  busy.value = false;
}
</script>
<template>
  <section class="panel">
    <h2>购物助手</h2>
    <p class="muted">
      查询购物车、订单和商品价格；涉及清空或结算时会请你确认。
    </p>
    <form @submit.prevent="ask" class="toolbar">
      <input
        v-model="text"
        required
        maxlength="500"
        aria-label="购物助手问题"
        placeholder="例如：购物车里有什么？一共多少钱？"
      /><button class="primary" :disabled="busy">
        {{ busy ? "处理中…" : "发送" }}
      </button>
    </form>
    <p v-if="reply" class="prose" role="status">{{ reply }}</p>
  </section>
</template>
