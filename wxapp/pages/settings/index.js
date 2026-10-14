const api=require('../../utils/api'),sessionPage=require('../../utils/session-page');
Page(sessionPage.withSession({
 data:{apiBaseUrl:'',savedUrl:'',testing:false,result:'',resultOk:false,needsLogin:true},
 onShow(){this.visible=true;this.generation=(this.generation||0)+1;const savedUrl=api.getBaseUrl();this.setData({apiBaseUrl:savedUrl,savedUrl,needsLogin:!api.getAuthToken(),testing:false});},
 onHide(){this.visible=false;this.generation++;},onUnload(){this.onHide();},
 onSessionReset(){this.generation=(this.generation||0)+1;if(this.visible)this.onShow();},
 updateAddress(e){this.setData({apiBaseUrl:e.detail.value});},
 saveAddress(){try{const savedUrl=api.setBaseUrl(this.data.apiBaseUrl);this.setData({savedUrl,apiBaseUrl:savedUrl,result:'服务器地址已保存',resultOk:true});return true;}catch(e){this.setData({result:api.toUserMessage(e),resultOk:false});return false;}},
 async testConnection(){if(this.data.testing||!this.saveAddress())return;const context=api.getSessionContext(),generation=this.generation;this.setData({testing:true,result:'正在连接服务器…'});
  try{const r=await api.request('/api/health');if(this.visible&&generation===this.generation&&api.isSessionCurrent(context))this.setData({result:r.ok?'门店服务可访问，可登录后选购商品。':'服务器未返回正常状态',resultOk:r.ok===true});}
  catch(e){if(this.visible&&generation===this.generation&&api.isSessionCurrent(context))this.setData({result:api.toUserMessage(e),resultOk:false});}
  finally{if(this.visible&&generation===this.generation&&api.isSessionCurrent(context))this.setData({testing:false});}},
 openLogin(){api.openMemberCenter();}
}));
