<script setup>
import { onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ArrowLeft, ShieldCheck, TriangleAlert, ScanLine } from "lucide-vue-next";
import { confirmation, operationQuery, settleConfirmation } from "@/shared/confirmation";
const route = useRoute(), router = useRouter(), heading = ref(null);
onMounted(() => heading.value?.focus());
function cancel() {
  if (confirmation.value) return settleConfirmation(false);
  const query = { ...route.query };
  delete query[operationQuery];
  router.replace({ path: route.path, query, hash: route.hash });
}
</script>

<template>
  <div class="operation-page" @keydown.esc.prevent="cancel">
    <header class="operation-brand"><ScanLine :size="26" /><strong>智购视界</strong><span>操作中心</span></header>
    <main class="operation-content" aria-labelledby="operation-title">
      <button class="operation-back" :disabled="confirmation?.returning" @click="cancel"><ArrowLeft :size="17" />返回上一页</button>
      <section class="operation-card">
        <div class="operation-icon" :class="{ danger: confirmation?.danger }">
          <component :is="confirmation?.danger ? TriangleAlert : ShieldCheck" :size="30" aria-hidden="true" />
        </div>
        <p class="operation-eyebrow">{{ confirmation ? '请核对本次操作' : '操作已失效' }}</p>
        <h1 id="operation-title" ref="heading" tabindex="-1">{{ confirmation?.title || '请返回原页面重新发起操作' }}</h1>
        <p class="operation-message">{{ confirmation?.message || '页面已刷新或这项操作已经结束，没有执行任何操作。' }}</p>
        <dl v-if="confirmation?.details?.length" class="operation-details">
          <div v-for="item in confirmation.details" :key="item.label"><dt>{{ item.label }}</dt><dd>{{ item.value }}</dd></div>
        </dl>
        <p v-if="confirmation" class="operation-note">{{ confirmation.danger ? '请确认操作内容，提交后可能无法撤销。' : '点击确认后执行操作；返回或取消不会提交。' }}</p>
        <div class="operation-actions">
          <button :disabled="confirmation?.returning" @click="cancel">{{ confirmation?.cancelText || '返回原页面' }}</button>
          <button v-if="confirmation" class="primary" :class="{ 'operation-danger': confirmation.danger }" :disabled="confirmation.returning" @click="settleConfirmation(true)">{{ confirmation.returning ? '正在返回…' : confirmation.confirmText }}</button>
        </div>
      </section>
      <p class="operation-footer">智购视界 · {{ route.meta.title || '操作确认' }}</p>
    </main>
  </div>
</template>

<style scoped>
.operation-page { min-height: 100dvh; background: #f5f7f4; color: #243b31; }
.operation-brand { height: 76px; display: flex; gap: 12px; align-items: center; padding: 0 max(24px, calc((100vw - 1100px) / 2)); border-bottom: 1px solid var(--border); background: #fff; color: var(--green); }
.operation-brand strong { font-size: 19px; white-space: nowrap; }
.operation-brand span { color: var(--muted); border-left: 1px solid var(--border); padding-left: 16px; }
.operation-content { width: min(100% - 40px, 700px); margin: 48px auto 0; padding-bottom: 36px; }
.operation-back { border: 0; padding: 8px 0; background: transparent; margin-bottom: 20px; }
.operation-card { border: 1px solid var(--border); border-radius: 16px; background: #fff; padding: 40px; box-shadow: 0 12px 36px #16302306; }
.operation-icon { display: grid; place-items: center; width: 62px; height: 62px; border-radius: 16px; background: #edf3ed; color: var(--green); }
.operation-icon.danger { background: #fbefec; color: #b04d40; }
.operation-eyebrow { margin: 28px 0 8px; color: var(--muted); font-size: 13px; }
.operation-card h1 { margin: 0 0 16px; font-size: 28px; line-height: 1.4; outline: none; }
.operation-message { white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.9; color: #536a5c; }
.operation-details { margin: 24px 0; padding: 12px 20px; border-radius: 10px; background: #f5f7f4; }
.operation-details div { display: flex; justify-content: space-between; gap: 24px; padding: 8px 0; }
.operation-details dt { color: var(--muted); }
.operation-details dd { margin: 0; text-align: right; overflow-wrap: anywhere; }
.operation-note { margin: 28px 0; color: var(--muted); font-size: 13px; }
.operation-actions { display: flex; justify-content: flex-end; gap: 12px; padding-top: 24px; border-top: 1px solid var(--border); }
.operation-actions button { min-width: 112px; white-space: normal; }
.operation-danger { background: #b04d40; border-color: #b04d40; }
.operation-danger:hover { background: #923d32; border-color: #923d32; }
.operation-footer { text-align: center; margin-top: 24px; color: var(--muted); font-size: 12px; }
button:focus-visible { outline: 2px solid #86ad97; outline-offset: 3px; }
@media (max-width: 600px) { .operation-content { margin-top: 24px; } .operation-card { padding: 24px; } .operation-card h1 { font-size: 24px; } .operation-actions button { flex: 1; min-width: 0; } }
</style>
