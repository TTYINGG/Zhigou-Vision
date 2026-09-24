<script setup>
import { homeFor } from "@/app/navigation";
import { session } from "@/shared/api";
</script>
<template>
  <section class="panel empty">
    <h2>这个页面不存在</h2>
    <p>请通过左侧导航或顶部功能搜索找到需要的页面。</p>
    <RouterLink :to="homeFor(session.user?.role)" class="primary"
      >返回首页</RouterLink
    >
  </section>
</template>
