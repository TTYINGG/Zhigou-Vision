<script setup>
import { notice } from "@/shared/api";
</script>
<template>
  <RouterView />
  <div
    v-if="notice.text"
    class="toast"
    :class="{ error: notice.error }"
    role="status"
  >
    {{ notice.text }}
  </div>
</template>
