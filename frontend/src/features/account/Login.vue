<script setup>
import { ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  ScanLine,
  ArrowRight,
  ShieldCheck,
  ShoppingBag,
  Store,
} from "lucide-vue-next";
import { post, restoreSession, session } from "@/shared/api";
import { safeNext } from "@/app/navigation";
import { keepsSessionOnReload } from "@/shared/browser-session";
const route = useRoute(),
  router = useRouter(),
  register = ref(false),
  busy = ref(false),
  error = ref("");
const form = ref({ identifier: "", password: "", nickname: "", phone: "" });
async function submit() {
  busy.value = true;
  error.value = "";
  try {
    if (register.value)
      await post("/auth/register", {
        username: form.value.identifier,
        nickname: form.value.nickname,
        password: form.value.password,
        phone: form.value.phone || null,
      });
    await post("/auth/login", {
      identifier: form.value.identifier,
      password: form.value.password,
      browser_session: true,
    });
    await restoreSession();
    await router.replace(safeNext(route.query.next, session.user.role));
  } catch (e) {
    error.value = e.message;
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <div class="login-page">
    <section class="login-story">
      <div class="brand">
        <ScanLine :size="34" /><span>智购视界<small>SMART RETAIL</small></span>
      </div>
      <div>
        <p class="eyebrow">连接购物与经营</p>
        <h1>看见所需，<br />让购物更简单。</h1>
        <p>从智能识别到门店运营，<br />一个入口，连接每一种角色。</p>
        <div class="login-orbit">
          <ShoppingBag :size="68" /><span>识别 · 导购 · 结算</span>
        </div>
      </div>
      <small>SMART VISION. BETTER SHOPPING.</small>
    </section>
    <section class="login-form">
      <div class="login-box">
        <span class="role-badge">欢迎来到智购视界</span>
        <h2>{{ register ? "创建购物账号" : "登录你的工作空间" }}</h2>
        <p class="muted">每个标签页可独立登录不同账号。{{ keepsSessionOnReload ? '刷新后保持登录。' : '当前环境刷新后需重新登录；使用 localhost 或 HTTPS 可保持登录。' }}</p>
        <form @submit.prevent="submit">
          <label
            >账号或手机号<input
              v-model="form.identifier"
              autocomplete="username"
              required
              placeholder="请输入账号或手机号" /></label
          ><label v-if="register"
            >昵称<input
              v-model="form.nickname"
              required
              maxlength="40"
              placeholder="怎么称呼你" /></label
          ><label
            >密码<input
              v-model="form.password"
              type="password"
              :autocomplete="register ? 'new-password' : 'current-password'"
              required
              :minlength="register ? 6 : 1"
              placeholder="请输入密码"
          /></label>
          <p v-if="error" role="alert" class="error-message">{{ error }}</p>
          <button class="primary full" :disabled="busy">
            {{ busy ? "正在处理…" : register ? "注册并登录" : "登录"
            }}<ArrowRight :size="18" />
          </button>
        </form>
        <button
          class="text-button"
          @click="
            register = !register;
            error = '';
          "
        >
          {{ register ? "已有账号？返回登录" : "还没有账号？注册普通用户" }}
        </button>
        <div class="role-explain">
          <span><ShoppingBag :size="16" />用户 · 智能购物</span
          ><span><Store :size="16" />商家 · 门店经营</span
          ><span><ShieldCheck :size="16" />管理员 · 账号权限</span>
        </div>
        <p class="muted small">
          商家和管理员账号由管理员分配，注册入口仅创建普通用户。
        </p>
      </div>
    </section>
  </div>
</template>
