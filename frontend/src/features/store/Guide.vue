<script setup>
import { ref } from "vue";
import { useRouter, useRoute } from "vue-router";
import { post, act, money } from "@/shared/api";
import DataTable from "@/shared/components/DataTable.vue";
const router=useRouter();
async function draft(){busy.value=true;try{const r=await act(()=>post("/shopping/task-drafts",{purpose:query.value}), "");if(r?.proposal)router.push({path:"/shop/task-draft",query:{id:r.proposal.id}});}finally{busy.value=false;}}
const route = useRoute(),
  merchant = route.path.endsWith("/assistant"),
  rag = route.path.endsWith("/rag"),
  query = ref(""),
  result = ref(null),
  plain = ref(null),
  busy = ref(false);
async function ask() {
  busy.value = true;
  result.value = null;
  plain.value = null;
  result.value = await act(
    () =>
      post(
        merchant ? "/admin/ai/query" : "/shopping/plan",
        merchant
          ? { text: query.value }
          : { purpose: query.value, use_knowledge: true },
      ),
    "",
  );
  if (rag && result.value)
    plain.value = await act(
      () =>
        post("/shopping/plan", { purpose: query.value, use_knowledge: false }),
      "",
    );
  busy.value = false;
}
async function add(item) {
  await act(() => post(`/cart/items/${item.id}/add`), "已加入购物车");
}
</script>
<template>
  <section class="panel">
    <h2>
      {{
        merchant
          ? "用经营数据回答你的问题"
          : rag
            ? "对比知识库检索前后的导购结果"
            : "告诉我，今天想买些什么？"
      }}
    </h2>
    <p class="muted">
      {{
        merchant
          ? "查询销售、库存、会员和设备情况。"
          : "例如：周末野餐需要准备哪些东西？推荐结果会附上商品位置。"
      }}
    </p>
    <form @submit.prevent="ask">
      <label class="sr-only" for="guide-query">输入问题</label
      ><textarea
        id="guide-query"
        v-model="query"
        rows="3"
        required
        maxlength="500"
        :placeholder="
          merchant
            ? '今天的销售情况怎么样？有哪些商品需要补货？'
            : '我想准备一顿简单的早餐…'
        "
      />
      <div class="toolbar"><button v-if="!merchant && !rag" type="button" :disabled="busy || !query.trim()" @click="draft">转为采购需求</button>
        <button
          v-for="sample in merchant
            ? ['今日经营概况', '哪些商品需要补货']
            : ['番茄炒蛋买什么', '火锅食材', '宿舍没有锅吃什么', '准备早餐', '周末野餐', '宿舍清洁']"
          :key="sample"
          type="button"
          @click="query = sample"
        >
          {{ sample }}</button
        ><button class="primary" :disabled="busy">
          {{ busy ? "正在分析…" : "生成建议 →" }}
        </button>
      </div>
    </form>
  </section>
  <section v-if="result" class="panel">
    <template v-if="merchant"
      ><h2>{{ result.analysis?.headline || "经营建议" }}</h2>
      <p class="prose">{{ result.analysis?.reply }}</p>
      <h3 v-if="result.analysis?.findings?.length">经营情况</h3>
      <ul>
        <li v-for="(finding, i) in result.analysis?.findings" :key="i">
          {{ finding }}
        </li>
      </ul>
      <h3 v-if="result.analysis?.recommendations?.length">行动建议</h3>
      <ul>
        <li v-for="(item, i) in result.analysis?.recommendations" :key="i">
          {{ item }}
        </li>
      </ul>
      <p class="muted">
        {{ result.fallback_reason || "基于当前门店数据生成" }}
      </p></template
    ><template v-else
      ><h2>{{ result.message }}</h2>
      <p class="muted">{{ result.note }}</p>
      <DataTable
        :rows="result.items"
        :columns="[
          { key: 'name', label: '推荐商品' },
          { key: 'reason', label: '推荐理由' },
          { key: 'price_cents', label: '价格', money: true },
          { key: 'shelf', label: '货架' },
        ]"
        ><template #actions="{ row }"
          ><RouterLink
            :to="{
              path: rag ? '/manage/map' : '/shop/map',
              query: { q: row.name },
            }"
            >地图定位</RouterLink
          ><button v-if="!rag" @click="add(row)">加入购物车</button></template
        ></DataTable
      >
      <p>
        预计合计：<b>{{ money(result.total_cents) }}</b>
      </p>
      <details v-if="result.rag?.evidence?.length" :open="rag">
        <summary>查看检索依据（{{ result.rag.evidence.length }} 条）</summary>
        <article
          v-for="(hit, i) in result.rag.evidence"
          :key="i"
          class="evidence"
        >
          <h3>{{ hit.title }}</h3>
          <p>{{ hit.content || hit.text }}</p>
          <small>{{ hit.source }}</small>
        </article>
      </details>
      <section v-if="plain">
        <h3>未使用知识库时的推荐</h3>
        <p>{{ plain.items.map((i) => i.name).join("、") || "没有匹配商品" }}</p>
        <p class="muted">
          生成方式：{{
            result.rag?.generator
          }}；请根据商品和引用资料核对推荐质量。
        </p>
      </section></template
    >
  </section>
</template>
