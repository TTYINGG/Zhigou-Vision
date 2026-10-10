<script setup>
import { computed, reactive, ref, onMounted, onUnmounted, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { session, api, post, notify, getSessionContext, browserMediaUrl } from '@/shared/api';
import { taskCore, taskClient, taskRequest, taskStorage } from '@/shared/shopping-task';
import { uuid } from '@/shared/uuid';
import { useConfirm } from '@/shared/confirmation';
import { createPageWork } from '@/shared/page-work';
import { productImage, fallbackImage } from '@/shared/assets';
import PlanMap from '@/shared/components/PlanMap.vue';
import StoreModel from '@/shared/components/StoreModel.vue';
const route=useRoute(),router=useRouter(),ask=useConfirm(),work=createPageWork(getSessionContext);
const emit=defineEmits(['state']);
const s=reactive({}),tab=ref('task'),editing=ref(false),draft=reactive({purpose:'',people:'',budget:'',requirements:[],excluded_product_ids:[]});
const picked=reactive({}),quantities=reactive({}),choices=reactive({}),eventQuantity=reactive({});
const manual=reactive({productId:'',quantity:1,reason:'用户手动确认或修正数量'}),start=reactive({floor_id:'',x:'',z:''});
const floorId=ref(''),selectedShelf=ref(''),selectedLevel=ref(null),frame=ref(''),localError=ref('');
let frameTimer;
const ctrl=taskCore.createController({client:taskClient,request:taskRequest,context:getSessionContext,identity:()=>session.user?.id,
  newId:uuid,storage:taskStorage,changed:value=>{Object.assign(s,value);emit('state',value);}});
Object.assign(s,ctrl.state);
const money=taskCore.money,solverLabel=taskCore.solverLabel,taskLabel=taskCore.taskLabel;
const active=computed(()=>s.task?.status==='active'),pending=computed(()=>s.round?.status==='active'?(s.events||[]).filter(e=>e.status==='pending'):[]);
const blocked=computed(()=>s.busy||s.loading);
const plan=computed(()=>s.plans?.find(p=>p.id===s.task?.accepted_plan_id)||s.task?.plan);
const segments=computed(()=>{try{return taskCore.routeSegments(s.route);}catch(e){return [];}});
const product=id=>s.products?.find(p=>p.id===id);
const quantity=id=>s.cart?.items?.find(p=>p.product_id===id)?.quantity||0;
const names=ids=>(ids||[]).map(id=>product(id)?.name||'商品资料待补充').join('、');
function addRequirement(){draft.requirements.push({key:'',title:'',required_quantity:1,unit_code:'',mandatory:true,accepted_product_ids:[],preferred_product_ids:[],locked_product_id:null});}
function copyDraft(task){Object.assign(draft,{purpose:task.purpose,budget:task.budget_cents===null?'':(task.budget_cents/100).toFixed(2),requirements:JSON.parse(JSON.stringify(task.requirements)),excluded_product_ids:[...task.excluded_product_ids]});}
async function preview(){
  const data=await ctrl.preview({purpose:draft.purpose,people:draft.people===''?null:Number(draft.people)});
  if(data?.draft){copyDraft(data.draft);editing.value=true;}
}
function budget(){if(draft.budget==='')return null;if(!/^\d+(\.\d{1,2})?$/.test(String(draft.budget)))throw new Error('预算最多保留两位小数');const [a,b='']=String(draft.budget).split('.');return Number(a)*100+Number(b.padEnd(2,'0'));}
async function saveDraft(){
  localError.value='';try{
    const body={purpose:draft.purpose.trim(),budget_cents:budget(),requirements:taskCore.requirements(draft.requirements),excluded_product_ids:draft.excluded_product_ids};
    if(!body.purpose)throw new Error('请填写采购目的');
    const data=active.value?await ctrl.edit(body):await ctrl.create(body);
    if(data){editing.value=false;tab.value='plans';await ctrl.refresh(data.task.id);}
  }catch(e){localError.value=e.message;}
}
async function editTask(){copyDraft(s.task);editing.value=true;tab.value='task';}
async function lifecycle(action){const ticket=work.capture();if(!await ask(action==='cancel'?'确认取消任务？购物车商品由你自行处理。':'确认归档此任务？',{title:action==='cancel'?'取消任务':'归档任务',danger:action==='cancel'}))return;if(work.current(ticket))await ctrl.lifecycle(action);}
async function manualConfirm(){
  const id=Number(manual.productId),q=Number(manual.quantity);localError.value='';
  if(!Number.isInteger(id)||id<=0||!Number.isInteger(q)||q<0||q>10000){localError.value='请选择商品，并填写 0 至 10000 的整数销售数量';return;}
  const ticket=work.capture();if(!await ask(`将${product(id)?.name||'所选商品'}购物车数量改为 ${q}？`,{title:'确认人工数量',danger:q===0}))return;
  if(work.current(ticket))await ctrl.cart(id,q,manual.reason);
}
async function decide(event,ignore=false){
  const id=Number(choices[event.id]),q=Number(eventQuantity[event.id]??1);
  if(!ignore&&(!id||!Number.isInteger(q)||q<1||q>10000)){localError.value='请主动选择候选 SKU 并确认整数数量';return;}
  const ticket=work.capture();if(!await ask(ignore?'忽略这个类别事件？它不会改变购物车。':`确认实物为${product(id)?.name||event.candidates.find(c=>c.product_id===id)?.name||'所选商品'}，加入 ${q} 个销售单位？`,{title:ignore?'忽略事件':'确认 SKU 与数量'}))return;
  if(work.current(ticket))await ctrl.decision(event,id,q,ignore);
}
async function beginRound(mode){const ticket=work.capture();if(!await ask(mode==='device'?'请主动清空镜头，再逐件放入。类别事件仍需你确认 SKU 和数量。':'开始全手动核验；不会生成视觉事件。',{title:'开始核验轮次'}))return;if(work.current(ticket))await ctrl.beginRound(mode);}
async function closeRound(){const ticket=work.capture();if(!await ask('明确结束本轮？剩余待确认事件将失效，它们不代表已购买。',{title:'结束核验轮次'}))return;if(work.current(ticket))await ctrl.closeRound();}
async function device(action){const ticket=work.capture();try{await work.write('device',()=>post('/cart/device/'+action),async()=>{await ctrl.refresh(s.task?.id);});}catch(e){if(work.current(ticket))notify(e.message,true);}}
async function checkout(){
  const data=await ctrl.reconcile();if(!data)return;
  const r=data.reconciliation;
  if(r.pending_event_count){localError.value='请先处理待确认事件，或明确结束核验轮次';return;}
  if(r.over_budget||r.stock_conflicts?.length||r.excluded_product_ids?.length){localError.value='请先处理预算、库存或排除冲突，再核对结算';return;}
  const ticket=work.capture();
  if(!await ask(r.complete?'已按最新购物车核对，确认创建待支付订单？':'仍有缺项，确认按当前购物车下单？支付后任务将保留具体缺项。',{title:r.complete?'任务结算':'缺项仍结算',confirmText:'确认创建订单',details:[{label:'当前金额',value:money(r.total_cents)}]}))return;
  if(!work.current(ticket))return;
  const result=await ctrl.checkout(!r.complete);if(result){tab.value='result';router.push({path:`/shop/orders/${result.order.order_number}`,query:{taskId:s.task.id}});}
}
async function requestRoute(){localError.value='';if(!start.floor_id||start.x===''||start.z===''){localError.value='请主动选择楼层与起点坐标（米）';return;}const data=await ctrl.route({floor_id:start.floor_id,x:Number(start.x),z:Number(start.z)});if(data){try{taskCore.routeSegments(data.route);}catch(e){localError.value=e.message;}}}
async function nextTask(remaining=false){
  const previous=s.task;await ctrl.refresh();if(s.task){localError.value='服务器仍有当前任务，请先处理该任务';return;}
  if(remaining&&previous)copyDraft({...previous,purpose:previous.purpose+'（补购草稿）',budget_cents:null,requirements:previous.requirements.filter(r=>r.required_quantity>r.paid_allocated_quantity).map(r=>({...r,required_quantity:r.required_quantity-r.paid_allocated_quantity}))});
  else Object.assign(draft,{purpose:'',people:'',budget:'',requirements:[],excluded_product_ids:[]});editing.value=true;tab.value='task';
}
function locate(item){const p=product(item.product_id);if(!p?.map_shelf_id){localError.value='商品未配置位置，请使用货架清单';return;}floorId.value=p.map_floor_id;selectedShelf.value=p.map_shelf_id;selectedLevel.value=p.map_level;}
async function camera(){
  const ticket=work.capture();try{
    await work.read('frame',()=>api('/state'),data=>{frame.value=data.device?.cart_binding==='mine'&&data.camera?.available&&!data.camera?.stale?browserMediaUrl(`/api/camera/frame?sequence=${data.camera.sequence}&t=${Date.now()}`):'';});
  }catch{if(work.current(ticket))frame.value='';}
  if(work.current(ticket))frameTimer=setTimeout(camera,3000);
}
watch(()=>s.layout,layout=>{if(layout){floorId.value=layout.floors?.[0]?.id||'';start.floor_id=floorId.value;}});
watch(floorId,id=>{if(!s.layout?.shelves?.some(item=>item.id===selectedShelf.value&&item.floor_id===id)){selectedShelf.value='';selectedLevel.value=null;}});
watch(tab,value=>{if(value==='diff'&&active.value&&!s.busy&&!s.loading)ctrl.reconcile();});
watch(()=>route.query.taskId,()=>ctrl.refresh(Number(route.query.taskId)||undefined));
onMounted(async()=>{await ctrl.refresh(Number(route.query.taskId)||undefined);await ctrl.history();camera();});
onUnmounted(()=>{ctrl.stop();work.dispose();clearTimeout(frameTimer);});
</script>
<template>
  <div class="task-heading panel"><div><p class="eyebrow">采购目标 · 可解释规划 · 人工核验</p><h2>{{s.task?.purpose||'让采购目标有明确结果'}}</h2><p>计划购买、用户已取、确认入车、创建订单、订单支付分别记录。</p></div><span class="role-badge">{{s.task?taskLabel(s.task.status):'待创建'}}</span></div>
  <p v-if="s.error||localError" class="error-message" role="alert">{{localError||s.error}} <button :disabled="blocked" @click="localError='';ctrl.refresh(s.task?.id)">重新载入</button></p>
  <p v-if="s.loading" role="status">正在恢复服务器任务…</p>
  <div v-for="item in s.pendingWrites" :key="item.operation" class="hint">上次提交的结果尚未确认。<button :disabled="blocked" @click="ctrl.retryPending(item.operation)">按原内容与幂等键重试确认结果</button></div>
  <div v-if="s.unintegrated" class="hint">未联调 · 当前为真实接口状态。<RouterLink to="/shop/catalog">手动浏览商品</RouterLink> · <RouterLink to="/shop/cart">原购物车</RouterLink></div>
  <p v-for="warning in s.warnings" :key="warning" class="hint">{{warning}}</p>
  <div class="toolbar task-tabs" role="tablist" aria-label="采购任务步骤"><button v-for="[key,label] in [['task','需求确认'],['plans','方案比较'],['execute','执行与取货'],['check','固定终端核验'],['diff','差异与结算'],['result','结果与历史']]" :key="key" role="tab" :disabled="blocked" :aria-selected="tab===key" :class="{primary:tab===key}" @click="tab=key">{{label}}</button></div>
  <section v-if="tab==='task'" class="panel">
    <template v-if="!s.task||editing"><h2>{{active?'修改采购条件':'确认采购需求'}}</h2><form @submit.prevent="saveDraft">
      <div class="task-fields"><label>采购目的<input v-model="draft.purpose" required maxlength="300" aria-label="采购目的" placeholder="例如：为聚餐采购水果" /></label><label>人数建议<input v-model="draft.people" type="number" min="1" step="1" aria-label="人数建议" /></label><label>预算（元，可不设）<input v-model="draft.budget" inputmode="decimal" aria-label="采购预算" /></label></div>
      <button type="button" :disabled="blocked||s.unintegrated||!draft.purpose" @click="preview">解析为可编辑草稿</button><p class="hint">人数与默认份量只是建议，请确认实际数量。未知单位不会按一份自动换算；无外部 AI 时可直接填写结构化需求。</p>
      <div v-for="(r,index) in draft.requirements" :key="index" class="requirement-editor"><div class="task-fields"><label>需求名称<input v-model="r.title" required aria-label="需求名称" /></label><label>门店需求类别<input v-model="r.key" required aria-label="门店需求类别" placeholder="使用门店已维护的类别" /></label><label>需求数量<input v-model.number="r.required_quantity" type="number" min="1" max="10000" step="1" required aria-label="需求数量" /></label><label>核实单位<input v-model="r.unit_code" required aria-label="核实单位" placeholder="未知时请向门店确认" /></label><label><input v-model="r.mandatory" type="checkbox" />必需需求</label></div>
      <div class="task-fields"><label>允许商品（不选表示经核实供给候选）<select v-model="r.accepted_product_ids" multiple aria-label="允许商品"><option v-for="p in s.products" :key="p.id" :value="p.id">{{p.name}}</option></select></label><label>偏好商品<select v-model="r.preferred_product_ids" multiple aria-label="偏好商品"><option v-for="p in s.products" :key="p.id" :value="p.id">{{p.name}}</option></select></label><label>锁定商品<select v-model="r.locked_product_id" aria-label="锁定商品"><option :value="null">不锁定</option><option v-for="p in s.products" :key="p.id" :value="p.id">{{p.name}}</option></select></label></div><button type="button" @click="draft.requirements.splice(index,1)">移除需求</button></div>
      <div class="toolbar"><button type="button" @click="addRequirement" :disabled="draft.requirements.length>=24">添加具体需求</button><label>明确排除<select v-model="draft.excluded_product_ids" multiple aria-label="明确排除商品"><option v-for="p in s.products" :key="p.id" :value="p.id">{{p.name}}</option></select></label><button class="primary" :disabled="blocked||s.unintegrated">用户确认{{active?'修改':'创建'}}任务</button><button v-if="editing&&s.task" type="button" @click="editing=false">返回任务</button></div>
    </form></template>
    <template v-else><p>预算：{{s.task.budget_cents===null?'未设置':money(s.task.budget_cents)}} · 排除：{{names(s.task.excluded_product_ids)||'无'}}</p><p v-for="r in s.task.requirements" :key="r.key">{{r.title}} · {{r.required_quantity}} {{r.unit_code}} · {{r.mandatory?'必需':'可选'}}<span v-if="r.locked_product_id"> · 锁定 {{product(r.locked_product_id)?.name}}</span></p><div class="toolbar"><button v-if="active" @click="editTask">修改数量、预算或锁定条件</button><button v-if="active" :disabled="blocked" @click="lifecycle('cancel')">取消任务</button><button v-if="['completed','partial','cancelled'].includes(s.task.status)" :disabled="blocked" @click="lifecycle('archive')">归档任务</button></div></template>
  </section>
  <section v-if="tab==='plans'&&s.task" class="panel"><h2>比较当前条件下的方案</h2><div class="toolbar"><button :disabled="!active||blocked" @click="ctrl.plan('save_money',!!s.task.accepted_plan_id)">计算省钱方案</button><button :disabled="!active||blocked" @click="ctrl.plan('preference',!!s.task.accepted_plan_id)">计算偏好方案</button><button :disabled="blocked" @click="ctrl.plans()">读取方案历史</button><button v-if="s.plansCursor" @click="ctrl.plans(true)">更多方案</button></div>
    <article v-for="p in s.plans" :key="p.id" class="plan-card"><h3>{{p.objective==='preference'?'偏好方案':'省钱方案'}} · {{money(p.total_cents)}}</h3><p class="hint">{{solverLabel(p.solver_status)}}。库存快照时间未提供，接受前服务器将复查目录与库存。</p><div v-for="item in p.items" :key="item.product_id" class="task-product"><img :src="productImage(product(item.product_id)||{id:item.product_id})" :alt="item.name" @error="$event.target.src=fallbackImage" /><span>{{item.name}} · {{item.quantity}} 个销售单位 · 单价 {{money(item.price_cents)}}</span></div><p v-for="(a,index) in p.allocations" :key="index">{{s.task.requirements.find(r=>r.key===a.requirement_key)?.title||'需求'}}：分配 {{a.sales_quantity}} 个销售单位，供给 {{a.supplied_quantity}} 个需求单位。</p><details><summary>选择依据</summary><p v-for="(e,index) in p.explanations" :key="index">{{e.outcome}} · {{(e.evidence_refs||[]).join('、')}}</p><p v-if="p.diagnostics?.length">服务器返回条件冲突，需修改条件后重新求解；详细诊断说明暂不可用。</p><p v-if="p.budget_counterfactual?.verified_feasible">{{p.budget_counterfactual.solver_status==='OPTIMAL'?'已验证的最低可行预算':'已验证可行方案的预算'}}：{{money(p.budget_counterfactual.required_budget_cents)}}</p></details><button class="primary" :disabled="!active||blocked||!['OPTIMAL','FEASIBLE'].includes(p.solver_status)||s.task.accepted_plan_id===p.id" @click="ctrl.accept(p)">{{s.task.accepted_plan_id===p.id?'当前已接受':'接受此方案（不会自动入车）'}}</button></article><p v-if="!s.plans?.length" class="empty">尚无方案，可选择计算目标。</p>
  </section>
  <section v-if="tab==='execute'&&s.task" class="panel"><h2>需求与实际进度</h2><div class="table-wrap"><table><thead><tr><th>需求</th><th>目标</th><th>计划</th><th>用户已取</th><th>确认入车</th><th>已下单</th><th>已支付</th></tr></thead><tbody><tr v-for="r in s.task.requirements" :key="r.key"><td>{{r.title}}</td><td>{{r.required_quantity}} {{r.unit_code}}</td><td>{{r.planned_quantity}}</td><td>{{r.user_picked_quantity}}</td><td>{{r.confirmed_allocated_quantity}}</td><td>{{r.ordered_allocated_quantity}}</td><td>{{r.paid_allocated_quantity}}</td></tr></tbody></table></div><p class="hint">已取由你报告，不会变成已购买；确认入车覆盖由服务器分配，最终购买以订单支付为准。</p>
    <div v-for="item in plan?.items||[]" :key="item.product_id" class="plan-card"><b>{{item.name}} · 计划 {{item.quantity}} 个销售单位</b><p>{{product(item.product_id)?.location_display||'位置未维护，可查看货架清单'}} · 当前入车 {{quantity(item.product_id)}}</p><div class="toolbar"><input v-model.number="picked[item.product_id]" type="number" min="0" max="10000" step="1" :aria-label="`${item.name}已取数量`" placeholder="自报绝对数量" /><button :disabled="!active||blocked||!Number.isInteger(picked[item.product_id])||picked[item.product_id]<0" @click="ctrl.picked(item.product_id,picked[item.product_id])">确认已取数量</button><button @click="locate(item)">高亮货架与层数</button></div></div>
    <div class="toolbar"><RouterLink to="/shop/catalog">目录手动选购 →</RouterLink><RouterLink to="/shop/cart">购物车与语音操作 →</RouterLink><button @click="ctrl.refresh(s.task.id)">重新获取任务差异</button></div>
    <template v-if="s.layout"><h3>选择起点后请求通行路线</h3><p v-if="s.layout.is_demo" class="hint">演示布局 · 非实测门店</p><div class="task-fields"><label>起点楼层<select v-model="start.floor_id" aria-label="起点楼层"><option v-for="f in s.layout.floors" :key="f.id" :value="f.id">{{f.name}}</option></select></label><label>起点 x（米）<input v-model="start.x" type="number" step="any" aria-label="起点 x" /></label><label>起点 z（米）<input v-model="start.z" type="number" step="any" aria-label="起点 z" /></label><button :disabled="blocked||!active" @click="requestRoute">确认起点并请求路线</button></div><label>显示楼层<select v-model="floorId" aria-label="路线显示楼层"><option v-for="f in s.layout.floors" :key="f.id" :value="f.id">{{f.name}}</option></select></label><p v-if="s.route">{{s.route.status==='available'?'服务器提供可通行路径':s.route.status==='partial'?'仅部分商品可达':'路线不可用，使用货架清单'}} · {{s.route.distance_m}} {{s.route.distance_unit}}</p><p v-for="warning in s.route?.warnings||[]" :key="warning" class="hint">{{warning}}</p><p v-if="s.route?.unreachable?.length" class="hint">存在不可达或未定位商品，无法绘制跨层缺失连接。</p><PlanMap :layout="s.layout" :floor-id="floorId" :selected="selectedShelf" :routes="segments" @select="selectedShelf=$event" @error="localError=$event" /><details><summary>立体货架与层数辅助</summary><StoreModel :layout="s.layout" :floor-id="floorId" :selected="selectedShelf" :level="selectedLevel" @select="selectedShelf=$event" /><p>陈列盒为程序示意，不表示真实 SKU 数量或容量。</p></details><div v-for="point in s.route?.pickup_points||[]" :key="point.product_id" class="toolbar"><span>{{product(point.product_id)?.name||'取货点'}} · {{point.floor_id}}</span><button :disabled="blocked" @click="start.floor_id=point.floor_id;start.x=point.x;start.z=point.z;requestRoute()">主动确认到达，以此为新起点</button></div></template><p v-else>地图不可用，可按上方区域和货架清单选购。</p>
  </section>
  <section v-if="tab==='check'&&s.task" class="panel"><h2>固定终端核验</h2><p>将商品放在固定 K230 镜头前。设备只提供类别；品牌、规格、数量由你核对，重新入镜可能产生新事件。</p><div class="toolbar"><button :disabled="blocked" @click="device('bind')">连接现有设备</button><button :disabled="blocked" @click="device('release')">释放设备</button><button :disabled="blocked||!active||s.round?.status==='active'" @click="beginRound('device')">明确开始设备轮次</button><button :disabled="blocked||!active||s.round?.status==='active'" @click="beginRound('manual')">无设备，全手动轮次</button><button :disabled="blocked||s.round?.status!=='active'" @click="closeRound">明确结束本轮</button></div><p>{{s.round?.status==='active'?'本轮进行中':'当前没有进行中的轮次'}} · 待确认 {{pending.length}}</p><figure v-if="frame"><img class="recent-frame" :src="frame" alt="最近设备画面参考" @error="frame=''" /><figcaption>最近设备画面参考 · 不保证与触发事件对齐，不能证明品牌</figcaption></figure><p v-else class="hint">最近画面不可用，文字候选仍可核对。</p>
    <article v-for="event in pending" :key="event.id" class="plan-card"><h3>类别：{{event.class_label}} · 收到于 {{event.received_at}}</h3><p>类别映射召回候选，不是视觉确认品牌。此事件是否是重复实物需要你判断。</p><div v-for="candidate in event.candidates" :key="candidate.product_id" class="task-product"><img :src="productImage(product(candidate.product_id)||{id:candidate.product_id})" :alt="candidate.name" @error="$event.target.src=fallbackImage" /><label><input v-model.number="choices[event.id]" type="radio" :name="`candidate-${event.id}`" :value="candidate.product_id" :disabled="candidate.excluded" />{{candidate.name}} · {{money(candidate.price_cents)}} · 库存快照 {{candidate.stock_quantity}}<small>规格信息未提供，请核对实物。{{candidate.excluded?'用户已排除此商品':''}}</small></label></div><p v-if="!event.candidates.length">此类别没有候选，可忽略后从目录手动确认 SKU。</p><div class="toolbar"><label>确认销售数量<input v-model.number="eventQuantity[event.id]" type="number" min="1" max="10000" step="1" placeholder="默认建议 1，请确认" :aria-label="`${event.class_label}确认数量`" /></label><button class="primary" :disabled="blocked||!choices[event.id]" @click="decide(event)">确认所选 SKU 入车</button><button :disabled="blocked" @click="decide(event,true)">忽略此事件</button></div></article>
    <h3>人工纠错与数量修正</h3><div class="task-fields"><label>实际 SKU<select v-model="manual.productId" aria-label="人工确认商品"><option value="">请选择</option><option v-for="p in s.products" :key="p.id" :value="p.id">{{p.name}}</option></select></label><label>购物车绝对销售数量<input v-model.number="manual.quantity" type="number" min="0" max="10000" step="1" aria-label="人工确认数量" /></label><label>修正原因<input v-model="manual.reason" aria-label="人工修正原因" /></label><button :disabled="blocked||!active" @click="manualConfirm">确认后写入数量</button></div><p>填 0 表示移除。人工更换 SKU 时分别确认原 SKU 数量与新 SKU 数量，来源将由服务器记录。</p>
    <details><summary>已处理类别记录</summary><p v-for="event in s.events?.filter(e=>e.status!=='pending')||[]" :key="event.id">{{event.class_label}} · {{taskCore.sourceLabel(event.source)}} · {{event.status==='confirmed'?'用户已确认':event.status==='ignored'?'用户已忽略':'轮次结束后失效'}} · {{event.received_at}}</p><button v-if="s.round" @click="ctrl.roundHistory()">读取更多本轮来源记录</button></details>
  </section>
  <section v-if="tab==='diff'&&s.task" class="panel"><h2>动态差异与任务结算</h2><p>目录、语音或另一端改车后，重新读取服务器核对。这里不会自动删除商品。</p><div class="toolbar"><button :disabled="blocked||!active" @click="ctrl.reconcile">获取最新核对</button><button class="primary" :disabled="blocked||!active" @click="checkout">结算前重新核对并确认下单</button></div><template v-if="s.reconciliation"><h3>当前金额 {{money(s.reconciliation.total_cents)}}</h3><p>{{s.reconciliation.complete?'当前必需需求已覆盖':'仍有采购缺项'}} · {{solverLabel(s.reconciliation.solver_status)}}</p><p v-for="r in s.reconciliation.requirements" :key="r.key">{{s.task.requirements.find(q=>q.key===r.key)?.title||'需求'}}：要求 {{r.required_quantity}}，覆盖 {{r.covered_quantity}}，缺少 {{r.missing_quantity}}。</p><p v-if="s.reconciliation.over_budget" class="error-message">当前超预算，请修改预算或确认调整商品后重新核对。</p><p v-if="s.reconciliation.pending_event_count" class="error-message">还有 {{s.reconciliation.pending_event_count}} 个待确认事件。</p><p v-for="extra in s.reconciliation.extras" :key="extra.product_id">计划外或未分配：{{product(extra.product_id)?.name||'商品'}} × {{extra.quantity}} 个销售单位。</p><p v-if="s.reconciliation.excluded_product_ids?.length">排除冲突：{{names(s.reconciliation.excluded_product_ids)}}</p><p v-if="s.reconciliation.stock_conflicts?.length">服务器指出库存冲突，请调整商品并重新核对。</p></template><p>数量过量和替代的详细差异暂不可用；请查看方案分配、购物车与活动记录，不将未分配数量直接认定为浪费。</p><button :disabled="!active||blocked" @click="tab='check'">确认修改购物车数量 →</button><button :disabled="!active||blocked" @click="editTask">确认修改需求或预算 →</button><details><summary>变更来源与纠错记录</summary><p v-for="(a,index) in s.task.activities||[]" :key="index">{{typeof a==='string'?a:'服务器已记录变更；详细说明暂不可用'}}</p></details></section>
  <section v-if="tab==='result'" class="panel"><h2>订单与任务结果</h2><template v-if="s.task"><p>{{taskLabel(s.task.status)}} · {{s.result?.order?.order_status==='cancelled'?'订单已取消':s.result?.order?.payment_status==='paid'?'订单已支付（演示）':s.result?.order?'订单尚未支付':'尚未创建订单'}}</p><p v-if="s.result?.order?.order_status==='cancelled'" class="hint">订单已取消，任务可继续；原订单商品不会自动恢复购物车。</p><p v-if="s.task.status==='partial'" class="hint">订单已支付，任务部分完成。支付不会消除原采购缺项。</p><p v-for="r in s.task.requirements" :key="r.key">{{r.title}}：目标 {{r.required_quantity}} {{r.unit_code}}，已支付覆盖 {{r.paid_allocated_quantity}}，缺少 {{Math.max(0,r.required_quantity-r.paid_allocated_quantity)}}。</p><RouterLink v-if="s.result?.order" :to="{path:`/shop/orders/${s.result.order.order_number}`,query:{taskId:s.task.id}}">打开既有订单与演示支付 →</RouterLink><button @click="ctrl.refresh(s.task.id)">刷新订单衍生结果</button><button v-if="['completed','partial','cancelled'].includes(s.task.status)" @click="lifecycle('archive')">归档任务</button><button v-if="!active&&s.task.status!=='awaiting_payment'" @click="nextTask()">创建下一次任务</button><button v-if="s.task.status==='partial'" @click="nextTask(true)">以具体缺项起补购草稿</button></template><h3>服务器任务历史</h3><button @click="ctrl.history()">刷新历史</button><article v-for="item in s.history" :key="item.id" class="plan-card"><b>{{item.purpose}}</b><span> · {{taskLabel(item.status)}}</span><button @click="ctrl.refresh(item.id)">恢复详情</button></article><button v-if="s.historyCursor" @click="ctrl.history(true)">加载更多历史</button></section>
</template>
<style scoped>
.task-heading{display:flex;justify-content:space-between;gap:20px;align-items:start}.task-heading h2{margin:0}.task-tabs{flex-wrap:wrap}.task-fields{display:flex;gap:16px;flex-wrap:wrap;align-items:end;margin:16px 0}.task-fields label{display:grid;gap:6px;flex:1;min-width:150px}input,select{width:100%;max-width:100%}input[type=checkbox],input[type=radio]{width:auto}.requirement-editor,.plan-card{border:1px solid var(--border);border-radius:12px;padding:18px;margin:14px 0}.task-product{display:flex;align-items:center;gap:14px;margin:12px 0}.task-product img{width:64px;height:64px;object-fit:contain}.task-product small{display:block;color:var(--muted)}.recent-frame{max-width:100%;width:340px}figcaption{color:var(--muted);font-size:12px}.table-wrap{overflow:auto}table{width:100%;border-collapse:collapse}td,th{padding:12px;text-align:left;border-bottom:1px solid var(--border);white-space:nowrap}details{margin:14px 0}summary{cursor:pointer}.toolbar{flex-wrap:wrap}@media(max-width:650px){.task-heading{display:block}.task-fields{display:grid;grid-template-columns:1fr}.plan-card{padding:12px}}
</style>
