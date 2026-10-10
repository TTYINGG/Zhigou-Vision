<script setup>
import { reactive, ref, onMounted, onUnmounted } from 'vue';
import { api, getSessionContext, notify } from '@/shared/api';
import { taskClient } from '@/shared/shopping-task';
import { createPageWork } from '@/shared/page-work';
import { useConfirm } from '@/shared/confirmation';
const work=createPageWork(getSessionContext),ask=useConfirm(),tab=ref('profile'),products=ref([]),layout=ref(null),productId=ref('');
const revisions=reactive({profile:null,bindings:null,supply:null,substitution:null,navigation:null});
const busy=ref(false),error=ref(''),available=ref(false),ready=ref(false);
const profile=reactive({brand:'',specification:'',package_quantity:'',unit_code:'',verification_source:'',verified:false});
const bindings=ref([]),supply=ref([]),substitutions=ref([]);
const navigation=reactive({layout_revision:0,verified:false,verification_source:'',clearance_m:0.2,grid_size_m:0.25,fixture_rules:[],pickup_points:[],connections:[]});
const pick=(value,keys)=>Object.fromEntries(keys.map(key=>[key,value[key]]));
const profileKeys=['brand','specification','package_quantity','unit_code','verification_source','verified'];
const supplyKeys=['product_id','requirement_key','title','unit_code','units_supplied','verified','verification_source'];
const substitutionKeys=['source_product_id','target_product_id','requirement_key','unit_code','units_supplied','verified','verification_source'];
const navigationKeys=['layout_revision','verified','verification_source','clearance_m','grid_size_m','fixture_rules','pickup_points','connections'];
function profileBody(){return {profile:Object.fromEntries(profileKeys.map(k=>[k,k==='package_quantity'?(profile[k]===''||profile[k]===null?null:Number(profile[k])):profile[k]===''?null:profile[k]]))};}
function payload(kind){
  if(kind==='profile')return profileBody();
  if(kind==='bindings')return {bindings:bindings.value.map(r=>pick(r,['class_label','active']))};
  if(kind==='supply')return {rules:supply.value.map(r=>pick(r,supplyKeys))};
  if(kind==='substitution')return {rules:substitutions.value.map(r=>pick(r,substitutionKeys))};
  return {navigation:pick(navigation,navigationKeys)};
}
function canonical(value){
  if(Array.isArray(value))return JSON.stringify(value.map(v=>canonical(v)).sort());
  if(value&&typeof value==='object')return JSON.stringify(Object.keys(value).sort().map(k=>[k,canonical(value[k])]));
  return JSON.stringify(value);
}
async function load(){
  const ticket=work.capture();busy.value=true;error.value='';
  try{await work.read('configuration',async()=>{
    const [catalog,map,s,r,n]=await Promise.all([api('/products'),api('/store-map'),taskClient.rules('supply'),taskClient.rules('substitution'),taskClient.navigation()]);return {catalog,map,s,r,n};
  },v=>{products.value=v.catalog.products;layout.value=v.map.layout;supply.value=v.s.rules;substitutions.value=v.r.rules;
    Object.assign(navigation,v.n.navigation||{layout_revision:v.map.revision,verified:false,verification_source:'',clearance_m:0.2,grid_size_m:0.25,fixture_rules:[],pickup_points:[],connections:[]});
    revisions.supply=v.s.configuration_revision;revisions.substitution=v.r.configuration_revision;revisions.navigation=v.n.configuration_revision;available.value=true;ready.value=true;
  });}catch(e){if(work.current(ticket)){error.value=e.message;available.value=false;}}
  finally{if(work.current(ticket))busy.value=false;}
}
async function loadProduct(){
  if(!productId.value)return;const ticket=work.capture();busy.value=true;ready.value=false;
  try{await work.read('product',async()=>{const [p,b]=await Promise.all([taskClient.profile(Number(productId.value)),taskClient.bindings(Number(productId.value))]);return {p,b};},({p,b})=>{
    Object.assign(profile,p.profile||{brand:'',specification:'',package_quantity:'',unit_code:'',verification_source:'',verified:false});bindings.value=b.bindings;revisions.profile=p.configuration_revision;revisions.bindings=b.configuration_revision;ready.value=true;error.value='';
  });}catch(e){if(work.current(ticket))error.value=e.message;}finally{if(work.current(ticket))busy.value=false;}
}
async function save(kind){
  const ticket=work.capture();if(busy.value||!ready.value||!available.value)return;
  if(!await ask(kind==='supply'||kind==='substitution'||kind==='navigation'?'将以当前完整配置替换服务器集合，确认保存？':'确认将资料写入服务器？',{title:'保存任务业务资料',confirmText:'确认保存'}))return;
  if(!work.current(ticket)||busy.value)return;busy.value=true;error.value='';
  const submitted=JSON.parse(JSON.stringify(payload(kind))),writeBody={...submitted,expected_configuration_revision:revisions[kind]};
  try{
    await work.write('save',()=>{
      if(kind==='profile')return taskClient.profile(Number(productId.value),writeBody);
      if(kind==='bindings')return taskClient.bindings(Number(productId.value),writeBody);
      if(kind==='supply'||kind==='substitution')return taskClient.rules(kind,writeBody);
      return taskClient.navigation(writeBody);
    },async()=>{
      // Read after save verifies persistence; a successful write alone does not
      // imply that the server retained the submitted configuration.
      if(kind==='profile'||kind==='bindings')await loadProduct();else await load();
      if(!work.current(ticket))return;
      if(!error.value&&canonical(submitted)!==canonical(payload(kind))){
        error.value='服务器重新读取的资料与提交内容不一致，请核查持久化或并发修改';
        if(kind==='profile')Object.assign(profile,submitted.profile);
        else if(kind==='bindings')bindings.value=submitted.bindings;
        else if(kind==='supply')supply.value=submitted.rules;
        else if(kind==='substitution')substitutions.value=submitted.rules;
        else Object.assign(navigation,submitted.navigation);
      }
      if(!error.value)notify('已保存并核对服务器持久化资料');
    });
  }catch(e){if(work.current(ticket))error.value=e.code==='STALE_CONFIGURATION'?'另一端已修改门店配置，当前草稿已保留。请重新读取并核对新资料后再保存。':e.message;}
  finally{if(work.current(ticket))busy.value=false;}
}
async function reloadConfiguration(){await load();if(productId.value)await loadProduct();}
function addRule(type){const common={requirement_key:'',unit_code:'',units_supplied:1,verified:false,verification_source:''};
  if(type==='supply')supply.value.push({...common,product_id:products.value[0]?.id||0,title:''});
  else substitutions.value.push({...common,source_product_id:products.value[0]?.id||0,target_product_id:products.value[0]?.id||0});
}
const productName=id=>products.value.find(p=>p.id===id)?.name||'尚未选择';
onMounted(load);onUnmounted(()=>work.dispose());
</script>
<template>
  <p class="hint">资料核实与求解是两件事。未知品牌、规格和换算保持未知；同一类别可映射多个 SKU，由顾客确认实际商品。</p>
  <p v-if="error" class="error-message" role="alert">{{error}} <button @click="reloadConfiguration">重新读取</button></p><p v-if="!available" class="hint">待联调 · 不会保存到本地冒充服务器资料。</p>
  <div class="toolbar"><button v-for="[key,label] in [['profile','单位与规格'],['bindings','类别映射'],['supply','需求供给'],['substitution','替代关系'],['navigation','通行与取货点']]" :key="key" :class="{primary:tab===key}" @click="tab=key">{{label}}</button><button :disabled="busy" @click="reloadConfiguration">重新读取完整配置</button></div>
  <section class="panel"><fieldset :disabled="busy||!available"><template v-if="tab==='profile'||tab==='bindings'"><label>商品<select v-model="productId" @change="loadProduct" aria-label="任务资料商品"><option value="">请选择 SKU</option><option v-for="p in products" :key="p.id" :value="p.id">{{p.name}} · {{p.sku}}</option></select></label><p>{{productName(Number(productId))}}</p></template>
    <form v-if="tab==='profile'" @submit.prevent="save('profile')"><div class="fields"><label>品牌（未知可空）<input v-model="profile.brand" aria-label="核实品牌" /></label><label>规格（未知可空）<input v-model="profile.specification" aria-label="核实规格" /></label><label>包装内容数量（整数，未知可空）<input v-model.number="profile.package_quantity" type="number" min="1" step="1" /></label><label>核实单位代码<input v-model="profile.unit_code" placeholder="未知保持为空" /></label><label>核实来源<input v-model="profile.verification_source" :required="profile.verified" /></label><label><input v-model="profile.verified" type="checkbox" />经人工核实</label></div><button class="primary" :disabled="!productId||!ready">保存并验证单位资料</button></form>
    <form v-if="tab==='bindings'" @submit.prevent="save('bindings')"><p>类别必须来自现有固件购物类别；服务器会校验，映射不提高模型的品牌识别能力。</p><div v-for="(b,index) in bindings" :key="index" class="fields"><label>类别<input v-model="b.class_label" required /></label><label><input v-model="b.active" type="checkbox" />启用</label><button type="button" @click="bindings.splice(index,1)">移除映射</button></div><div class="toolbar"><button type="button" @click="bindings.push({class_label:'',active:true})">添加类别映射</button><button class="primary" :disabled="!productId||!ready">保存并验证映射</button></div></form>
    <form v-if="tab==='supply'||tab==='substitution'" @submit.prevent="save(tab)"><p>完整集合替换；单位换算必须明确核实，未核实关系不会用于求解。</p><div v-for="(r,index) in tab==='supply'?supply:substitutions" :key="index" class="row"><div class="fields"><template v-if="tab==='supply'"><label>供给 SKU<select v-model="r.product_id"><option v-for="p in products" :key="p.id" :value="p.id">{{p.name}}</option></select></label><label>需求名称<input v-model="r.title" required /></label></template><template v-else><label>原 SKU<select v-model="r.source_product_id"><option v-for="p in products" :key="p.id" :value="p.id">{{p.name}}</option></select></label><label>替代 SKU<select v-model="r.target_product_id"><option v-for="p in products" :key="p.id" :value="p.id">{{p.name}}</option></select></label></template><label>需求类别<input v-model="r.requirement_key" required /></label><label>需求单位代码<input v-model="r.unit_code" required pattern="[a-z][a-z0-9_]{0,31}" /></label><label>每销售单位供给量<input v-model.number="r.units_supplied" type="number" min="1" step="1" required /></label><label>核实来源<input v-model="r.verification_source" :required="r.verified" /></label><label><input v-model="r.verified" type="checkbox" />核实关系</label></div><button type="button" @click="(tab==='supply'?supply:substitutions).splice(index,1)">移除此关系</button></div><div class="toolbar"><button type="button" @click="addRule(tab)">添加关系</button><button class="primary" :disabled="!ready">保存并验证完整集合</button></div><p v-if="tab==='substitution'">顾客受限候选只会在用户明确授权替代后放宽，不因同类就静默替换。</p></form>
    <form v-if="tab==='navigation'" @submit.prevent="save('navigation')"><div class="fields"><label>对应地图版本<input v-model.number="navigation.layout_revision" type="number" min="1" required /></label><label>净距（米）<input v-model.number="navigation.clearance_m" type="number" min="0" step="0.01" required /></label><label>网格边长（米）<input v-model.number="navigation.grid_size_m" type="number" min="0.01" step="0.01" required /></label><label>现场核实来源<input v-model="navigation.verification_source" :required="navigation.verified" /></label><label><input v-model="navigation.verified" type="checkbox" />通行配置已经核实</label></div><p v-if="layout?.is_demo" class="hint">当前地图为演示布局，核实演示可通行不等于实测门店验证。</p><h3>设施通行规则</h3><div v-for="(r,index) in navigation.fixture_rules" :key="index" class="fields"><label>设施<select v-model="r.id"><option v-for="f in layout?.fixtures||[]" :key="f.id" :value="f.id">{{f.name}}</option></select></label><label><input v-model="r.blocking" type="checkbox" />阻挡通行</label><button type="button" @click="navigation.fixture_rules.splice(index,1)">移除规则</button></div><button type="button" @click="navigation.fixture_rules.push({id:layout?.fixtures?.[0]?.id||'',blocking:true})">添加设施规则</button><p>墙体和货架恒阻挡，设施默认阻挡；服务器检查实际几何与净距。</p><h3>货架外取货点</h3><div v-for="(p,index) in navigation.pickup_points" :key="index" class="row"><div class="fields"><label>SKU<select v-model="p.product_id"><option v-for="item in products" :key="item.id" :value="item.id">{{item.name}}</option></select></label><label>货架<select v-model="p.shelf_id"><option v-for="s in layout?.shelves||[]" :key="s.id" :value="s.id">{{s.name}}</option></select></label><label>楼层<select v-model="p.floor_id"><option v-for="f in layout?.floors||[]" :key="f.id" :value="f.id">{{f.name}}</option></select></label><label>x（米）<input v-model.number="p.x" type="number" step="any" required /></label><label>z（米）<input v-model.number="p.z" type="number" step="any" required /></label></div><button type="button" @click="navigation.pickup_points.splice(index,1)">移除取货点</button></div><button type="button" @click="navigation.pickup_points.push({product_id:products[0]?.id||0,shelf_id:'',floor_id:layout?.floors?.[0]?.id||'',x:0,z:0})">添加取货点（请确认实际通行位置）</button><h3>跨层连接</h3><div v-for="(c,index) in navigation.connections" :key="index" class="row"><div class="fields"><label>连接名称<input v-model="c.id" required /></label><label>连接距离（米）<input v-model.number="c.distance_m" type="number" min="0" step="any" required /></label></div><div v-for="side in ['from','to']" :key="side" class="fields"><label>{{side==='from'?'起始':'目标'}}楼层<select v-model="c[side].floor_id"><option v-for="f in layout?.floors||[]" :key="f.id" :value="f.id">{{f.name}}</option></select></label><label>x（米）<input v-model.number="c[side].x" type="number" step="any" required /></label><label>z（米）<input v-model.number="c[side].z" type="number" step="any" required /></label></div><button type="button" @click="navigation.connections.splice(index,1)">移除连接</button></div><button type="button" @click="navigation.connections.push({id:'',from:{floor_id:'',x:0,z:0},to:{floor_id:'',x:0,z:0},distance_m:0})">添加已核实连接</button><button class="primary" :disabled="!ready">保存并验证完整导航配置</button></form>
  </fieldset></section>
</template>
<style scoped>fieldset{border:0;padding:0;min-width:0}.fields{display:flex;flex-wrap:wrap;gap:16px;align-items:end;margin:18px 0}.fields label{display:grid;gap:6px;flex:1;min-width:160px}input,select{width:100%}input[type=checkbox]{width:auto}.row{padding:18px;border:1px solid var(--border);border-radius:12px;margin:18px 0}.toolbar{flex-wrap:wrap}</style>
