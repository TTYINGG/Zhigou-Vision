const api=require('./api');
async function requireStaff(){
  const session=api.getSessionContext();
  try{const {user}=await api.request('/api/auth/me');if(!api.isSessionCurrent(session))return null;if(user&&['merchant','admin'].includes(user.role))return user;
    wx.showToast({title:user?'此功能仅供商户和管理员使用':'请先登录商户账号',icon:'none'});
  }catch(error){if(!api.isSessionCurrent(session)||api.isSessionChanged(error))return null;wx.showToast({title:api.toUserMessage(error),icon:'none'});}
  wx.switchTab({url:'/pages/member/index'});return null;
}
module.exports={requireStaff};
