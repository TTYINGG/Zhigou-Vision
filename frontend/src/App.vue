<script setup>
import { notice } from "./api";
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
