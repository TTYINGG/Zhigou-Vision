<script setup>
import { ref, computed } from 'vue';
import { taskCore } from '@/shared/shopping-task';
import TaskAssistant from '@/features/commerce/TaskAssistant.vue';
const state=ref(null),experiment=ref('F'),records=ref([]),started=ref(false);
function publicEvidence(value){
  if(Array.isArray(value))return value.map(publicEvidence);
  if(value&&typeof value==='object')return Object.fromEntries(Object.entries(value).filter(([key])=>!/(token|session|password|credential|authorization)/i.test(key)).map(([key,item])=>[key,publicEvidence(item)]));
  return value;
}
function evidence(value){return publicEvidence({api_version:taskCore.VERSION,
  input_snapshot:value.task?{purpose:value.task.purpose,requirements:value.task.requirements,budget_cents:value.task.budget_cents,excluded_product_ids:value.task.excluded_product_ids}:null,
  task_revision:value.task?.task_revision,cart_revision:value.task?.cart_revision,catalog_fingerprint:value.catalog?.catalog_fingerprint,
  layout_revision:value.layoutRevision,navigation_revision:value.catalog?.navigation_revision,
  plans:value.plans,events:value.events,activities:value.task?.activities,route:value.route,reconciliation:value.reconciliation,allocation_snapshot:value.result?.allocation_snapshot});}
const technical=computed(()=>state.value?evidence(state.value):{});
function record(value){state.value=value;if(started.value)records.value.push({at:new Date().toISOString(),time_source:'客户端观察时间；不作为硬件延迟测量',condition:experiment.value,
  evidence:evidence(value),task_status:value.task?.status,task_revision:value.task?.task_revision,cart_revision:value.task?.cart_revision,pending_events:value.events.filter(e=>e.status==='pending').length,
  round_mode:value.round?.mode||null,input_sources:[...new Set(value.events.map(e=>e.source))],map_is_demo:value.layout?.is_demo,solver_statuses:value.plans.map(p=>p.solver_status)});}
function exportRecords(){const blob=new Blob([JSON.stringify({source:'客户端操作观察记录，效果指标仍需真实实验',condition:experiment.value,records:records.value},null,2)],{type:'application/json'}),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download='shopping-task-observation.json';a.click();URL.revokeObjectURL(url);}
</script>
<template><section class="panel"><h2>竞赛演示与对照采集</h2><p>修改当前人数、预算、需求或库存后重新求解。演示支付、演示地图与模拟事件必须分别说明。</p><div class="toolbar"><RouterLink to="/shop/guide">B0 现有导购基线</RouterLink><RouterLink to="/shop/catalog">B0 原目录与购物车</RouterLink><label>实验条件<select v-model="experiment" :disabled="started"><option value="F">F 完整流程</option><option value="B2">B2 全手动 SKU 核验</option><option value="B3">B3 原取货顺序（同组合与起点）</option></select></label><button @click="records=[];started=true" :disabled="started">开始观察记录</button><button @click="started=false" :disabled="!started">结束记录</button><button @click="exportRecords" :disabled="!records.length">导出原始观察记录</button></div><p class="hint">B2 使用下面的“全手动轮次”；B3 按原货架顺序实际行走并另记距离。记录本身不计算准确率、节省时间或路线收益，正式实验需标注实物真值和计时条件。</p><details><summary>展开技术细节（仅演示端）</summary><pre>{{JSON.stringify(technical,null,2)}}</pre></details></section><TaskAssistant @state="record" /></template>
<style scoped>.toolbar{flex-wrap:wrap}pre{max-height:500px;overflow:auto;font-size:12px;white-space:pre-wrap;word-break:break-word}</style>
