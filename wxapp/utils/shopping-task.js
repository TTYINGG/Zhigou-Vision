const api=require('./api');
const core=require('./shopping-task-core');
const request=(path,options={})=>api.request(path,{method:options.method||'GET',data:options.body});
module.exports={core,request,client:core.createClient(request),storage:{get:key=>wx.getStorageSync(key)||null,set:(key,value)=>wx.setStorageSync(key,value),remove:key=>wx.removeStorageSync(key)}};
