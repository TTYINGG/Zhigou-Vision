const sessionPage = require("../../utils/session-page");
const access=require('../../utils/access');
const api=require('../../utils/api'),service=require('../../utils/supermarket');
const assets=require('../../utils/assets');
const fields=[['name','商品名称'],['sku','商品编码'],['recognition_label','识别标签'],['price_yuan','价格（元）'],['unit','销售单位'],['category','分类'],['purpose_tags','用途标签'],['description','商品说明'],['level','货架层数']].map(([key,label])=>({key,label}));
const empty=()=>({name:'',sku:'',recognition_label:'',recognition_mode:'qr',price_yuan:'',unit:'',category:'',purpose_tags:'',description:'',zone:'',shelf:'',level:'第1层',stock_quantity:0});
Page(sessionPage.withSession({data:{products:[],visible:[],query:'',form:empty(),fields,shelfOptions:[],imageFile:'',busy:false,error:'',message:'',stockDelta:'',modeIndex:1,modes:['视觉识别','二维码']},
  async onShow(){
    const session = api.getSessionContext();if(!await access.requireStaff())return;this.load();},
  async load(){
    const session = api.getSessionContext();try{const [p,m]=await sessionPage.awaitCurrent(session, Promise.all([service.products(),service.map()]));this.setData({products:p.products.map(item=>({...item,imageDisplay:assets.productImage(item)})),shelfOptions:m.layout.shelves.map(s=>({...s,title:(m.layout.floors.find(f=>f.id===s.floor_id)||{}).name+' · '+s.zone+' · '+s.name})),error:''});this.filter();}catch(e){if (!api.isSessionCurrent(session)) return;this.setData({error:api.toUserMessage(e)});}},
  query(e){this.setData({query:e.detail.value});this.filter();},filter(){const q=this.data.query.trim();this.setData({visible:this.data.products.filter(p=>[p.name,p.sku,p.zone,p.shelf].join(' ').includes(q))});},
  field(e){this.setData({['form.'+e.currentTarget.dataset.key]:e.detail.value});},
  mode(e){this.setData({modeIndex:Number(e.detail.value),'form.recognition_mode':Number(e.detail.value)?'qr':'vision'});},
  shelf(e){const s=this.data.shelfOptions[Number(e.detail.value)];if(s)this.setData({'form.shelf_id':s.id,'form.zone':s.zone,'form.shelf':s.name,'form.level':'第1层'});},
  edit(e){if(this.data.busy)return;const p=this.data.products.find(p=>p.id===Number(e.currentTarget.dataset.id));this.setData({form:{...p,price_yuan:(p.price_cents/100).toFixed(2)},imageFile:'',modeIndex:p.recognition_mode==='vision'?0:1,message:'',stockDelta:''});wx.pageScrollTo({scrollTop:0});},
  create(){if(!this.data.busy)this.setData({form:empty(),imageFile:'',modeIndex:1,stockDelta:'',message:''});},
  chooseImage(){
    const session = api.getSessionContext();wx.chooseImage({count:1,sizeType:['compressed'],success:result=>{ if (!api.isSessionCurrent(session)) return; return this.setData({imageFile:result.tempFilePaths[0]||''}); }});},
  clearImage(){this.setData({imageFile:''});},
  async save(){
    const session = api.getSessionContext();if(this.data.busy)return;this.setData({busy:true,error:'',message:''});try{const f=this.data.form;if(!/^\d+(\.\d{1,2})?$/.test(String(f.price_yuan)))throw Error('价格须为非负金额，最多两位小数');const data={};fields.forEach(({key})=>{if(key!=='price_yuan')data[key]=f[key]||'';});data.price_cents=Math.round(Number(f.price_yuan)*100);data.recognition_mode=f.recognition_mode;data.shelf_id=f.shelf_id||null;if(!f.id)data.stock_quantity=Number(f.stock_quantity);const saved=await sessionPage.awaitCurrent(session, service.saveProduct(f.id,data));this.setData({'form.id':saved.product.id});if(this.data.imageFile)await sessionPage.awaitCurrent(session, api.upload('/api/admin/products/'+saved.product.id+'/image',this.data.imageFile));this.setData({form:empty(),imageFile:'',modeIndex:1,message:'商品已保存'});await sessionPage.awaitCurrent(session, this.load());}catch(e){if (!api.isSessionCurrent(session)) return;this.setData({error:api.toUserMessage(e)});}finally{if (!api.isSessionCurrent(session)) return;this.setData({busy:false});}},
  delta(e){this.setData({stockDelta:e.detail.value});},
  async adjust(){
    const session = api.getSessionContext();if(this.data.busy||!this.data.form.id)return;this.setData({busy:true,error:''});try{const data=await sessionPage.awaitCurrent(session, api.request('/api/admin/inventory/'+this.data.form.id+'/adjust',{method:'POST',data:{change_quantity:Number(this.data.stockDelta),reason:'小程序商家调整'}}));this.setData({'form.stock_quantity':data.product.stock_quantity,stockDelta:'',message:'库存已调整'});await sessionPage.awaitCurrent(session, this.load());}catch(e){if (!api.isSessionCurrent(session)) return;this.setData({error:api.toUserMessage(e)});}finally{if (!api.isSessionCurrent(session)) return;this.setData({busy:false});}},
  async toggle(e){
    const session = api.getSessionContext();if(this.data.busy)return;const p=this.data.products.find(p=>p.id===Number(e.currentTarget.dataset.id));this.setData({busy:true});try{await sessionPage.awaitCurrent(session, api.request('/api/admin/products/'+p.id+(p.active?'/disable':'/enable'),{method:'POST'}));await sessionPage.awaitCurrent(session, this.load());}catch(error){if (!api.isSessionCurrent(session)) return;this.setData({error:api.toUserMessage(error)});}finally{if (!api.isSessionCurrent(session)) return;this.setData({busy:false});}},
}));
