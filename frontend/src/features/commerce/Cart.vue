<script setup>
import { uuid } from "@/shared/uuid";
import { useConfirm } from "@/shared/confirmation";
import { computed, ref, onMounted, onUnmounted } from "vue";
import { useRouter } from "vue-router";
import { api, post, money, notify, browserMediaUrl, getSessionContext } from "@/shared/api";
import { createPageWork } from "@/shared/page-work";
import { productImage, fallbackImage } from "@/shared/assets";
import ShoppingAssistant from "@/shared/components/ShoppingAssistant.vue";
const confirmAction = useConfirm();
const work = createPageWork(getSessionContext);
const state = ref(null),
  error = ref(""),
  busy = ref(false),
  frame = ref(""),
  frameSource = ref(""),
  frameError = ref(false),
  router = useRouter();
let timer,
  alive = true;
const products = ref([]), search = ref(""), productsError = ref(""), productsLoading = ref(true);
const filteredProducts = computed(() => products.value.filter(p =>
  `${p.name} ${p.sku || ""}`.toLowerCase().includes(search.value.trim().toLowerCase())));
async function loadProducts() {
  productsLoading.value = true;
  productsError.value = "";
  const ticket=work.capture();
  try { await work.read('products',()=>api('/products'), data=>{products.value=data.products||[];}); }
  catch (e) { if(work.current(ticket))productsError.value = e.message; }
  finally { if(work.current(ticket))productsLoading.value = false; }
}
function imageError(event) {
  event.target.onerror = null;
  event.target.src = fallbackImage;
}
async function load() {
  const ticket=work.capture();
  try {
    await work.read('cart',()=>Promise.all([
      api("/state"), api("/video/status").catch(() => null),
    ]),([data,video])=>{
      state.value = data;
      error.value = "";
      const ownsDevice = data.device?.cart_binding === "mine";
      const wifi = video?.connected && video?.available
        && !video?.stale && video?.stage === "streaming";
      const usb = data.camera?.available && !data.camera?.stale;
      const nextFrame = ownsDevice && wifi
        ? (frameSource.value === "WiFi 实时画面" && frame.value && !frameError.value
          ? frame.value : browserMediaUrl(`/api/video/stream?t=${Date.now()}`))
        : ownsDevice && usb
          ? browserMediaUrl(`/api/camera/frame?sequence=${data.camera.sequence}&t=${Date.now()}`)
          : "";
      if (frame.value !== nextFrame) frameError.value = false;
      frame.value = nextFrame;
      frameSource.value = ownsDevice && wifi ? "WiFi 实时画面" : ownsDevice && usb ? "USB 备用画面" : "";
    });
  } catch (e) {
    if(work.current(ticket))error.value = e.message;
  }
}
async function change(path, confirmation) {
  const ticket=work.capture();
  if (busy.value) return;
  if (confirmation && !await confirmAction(confirmation, { title: path === "/cart/clear" ? "清空购物车" : "移除商品", confirmText: path === "/cart/clear" ? "确认清空" : "确认移除", danger: true })) return;
  if (busy.value || !work.current(ticket)) return;
  busy.value = true;
  try {
    await work.write('cart-mutation',()=>post(path),async()=>{await load();});
  } catch(e) { if(work.current(ticket))notify(e.message,true); }
  finally { if(work.current(ticket))busy.value = false; }
}
let checkoutToken = null;
async function checkout() {
  const ticket=work.capture();
  if (busy.value) return;
  if (!await confirmAction("确认以当前购物车创建待支付订单？", {
    title: "结算商品", confirmText: "确认结算", presentation: "page",
    details: [
      { label: "商品数量", value: `${state.value?.cart?.item_count || 0} 件` },
      { label: "当前合计", value: money(state.value?.cart?.total_cents) },
      { label: "订单状态", value: "创建后待支付" },
    ],
  })) return;
  if (busy.value || !work.current(ticket)) return;
  busy.value = true;
  try {
  checkoutToken ||= uuid();
  await work.write('cart-mutation',()=>post('/checkout',{checkout_token:checkoutToken}), result=>{
    checkoutToken = null;
    notify('订单已创建');
    router.push(`/shop/orders/${result.order.order_number}`);
  });
  } catch (error) { if (work.current(ticket) && error.code !== "STALE_SESSION") notify(error.message, true); }
  finally { if(work.current(ticket))busy.value = false; }
}
async function poll() {
  await load();
  if (alive) timer = setTimeout(poll, 3000);
}
onMounted(() => { poll(); loadProducts(); });
onUnmounted(() => {
  alive = false;
  work.dispose();
  clearTimeout(timer);
});
</script>
<template>
  <p class="hint"><RouterLink to="/shop/task">智购任务助手：恢复采购目标、核对差异与任务结算 →</RouterLink></p>
  <p v-if="error" class="error-message">{{ error }} <button @click="load">重试</button></p>
  <div class="shopping-workspace">
    <aside class="device-column">
      <section class="panel device-panel">
        <div class="column-heading"><h2>实时画面</h2><span class="muted">{{ frameSource || "等待连接" }}</span></div>
        <div class="preview-box">
          <img v-if="frame && !frameError" class="camera-frame" :src="frame" alt="购物车设备画面" @error="frameError = true" />
          <p v-else class="muted">{{ state?.device?.cart_binding === 'busy' ? '设备正在其他端使用' : '等待设备画面' }}</p>
        </div>
        <p v-if="state?.device?.cart_binding === 'busy'" class="hint">请先在原端释放设备，再连接此购物台。</p>
        <p v-else class="hint">连接后，稳定识别的商品会自动加入中间的购物车。</p>
        <div class="device-actions">
          <button class="primary" :disabled="busy || state?.device?.cart_binding === 'mine'" @click="change('/cart/device/bind')">连接识别购物车</button>
          <button :disabled="busy || state?.device?.cart_binding !== 'mine'" @click="change('/cart/device/release')">释放设备</button>
        </div>
      </section>
      <ShoppingAssistant @changed="load" />
    </aside>

    <section class="panel cart-column">
      <div class="column-heading"><h2>购物车</h2><span class="muted">共 {{ state?.cart?.item_count || 0 }} 件</span></div>
      <div class="cart-items">
        <p v-if="!state && !error" class="empty">正在读取购物车…</p>
        <p v-else-if="!state?.cart?.items?.length" class="empty">购物车还是空的<br />扫描商品，或从右侧列表加购</p>
        <article v-for="row in state?.cart?.items || []" :key="row.product_id" class="cart-item">
          <div class="item-top"><strong>{{ row.name }}</strong><strong>{{ money(row.subtotal_cents) }}</strong></div>
          <div class="item-bottom">
            <span class="muted">{{ money(row.unit_price_cents) }} / 件</span>
            <div class="quantity-actions">
              <button :disabled="busy" :aria-label="`减少${row.name}`" @click="change(`/cart/items/${row.product_id}/decrement`)">－</button>
              <span>{{ row.quantity }}</span>
              <button :disabled="busy" :aria-label="`增加${row.name}`" @click="change(`/cart/items/${row.product_id}/add`)">＋</button>
              <button class="danger-text" :disabled="busy" @click="change(`/cart/items/${row.product_id}/remove`, '确认移除此商品？')">移除</button>
            </div>
          </div>
        </article>
      </div>
      <div class="cart-checkout">
        <div class="item-top"><span>合计</span><strong class="total-price">{{ money(state?.cart?.total_cents) }}</strong></div>
        <button class="primary" :disabled="busy || !state?.cart?.items?.length" @click="checkout">{{ busy ? "处理中…" : "确认结算 →" }}</button>
        <button :disabled="busy || !state?.cart?.items?.length" @click="change('/cart/clear', '确认清空当前购物车？')">清空购物车</button>
      </div>
    </section>

    <section class="panel catalog-column">
      <div class="column-heading"><h2>选购商品</h2><RouterLink to="/shop/catalog">全部商品 ↗</RouterLink></div>
      <input v-model="search" class="catalog-search" placeholder="搜索名称或 SKU" aria-label="搜索可加购商品" />
      <div class="catalog-items">
        <p v-if="productsLoading" class="empty">正在加载商品…</p>
        <p v-else-if="productsError" class="error-message">{{ productsError }} <button @click="loadProducts">重试</button></p>
        <p v-else-if="!filteredProducts.length" class="empty">没有匹配的商品</p>
        <article v-for="product in filteredProducts" :key="product.id" class="quick-product">
          <img :src="productImage(product)" :alt="product.name" loading="lazy" @error="imageError" />
          <div class="quick-product-info"><strong>{{ product.name }}</strong><span>{{ money(product.price_cents) }}</span></div>
          <button class="primary" :disabled="busy" :aria-label="`加购${product.name}`" @click="change(`/cart/items/${product.id}/add`)">＋</button>
        </article>
      </div>
    </section>
  </div>
</template>

<style scoped>
.shopping-workspace { display: grid; grid-template-columns: minmax(220px, .85fr) minmax(320px, 1.25fr) minmax(270px, 1fr); gap: 20px; align-items: start; }
.shopping-workspace > *, .device-column > * { min-width: 0; }
.shopping-workspace .panel { padding: 20px; margin: 0; }
.device-column { display: grid; gap: 20px; }
.column-heading, .item-top, .item-bottom { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.column-heading { margin-bottom: 20px; flex-wrap: wrap; }
.column-heading h2 { margin: 0; font-size: 18px; }
.column-heading span, .column-heading a { font-size: 12px; }
.preview-box { aspect-ratio: 4 / 3; background: #edf1ed; border-radius: 10px; overflow: hidden; display: grid; place-items: center; }
.preview-box .camera-frame { width: 100%; height: 100%; object-fit: contain; border-radius: 0; }
.preview-box p { padding: 16px; text-align: center; }
.device-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.device-actions button { flex: 1; }
.cart-column, .catalog-column { display: flex; flex-direction: column; height: clamp(520px, calc(100dvh - 210px), 820px); }
.cart-items, .catalog-items { min-height: 0; overflow-y: auto; flex: 1; }
.cart-item { padding: 18px 0; border-bottom: 1px solid #e6ebe5; }
.item-top strong { overflow-wrap: anywhere; }
.item-bottom { margin-top: 12px; flex-wrap: wrap; font-size: 13px; }
.quantity-actions { display: flex; gap: 6px; align-items: center; }
.quantity-actions button { padding: 6px 9px; }
.quantity-actions span { min-width: 20px; text-align: center; }
.cart-checkout { display: grid; gap: 10px; padding-top: 20px; border-top: 1px solid #e6ebe5; }
.total-price { font-size: 26px; }
.catalog-search { width: 100%; margin-bottom: 12px; }
.quick-product { display: flex; align-items: center; gap: 10px; padding: 14px 0; border-bottom: 1px solid #e6ebe5; }
.quick-product img { width: 48px; height: 48px; object-fit: contain; border-radius: 8px; background: #f6f8f3; }
.quick-product-info { flex: 1; min-width: 0; display: grid; gap: 5px; font-size: 13px; }
.quick-product-info strong { overflow-wrap: anywhere; }
.quick-product-info span { color: #577565; }
.quick-product button { padding: 7px 10px; }
@media (max-width: 1150px) { .shopping-workspace { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); } .device-column { grid-column: 1 / -1; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); } .preview-box { max-width: 300px; } }
@media (max-width: 650px) { .shopping-workspace, .device-column { grid-template-columns: minmax(0, 1fr); } .device-column { grid-column: auto; } .cart-column, .catalog-column { height: auto; max-height: 650px; } .cart-items, .catalog-items { max-height: 420px; } }
</style>
