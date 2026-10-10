<script setup>
import { useConfirm } from "@/shared/confirmation";
import { ref } from "vue";
import { useRouter } from "vue-router";
import { api, post, session, setSessionUser, act } from "@/shared/api";
import { roles } from "@/app/navigation";
const confirmAction = useConfirm();
const router = useRouter(),
  form = ref({
    nickname: session.user.nickname,
    phone: session.user.phone || "",
  }),
  password = ref({ old_password: "", new_password: "" }),
  busy = ref(false);
async function save() {
  busy.value = true;
  const data = await act(
    () => api("/auth/profile", { method: "PUT", body: form.value }),
    "个人资料已保存",
  );
  if (data) setSessionUser(data.user);
  busy.value = false;
}
async function changePassword() {
  busy.value = true;
  const data = await act(
    () => api("/auth/password", { method: "PUT", body: password.value }),
    "密码已更新，请重新登录",
  );
  if (data) {
    await post("/auth/logout").catch(() => {});
    setSessionUser(null);
    router.replace("/login");
  }
  busy.value = false;
}
async function deactivate() {
  if (!await confirmAction("确认注销当前账号？注销后无法再登录，历史订单将保留。", { title: "注销账号", confirmText: "确认注销", danger: true })) return;
  busy.value = true;
  const data = await act(
    () => api("/auth/account", { method: "DELETE" }),
    "账号已注销",
  );
  if (data) {
    await post("/auth/logout").catch(() => {});
    setSessionUser(null);
    router.replace("/login");
  }
  busy.value = false;
}
</script>
<template>
  <div class="two-columns">
    <section class="panel">
      <h2>个人资料</h2>
      <p class="muted">
        {{ session.user.username }} · {{ roles[session.user.role] }}
      </p>
      <form @submit.prevent="save">
        <label>昵称<input v-model="form.nickname" required /></label
        ><label>手机号<input v-model="form.phone" type="tel" /></label
        ><button class="primary" :disabled="busy">保存资料</button>
      </form>
    </section>
    <section class="panel">
      <h2>修改密码</h2>
      <form @submit.prevent="changePassword">
        <label
          >当前密码<input
            v-model="password.old_password"
            type="password"
            autocomplete="current-password"
            required /></label
        ><label
          >新密码<input
            v-model="password.new_password"
            type="password"
            autocomplete="new-password"
            minlength="6"
            required /></label
        ><button class="primary" :disabled="busy">更新密码</button>
      </form>
    </section>
  </div>
  <section v-if="session.user.role === 'user'" class="panel">
    <h2>账号注销</h2>
    <p class="muted">注销账号将停用登录，并保留历史交易记录。</p>
    <button class="danger-text" :disabled="busy" @click="deactivate">
      注销当前账号
    </button>
  </section>
</template>
