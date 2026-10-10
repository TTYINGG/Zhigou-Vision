<script setup>
import { computed, onMounted, onUnmounted, ref } from "vue";
import { Plus, Search } from "lucide-vue-next";
import { api, post, notify, money, getSessionContext } from "@/shared/api";
import { createPageWork } from "@/shared/page-work";
const work=createPageWork(getSessionContext);
import { productImage, fallbackImage } from "@/shared/assets";
const products = ref([]),
  search = ref(""),
  category = ref(""),
  loading = ref(true),
  error = ref(""),
  busy = ref(null);
const categories = computed(() => [
  ...new Set(products.value.map((p) => p.category).filter(Boolean)),
]);
const filtered = computed(() =>
  products.value.filter(
    (p) =>
      (!category.value || p.category === category.value) &&
      `${p.name}${p.description}`.includes(search.value),
  ),
);
async function load() {
  const ticket=work.capture();
  loading.value = true;
  error.value = "";
  try {
    await work.read('products',()=>api('/products'), data=>{products.value=data.products;});
  } catch (e) {
    if(work.current(ticket))error.value = e.message;
  } finally {
    if(work.current(ticket))loading.value = false;
  }
}
async function add(p) {
  if(busy.value!==null)return;
  const ticket=work.capture();
  busy.value = p.id;
  try { await work.write('add',()=>post(`/cart/items/${p.id}/add`),()=>notify('已加入购物车')); }
  catch(e) { if(work.current(ticket))notify(e.message,true); }
  finally { if(work.current(ticket))busy.value = null; }
}
onMounted(load);
onUnmounted(()=>work.dispose());
</script>
<template>
  <div class="toolbar">
    <div class="search-input">
      <Search :size="18" /><input
        v-model="search"
        placeholder="搜索商品名称或描述"
        aria-label="搜索商品"
      />
    </div>
    <select v-model="category" aria-label="商品分类">
      <option value="">全部分类</option>
      <option v-for="c in categories" :key="c">{{ c }}</option></select
    ><RouterLink to="/shop/cart" class="primary">前往购物车 →</RouterLink>
  </div>
  <p v-if="loading" class="empty">正在加载商品…</p>
  <p v-else-if="error" class="error-message">
    {{ error }} <button @click="load">重试</button>
  </p>
  <div v-else class="product-grid">
    <article v-for="p in filtered" :key="p.id" class="product-card">
      <div class="product-image">
        <img
          :src="productImage(p)"
          :alt="p.name"
          loading="lazy"
          @error="
            $event.target.onerror = null;
            $event.target.src = fallbackImage;
          "
        /><span>{{ p.category || "精选商品" }}</span>
      </div>
      <div class="product-body">
        <h3>{{ p.name }}</h3>
        <p>{{ p.description || "门店精选，随心选购" }}</p>
        <RouterLink
          :to="{ path: '/shop/map', query: { q: p.name } }"
          class="location"
          >{{
            p.zone && p.shelf ? `${p.zone} · ${p.shelf}` : "查看商品位置"
          }}
          ↗</RouterLink
        >
        <div class="product-bottom">
          <b>{{ money(p.price_cents) }}</b
          ><button :disabled="busy !== null" class="primary" @click="add(p)">
            <Plus :size="16" />{{ busy === p.id ? "加入中" : "加购" }}
          </button>
        </div>
      </div>
    </article>
    <p v-if="!filtered.length" class="empty">没有匹配商品，试试其他关键词。</p>
  </div>
</template>
