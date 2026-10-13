<script setup>
import {ref,computed,onMounted,watch,onUnmounted} from 'vue';
import {useRoute,useRouter} from 'vue-router';
import {api,post,getSessionContext,session} from '@/shared/api';
import {uuid} from '@/shared/uuid';
import {useConfirm} from '@/shared/confirmation';
import '../../../../wxapp/utils/knowledge-task-core.js';
const core=window.KnowledgeTask,route=useRoute(),router=useRouter(),ask=useConfirm();
const proposal=ref(null),form=ref(null),busy=ref(false),error=ref(''),message=ref(''),pending=ref(null),conflict=ref(false);
const history=ref([]),historyCursor=ref(null),historyBusy=ref(false),filter=ref('draft');
const context=getSessionContext();let disposed=false,readGeneration=0,historyGeneration=0;
const current=()=>!disposed&&context===getSessionContext();
const key=()=>core.storageKey(location.origin+':'+session.user?.id,proposal.value?.id||route.query.id);
function persist(){if(current()&&form.value&&proposal.value)sessionStorage.setItem(key(),JSON.stringify({form:form.value,pending:pending.value,revision:proposal.value.revision}));}
watch(form,persist,{deep:true});watch(pending,persist,{deep:true});
async function load(){
 const generation=++readGeneration;busy.value=true;error.value='';message.value='';
 try{
  const path=route.query.id?'/shopping/task-drafts/'+encodeURIComponent(route.query.id):'/shopping/task-drafts/current';
  const r=await api(path);if(!current()||generation!==readGeneration)return;
  const p=route.query.id?core.validateResponse(r):core.validateCurrent(r);proposal.value=p;
  if(!p){form.value=null;pending.value=null;return;}
  let saved;try{saved=JSON.parse(sessionStorage.getItem(key()));}catch{}
  const restored=core.restore(p,saved);form.value=restored.form;pending.value=restored.pending;
  conflict.value=p.stale===true;
 }catch(e){if(current()&&generation===readGeneration)error.value=e.message;}
 finally{if(current()&&generation===readGeneration)busy.value=false;}
}
async function loadHistory(more=false){
 const generation=++historyGeneration;historyBusy.value=true;
 try{const r=core.validateHistory(await api('/shopping/task-drafts?cursor='+(more?historyCursor.value:0)+'&limit=20&status='+filter.value));
  if(!current()||generation!==historyGeneration)return;
  history.value=more?[...history.value,...r.proposals]:r.proposals;historyCursor.value=r.next_cursor;
 }catch(e){if(current()&&generation===historyGeneration)error.value=e.message;}
 finally{if(current()&&generation===historyGeneration)historyBusy.value=false;}
}
const validation=computed(()=>{if(!proposal.value||!form.value)return '正在读取草稿';try{core.body(proposal.value,form.value,'validation');return '';}catch(e){return e.message;}});
async function recompile(id){
 if(busy.value)return;const generation=readGeneration;busy.value=true;error.value='';
 try{
  const old=proposal.value,r=await post('/shopping/task-drafts',{purpose:old.purpose,scenario_id:id||old.scenario?.id,...core.overrides(old)});
  if(!current()||generation!==readGeneration)return;
  const fresh=core.validateResponse(r),recovered=core.mergeForm(fresh,form.value);
  sessionStorage.setItem(core.storageKey(location.origin+':'+session.user?.id,fresh.id),JSON.stringify({form:recovered,pending:null,revision:fresh.revision}));
  await router.replace({path:'/shop/task-draft',query:{id:fresh.id}});
 }catch(e){if(current()&&generation===readGeneration)error.value=e.message;}
 finally{if(current()&&generation===readGeneration)busy.value=false;}
}
async function saveInput(){
 if(busy.value||pending.value)return;const generation=readGeneration;busy.value=true;error.value='';
 try{const body=core.saveBody(proposal.value,form.value),r=await api('/shopping/task-drafts/'+proposal.value.id+'/input',{method:'PATCH',body});
  if(!current()||generation!==readGeneration)return;
  proposal.value=core.validateResponse(r);form.value=core.form(proposal.value);persist();message.value='输入已保存到服务器，另一端可恢复；确认创建前请重新勾选核对。';
 }catch(e){if(current()&&generation===readGeneration)error.value=e.message+'；本地输入仍保留，请重新读取服务器版本后核对。';}
 finally{if(current()&&generation===readGeneration)busy.value=false;}
}
async function submit(){
 if(busy.value)return;const generation=readGeneration;busy.value=true;error.value='';
 try{pending.value=core.pending(proposal.value,form.value,pending.value,uuid);persist();
  const r=await post('/shopping/task-drafts/'+proposal.value.id+'/confirm',pending.value);
  if(!current()||generation!==readGeneration)return;sessionStorage.removeItem(key());await router.push({path:'/shop/task',query:{taskId:r.task.id}});
 }catch(e){if(current()&&generation===readGeneration){error.value=e.message;conflict.value=e.status===409;}}
 finally{if(current()&&generation===readGeneration)busy.value=false;}
}
function unlock(){pending.value=null;conflict.value=false;error.value='';form.value.acknowledged=false;}
async function archive(){
 const generation=readGeneration,p=proposal.value;
 if(!p||busy.value||!await ask('归档此草稿？已确认任务和购物车不受影响。',{title:'归档采购草稿'}))return;
 if(!current()||generation!==readGeneration)return;busy.value=true;
 try{const r=await post('/shopping/task-drafts/'+p.id+'/archive',{expected_revision:p.revision});if(!current()||generation!==readGeneration)return;proposal.value=core.validateResponse(r);pending.value=null;sessionStorage.removeItem(key());await loadHistory();}
 catch(e){if(current()&&generation===readGeneration)error.value=e.message;}
 finally{if(current()&&generation===readGeneration)busy.value=false;}
}
async function remove(){
 const generation=readGeneration,p=proposal.value;
 if(!p||busy.value||!await ask('永久清理已归档且未确认的草稿？',{title:'清理草稿',danger:true}))return;
 if(!current()||generation!==readGeneration)return;busy.value=true;
 try{await api('/shopping/task-drafts/'+p.id,{method:'DELETE'});if(!current()||generation!==readGeneration)return;sessionStorage.removeItem(key());proposal.value=null;form.value=null;await router.replace('/shop/task-draft');await loadHistory();}
 catch(e){if(current()&&generation===readGeneration)error.value=e.message;}
 finally{if(current()&&generation===readGeneration)busy.value=false;}
}
const status=value=>({draft:'待确认',confirmed:'已创建任务',archived:'已归档'}[value]||'状态待核实');
watch(()=>route.query.id,()=>{proposal.value=null;form.value=null;pending.value=null;conflict.value=false;load();});
onMounted(()=>{load();loadHistory();});onUnmounted(()=>{disposed=true;readGeneration++;historyGeneration++;});
</script>
<template>
<section class="panel"><h2>确认这次采购需求</h2><p class="muted">人数仅作背景。单位和数量由你主动确认；保存到服务器后可在另一端恢复。</p>
<p v-if="error" role="alert">{{error}}</p><p v-if="message" role="status">{{message}}</p>
<button @click="load" :disabled="busy">重新读取服务器草稿</button>
<p v-if="!busy&&!proposal">暂无未确认草稿，可从智能导购转为采购需求，或在下方打开服务器历史。</p>
<template v-if="proposal&&form"><h3>{{proposal.purpose}}</h3><p>{{status(proposal.status)}} · 人数背景：{{proposal.people_context||'未提供'}}</p>
<p v-if="proposal.stale" class="error-message">相关资料已更新，请按最新资料重新整理并核对。</p>
<article v-for="e in proposal.evidence" :key="e.id" class="evidence"><b>{{e.title}}</b><p>{{e.text}}</p><small>{{e.source}}</small></article>
<p>场景：{{proposal.scenario?.title||'待选择'}}</p><button v-for="s in proposal.scenario_candidates" :key="s.id" :disabled="busy||proposal.status!=='draft'" @click="recompile(s.id)">按 {{s.title}} 重新整理</button>
<p v-for="w in proposal.warnings" :key="String(w)">{{typeof w==='string'?w:'该资料存在待核对信息'}}</p>
<fieldset :disabled="busy||!!pending||proposal.status!=='draft'"><label>预算（元，可留空）<input v-model="form.budget" inputmode="decimal" aria-label="草稿预算"></label>
<article v-for="r in form.rows" :key="r.key" class="evidence"><h3>{{r.title}}</h3><p>{{r.reason}}</p>
<label v-if="r.state==='optional'"><input type="checkbox" v-model="r.included">主动加入可选需求</label>
<label>已核实需求单位<select v-model="r.binding"><option value="">请选择单位</option><option v-for="b in r.bindings" :key="core.bindingId(b)" :value="core.bindingId(b)">{{b.title}} · {{b.unit_code}}</option></select></label>
<label>数量<input v-model="r.quantity" inputmode="numeric" placeholder="主动填写整数数量"></label>
<p v-if="!r.bindings.length">单位未知，暂不能确认；请商家维护供给规则，或使用商品目录。</p><small>依据：{{r.evidenceText}}</small></article>
<label><input type="checkbox" v-model="form.acknowledged">我已逐项核对数量与需求单位，确认创建采购任务</label></fieldset>
<article v-for="r in proposal.ingredients.filter(i=>!['needed','optional'].includes(i.state))" :key="r.key" class="evidence"><b>{{r.title}}</b><p>{{r.reason}}</p></article>
<p v-if="validation&&!pending" class="muted">{{validation}}</p><p v-if="pending">已保存待提交请求；重试将使用同一确认内容。</p>
<div class="toolbar"><button class="primary" :disabled="busy||(!pending&&!!validation)||proposal.status!=='draft'" @click="submit">{{pending?'重试原确认':'确认创建采购任务'}}</button>
<button :disabled="busy||!!pending||proposal.status!=='draft'" @click="saveInput">保存输入到服务器</button>
<button v-if="pending" :disabled="busy" @click="unlock">保留输入，返回修改</button>
<button v-if="conflict||proposal.stale" :disabled="busy||proposal.status!=='draft'" @click="recompile()">按最新资料重新整理并核对</button>
<button v-if="proposal.status!=='archived'" :disabled="busy||!!pending" @click="archive">归档草稿</button>
<button v-if="proposal.status==='archived'&&!proposal.task_id" :disabled="busy" @click="remove">永久清理未确认草稿</button>
<RouterLink to="/shop/catalog">改用商品目录</RouterLink><RouterLink to="/shop/task">查看已有任务</RouterLink>
<RouterLink v-if="proposal.task_id" :to="{path:'/shop/task',query:{taskId:proposal.task_id}}">打开已确认任务</RouterLink></div></template></section>
<section class="panel"><h2>服务器草稿历史</h2><div class="toolbar"><select v-model="filter" aria-label="草稿历史筛选" @change="loadHistory()"><option value="draft">未确认</option><option value="confirmed">已确认</option><option value="archived">已归档</option><option value="all">全部</option></select><button :disabled="historyBusy" @click="loadHistory()">刷新草稿列表</button></div>
<article v-for="p in history" :key="p.id" class="evidence"><b>{{p.purpose}}</b><p>{{status(p.status)}} · {{p.scenario?.title||'场景待选择'}} · {{p.has_saved_input?'服务器有保存输入':'尚未保存输入'}}</p><RouterLink :to="{path:'/shop/task-draft',query:{id:p.id}}">打开草稿</RouterLink></article><p v-if="!historyBusy&&!history.length">暂无这一状态的草稿。</p><button v-if="historyCursor" :disabled="historyBusy" @click="loadHistory(true)">更多草稿</button></section>
</template>
