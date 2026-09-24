<script setup>
import { computed } from "vue";
import { useRoute } from "vue-router";
import { notice, notify } from "@/shared/api";
import { operationQuery } from "@/shared/confirmation";
import OperationPage from "@/shared/components/OperationPage.vue";
import ConfirmDialog from "@/shared/components/ConfirmDialog.vue";
const route = useRoute();
const operating = computed(() => !!route.query[operationQuery]);
function invalid(event) {
  event.preventDefault();
  const field = event.target;
  const first = field.form?.querySelector('input:invalid, select:invalid, textarea:invalid');
  if (first && first !== field) return;
  const label = field.getAttribute('aria-label') || field.labels?.[0]?.textContent.trim() || '此项';
  const validity = field.validity;
  const message = validity.valueMissing ? '请填写此项'
    : validity.tooShort ? `至少输入 ${field.minLength} 个字符`
    : validity.tooLong ? `最多输入 ${field.maxLength} 个字符`
    : validity.rangeUnderflow ? `不能小于 ${field.min}`
    : validity.rangeOverflow ? `不能大于 ${field.max}`
    : validity.badInput || validity.stepMismatch ? '请输入符合要求的数值'
    : '请检查输入格式';
  notify(`${label}：${message}`, true);
  field.focus();
}
</script>
<template>
  <div v-show="!operating" :inert="operating" @invalid.capture="invalid"><RouterView /></div>
  <OperationPage v-if="operating" />
  <ConfirmDialog />
  <div
    v-if="notice.text && !operating"
    class="toast"
    :class="{ error: notice.error }"
    role="status"
  >
    {{ notice.text }}
  </div>
</template>
