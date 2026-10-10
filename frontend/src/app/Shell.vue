<script setup>
import { computed, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  ScanLine,
  Home,
  ShoppingBag,
  Sparkles,
  Map,
  ShoppingCart,
  Receipt,
  Gift,
  LayoutDashboard,
  Package,
  Warehouse,
  List,
  ChartColumn,
  Users,
  BookOpen,
  Search,
  Camera,
  Shield,
  UserCog,
  Settings,
  Menu,
} from "lucide-vue-next";
const icons = {
  ScanLine,
  Home,
  ShoppingBag,
  Sparkles,
  Map,
  ShoppingCart,
  Receipt,
  Gift,
  LayoutDashboard,
  Package,
  Warehouse,
  List,
  ChartColumn,
  Users,
  BookOpen,
  Search,
  Camera,
  Shield,
  UserCog,
  Settings,
  Menu,
};
import { session, setSessionUser, post, act } from "@/shared/api";
import { pagesFor, homeFor, roles } from "@/app/navigation";
const route = useRoute(),
  router = useRouter(),
  search = ref(""),
  open = ref(false);
const entries = computed(() => pagesFor(session.user?.role));
const groups = computed(() => [...new Set(entries.value.map((p) => p.group))]);
const results = computed(() =>
  search.value.trim()
    ? entries.value.filter((p) =>
        (p.title + p.group).includes(search.value.trim()),
      )
    : [],
);
async function logout() {
  const result = await act(() => post("/auth/logout"), "已退出登录");
  if (result) {
    setSessionUser(null);
    router.replace("/login");
  }
}
function go(path) {
  search.value = "";
  open.value = false;
  router.push(path);
}
</script>
<template>
  <div class="app-shell">
    <button
      v-if="open"
      class="scrim"
      aria-label="关闭导航"
      @click="open = false"
    ></button>
    <aside class="sidebar" :class="{ open }">
      <RouterLink :to="homeFor(session.user?.role)" class="brand"
        ><span class="brand-icon"><icons.ScanLine :size="25" /></span
        ><span>智购视界<small>SMART RETAIL</small></span></RouterLink
      >
      <div class="workspace-label">{{ roles[session.user?.role] }}工作空间</div>
      <nav aria-label="主导航">
        <section v-for="group in groups" :key="group">
          <div class="nav-label">{{ group }}</div>
          <RouterLink
            v-for="page in entries.filter((p) => p.group === group)"
            :key="page.path"
            :to="page.path"
            @click="open = false"
            :class="{
              selected:
                route.path === page.path || route.meta.parent === page.path,
            }"
            ><component :is="icons[page.icon]" :size="18" />{{
              page.title
            }}</RouterLink
          >
        </section>
      </nav>
      <div class="sidebar-foot">
        <span class="live-dot"></span> 视觉连接购物，数据服务门店
      </div>
    </aside>
    <div class="workspace">
      <header class="topbar">
        <button
          class="icon-button mobile-menu"
          aria-label="打开导航"
          @click="open = true"
        >
          <icons.Menu />
        </button>
        <div class="breadcrumb">
          <RouterLink :to="homeFor(session.user?.role)">工作空间</RouterLink
          ><span>/</span
          ><RouterLink v-if="route.meta.parent" :to="route.meta.parent">{{
            route.meta.parentTitle
          }}</RouterLink
          ><span v-if="route.meta.parent">/</span><b>{{ route.meta.title }}</b>
        </div>
        <div class="page-search">
          <icons.Search :size="17" /><input
            v-model="search"
            aria-label="搜索功能页面"
            placeholder="查找功能…"
            @keydown.esc="search = ''"
          />
          <div v-if="search" class="search-results">
            <button
              v-for="page in results"
              :key="page.path"
              @click="go(page.path)"
            >
              {{ page.title }}<small>{{ page.group }}</small>
            </button>
            <p v-if="!results.length">没有找到相关功能</p>
          </div>
        </div>
        <span class="session-identity" :title="`${session.user?.username} · ${roles[session.user?.role]}`">{{ session.user?.username }} · {{ roles[session.user?.role] }}</span>
        <RouterLink
          to="/account/profile"
          class="avatar"
          :title="session.user?.nickname"
          >{{ session.user?.nickname?.slice(0, 1) || "我" }}</RouterLink
        ><button class="text-button" @click="logout">退出</button>
      </header>
      <main id="main">
        <div class="page-heading">
          <div>
            <p class="eyebrow">{{ route.meta.group || "智购视界" }}</p>
            <h1>{{ route.meta.title }}</h1>
          </div>
          <span class="role-badge">{{ roles[session.user?.role] }}</span>
        </div>
        <RouterView :key="route.path" />
      </main>
      <footer>
        智购视界 · 智能零售服务平台 <span>让每一次购物更简单</span>
      </footer>
    </div>
  </div>
</template>
