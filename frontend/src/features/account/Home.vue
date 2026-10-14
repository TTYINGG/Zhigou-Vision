<script setup>
import { computed, onMounted, ref } from "vue";
import { ArrowUpRight, ShoppingBag, ListChecks } from "lucide-vue-next";
import { api, session, money } from "@/shared/api";
import { pagesFor, homeFor } from "@/app/navigation";
import { useRoute } from "vue-router";
const isAdmin = useRoute().path === "/system/home";
const data = ref(null),
  error = ref(""),
  isUser = computed(() => session.user.role === "user");
const links = computed(() =>
  pagesFor(session.user.role).filter(
    (p) => p.path !== homeFor(session.user.role),
  ),
);
async function load() {
  error.value = "";
  try {
    data.value = await api(
      isUser.value
        ? "/member/summary"
        : isAdmin
          ? "/admin/users?limit=500"
          : "/admin/overview",
    );
  } catch (e) {
    error.value = e.message;
  }
}
onMounted(load);
const metrics = computed(() =>
  isUser.value
    ? [
        ["我的积分", data.value?.user?.points ?? "—", "支付订单后积累积分"],
        ["可兑换礼品", data.value?.gifts?.length ?? "—", "好物与积分相遇"],
        [
          "兑换记录",
          data.value?.redemptions?.length ?? "—",
          "查看你的积分收获",
        ],
      ]
    : isAdmin
      ? [
          ["账号总数", data.value?.users?.length ?? "—", "本店用户与工作人员"],
          [
            "商家账号",
            data.value?.users?.filter((u) => u.role === "merchant").length ??
              "—",
            "门店经营人员",
          ],
          [
            "停用账号",
            data.value?.users?.filter((u) => !u.active).length ?? "—",
            "统一管理账号状态",
          ],
        ]
      : [
          [
            "今日销售额",
            money(data.value?.overview?.sales_cents),
            "今日已支付订单",
          ],
          [
            "今日订单",
            data.value?.overview?.order_count ?? "—",
            "门店交易动态",
          ],
          [
            "库存预警",
            data.value?.overview?.low_stock_count ?? "—",
            "及时补充畅销商品",
          ],
        ],
);
</script>
<template>
  <section class="welcome">
    <div>
      <p class="eyebrow">
        {{
          isUser
            ? "YOUR SMART SHOPPING"
            : isAdmin
              ? "YOUR ACCESS CONTROL CENTER"
              : "YOUR STORE, AT A GLANCE"
        }}
      </p>
      <h2>{{ session.user.nickname }}，欢迎回来</h2>
      <p>
        {{
          isUser
            ? "发现需要的好物，从这里开始。"
            : isAdmin
              ? "统一管理账号、角色与门店访问权限。"
              : "关注经营变化，让门店的每一步都有据可循。"
        }}
      </p>
      <RouterLink
        :to="
          isUser
            ? '/shop/catalog'
            : isAdmin
              ? '/system/users'
              : '/manage/orders'
        "
        class="primary"
        >{{ isUser ? "开始选购" : isAdmin ? "管理账号与角色" : "查看销售订单"
        }}<ArrowUpRight :size="18"
      /></RouterLink>
    </div>
    <div class="welcome-art">
      <ListChecks :size="100" :stroke-width="1" /><ShoppingBag :size="40" />
    </div>
  </section>
  <p v-if="error" class="error-message">
    {{ error }} <button @click="load">重试</button>
  </p>
  <div class="metrics">
    <article v-for="m in metrics" :key="m[0]">
      <span>{{ m[0] }}</span
      ><strong>{{ data ? m[1] : "加载中…" }}</strong
      ><small>{{ m[2] }}</small>
    </article>
  </div>
  <section v-if="data?.actions?.length" class="panel">
    <h2>待办提醒</h2>
    <RouterLink
      v-for="item in data.actions"
      :key="item.key"
      :to="'/manage/' + item.target"
      class="action-item"
      ><span
        ><b>{{ item.title }}</b
        ><small>{{ item.detail }}</small></span
      ><ArrowUpRight :size="18"
    /></RouterLink>
  </section>
  <section>
    <div class="section-heading">
      <h2>全部功能</h2>
      <span class="muted">常用入口，一目了然</span>
    </div>
    <div class="shortcut-grid">
      <RouterLink
        v-for="page in links"
        :key="page.path"
        :to="page.path"
        class="shortcut"
        ><span
          ><small>{{ page.group }}</small
          ><b>{{ page.title }}</b></span
        ><ArrowUpRight :size="20"
      /></RouterLink>
    </div>
  </section>
</template>
