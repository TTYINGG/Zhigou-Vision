<script setup>
import { notice } from "@/shared/api";
import ConfirmDialog from "@/shared/components/ConfirmDialog.vue";
</script>
<template>
  <RouterView />
  <ConfirmDialog />
  <div
    v-if="notice.text"
    class="toast"
    :class="{ error: notice.error }"
    role="status"
  >
    {{ notice.text }}
  </div>
</template>
