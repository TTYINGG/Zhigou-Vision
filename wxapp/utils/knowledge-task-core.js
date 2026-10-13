(function(root,factory){if(typeof module==='object'&&module.exports)module.exports=factory();else root.KnowledgeTask=factory();})(typeof window!=='undefined'?window:this,function(){
  function bindingId(b){return JSON.stringify([b.key,b.unit_code]);}
  function decorate(p,value){
    for(const row of value.rows){
      const selected=row.bindings.find(b=>bindingId(b)===row.binding);
      row.bindingText=selected?selected.title+' · '+selected.unit_code:'请选择已核实需求单位';
      row.evidenceText=(p.evidence||[]).filter(e=>(row.evidence_refs||[]).includes(e.id)).map(e=>e.title).join('、')||'资料待补充';
    }
    return value;
  }
  function form(p){
    const value={budget:p.budget_cents==null?'':(p.budget_cents/100).toFixed(2),acknowledged:false,
      rows:(p.ingredients||[]).filter(i=>['needed','optional'].includes(i.state)).map(i=>({...i,included:i.state==='needed',binding:'',quantity:''}))};
    if(p.input){
      value.budget=p.input.budget_cents==null?'':(p.input.budget_cents/100).toFixed(2);
      for(const row of value.rows){
        const saved=p.input.rows.find(r=>r.ingredient_key===row.key);if(!saved)continue;
        const b=row.bindings.find(b=>b.key===saved.key&&b.unit_code===saved.unit_code);
        row.binding=b?bindingId(b):'';row.quantity=saved.quantity==null?'':String(saved.quantity);
        row.included=row.state==='needed'||saved.included===true;
      }
    }
    return decorate(p,value);
  }
  function mergeForm(p,old){
    const next=form(p);if(!old)return next;next.budget=old.budget;
    for(const row of next.rows){
      const previous=old.rows?.find(r=>r.key===row.key);if(!previous)continue;
      const compatible=row.bindings.some(b=>bindingId(b)===previous.binding);
      row.quantity=compatible||!previous.binding?previous.quantity:'';
      row.included=row.state==='needed'||Boolean(previous.included);row.binding=compatible?previous.binding:'';
    }
    return decorate(p,next);
  }
  function overrides(p){
    if(p.overrides)return {owned_ingredient_keys:[...(p.overrides.owned_ingredient_keys||[])],excluded_ingredient_keys:[...(p.overrides.excluded_ingredient_keys||[])]};
    return {owned_ingredient_keys:(p.ingredients||[]).filter(i=>i.state==='omitted_owned').map(i=>i.key),excluded_ingredient_keys:(p.ingredients||[]).filter(i=>i.state==='omitted_excluded').map(i=>i.key)};
  }
  function budget(value){
    if(value==='')return null;
    if(!/^\d+(\.\d{1,2})?$/.test(String(value)))throw Error('预算最多两位小数');
    const [a,b='']=String(value).split('.'),cents=Number(a)*100+Number(b.padEnd(2,'0'));
    if(!Number.isSafeInteger(cents)||cents>1000000000)throw Error('预算过大');return cents;
  }
  function saveBody(p,f){
    if(p.status!=='draft')throw Error('只有未确认草稿可以保存输入');
    return {expected_revision:p.revision,input:{budget_cents:budget(f.budget),rows:f.rows.map(r=>{
      const b=r.bindings.find(b=>bindingId(b)===r.binding);
      if(r.binding&&!b)throw Error(r.title+'：保存单位无效');
      if(r.quantity!==''&&(!/^[1-9]\d*$/.test(String(r.quantity))||Number(r.quantity)>10000))throw Error(r.title+'：数量须为 1 至 10000 的整数或留空');
      return {ingredient_key:r.key,included:r.state==='needed'||r.included===true,key:b?.key||null,unit_code:b?.unit_code||null,quantity:r.quantity===''?null:Number(r.quantity)};
    })}};
  }
  function body(p,f,key){
    if(p.status&&p.status!=='draft')throw Error('该草稿已确认或归档，请打开对应任务或重新创建');
    if(!p.scenario)throw Error('请先选择并重新编译采购场景');
    if(!f.acknowledged)throw Error('请明确核对数量与单位');
    const requirements=[];
    for(const ingredient of p.ingredients){
      if(!['needed','optional'].includes(ingredient.state))continue;
      const r=f.rows.find(r=>r.key===ingredient.key);if(ingredient.state==='optional'&&!r?.included)continue;
      const b=ingredient.bindings.find(b=>bindingId(b)===r?.binding);
      if(!b||!b.unit_code||!b.product_ids?.length)throw Error(ingredient.title+'：请选择已核实单位；缺资料可转商品目录');
      if(!/^[1-9]\d*$/.test(String(r.quantity))||Number(r.quantity)>10000)throw Error(ingredient.title+'：请输入 1 至 10000 的整数数量');
      requirements.push({key:b.key,title:b.title,unit_code:b.unit_code,required_quantity:Number(r.quantity),accepted_product_ids:b.product_ids,preferred_product_ids:[],locked_product_id:null,mandatory:ingredient.state==='needed'});
    }
    if(!requirements.length)throw Error('没有已确认采购需求');
    return {expected_revision:p.revision,idempotency_key:key,acknowledged:true,budget_cents:budget(f.budget),requirements};
  }
  function envelope(r){if(r?.api_version!=='1.0.2'||!['1.0.0','1.1.0'].includes(r?.bridge_version))throw Error('草稿接口版本不支持，请更新服务');}
  function validateResponse(r){envelope(r);if(!r.proposal)throw Error('草稿不存在');return r.proposal;}
  function validateCurrent(r){envelope(r);if(!('proposal' in r))throw Error('草稿接口返回不完整');return r.proposal;}
  function validateHistory(r){envelope(r);if(!Array.isArray(r.proposals)||!r.proposals.every(p=>Number.isSafeInteger(p.id)&&typeof p.purpose==='string'&&['draft','confirmed','archived'].includes(p.status)))throw Error('草稿列表数据不完整');return r;}
  function restore(p,saved){
    // An uncertain confirmation retains its exact request. Otherwise a newer
    // server revision wins over another device's old local form.
    const usable=saved?.form&&Array.isArray(saved.form.rows);
    const compatible=saved?.revision===p.revision||(!saved?.revision&&!p.input&&p.revision===1);
    return {form:usable&&(saved.pending||compatible)?mergeForm(p,saved.form):form(p),pending:usable?saved?.pending||null:null};
  }
  return {form,decorate,restore,mergeForm,bindingId,overrides,body,saveBody,validateResponse,validateCurrent,validateHistory,
    pending:(p,f,previous,newId)=>previous||JSON.parse(JSON.stringify(body(p,f,newId()))),
    storageKey:(context,id)=>'knowledge-draft:'+context+':'+id,sessionScope:context=>String(context).replace(/\|\d+$/,'')};
});
