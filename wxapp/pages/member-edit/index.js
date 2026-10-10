const sessionPage = require("../../utils/session-page");
const api = require("../../utils/api");

function normalizeUser(user) {
  return user && typeof user === "object" ? user : null;
}

Page(sessionPage.withSession({
  data: {
    user: null,
    avatarText: "会",
    nickname: "",
    phone: "",
    oldPassword: "",
    newPassword: "",
    newPasswordConfirm: "",
    loading: true,
    savingProfile: false,
    savingPassword: false,
    error: "",
  },

  onShow() {
    this.loadUser();
  },

  loadUser() {
    const session = api.getSessionContext();
    if (!api.getAuthToken()) {
      this.returnToMember("请先登录会员账号");
      return Promise.resolve();
    }
    this.setData({ loading: true, error: "" });
    return api.request("/api/auth/me")
      .then((payload) => {if (!api.isSessionCurrent(session)) return;
        const user = normalizeUser(payload.user);
        if (!user || user.id === 1) {
          this.returnToMember("请先登录会员账号");
          return;
        }
        this.setData({
          user,
          avatarText: user.nickname ? user.nickname.charAt(0) : "会",
          nickname: user.nickname || "",
          phone: user.phone || "",
        });
      })
      .catch((error) => {if (!api.isSessionCurrent(session)) return;
        if (api.isAuthError(error)) {
          api.clearAuthToken();
          this.returnToMember("登录状态已失效，请重新登录");
          return;
        }
        this.setData({ error: api.toUserMessage(error, "member") });
      })
      .finally(() => { if (!api.isSessionCurrent(session)) return; return this.setData({ loading: false }); });
  },

  returnToMember(message) {
    if (message) wx.showToast({ title: message, icon: "none" });
    wx.navigateBack({ delta: 1 });
  },

  updateNickname(event) {
    this.setData({ nickname: event.detail.value });
  },

  updatePhone(event) {
    this.setData({ phone: event.detail.value });
  },

  updateOldPassword(event) {
    this.setData({ oldPassword: event.detail.value });
  },

  updateNewPassword(event) {
    this.setData({ newPassword: event.detail.value });
  },

  updateNewPasswordConfirm(event) {
    this.setData({ newPasswordConfirm: event.detail.value });
  },

  saveProfile() {
    const session = api.getSessionContext();
    const nickname = String(this.data.nickname || "").trim();
    const phone = String(this.data.phone || "").trim();
    if (!nickname) {
      wx.showToast({ title: "昵称不能为空", icon: "none" });
      return;
    }
    if (this.data.savingProfile || this.data.savingPassword) return;
    this.setData({ savingProfile: true, error: "" });
    api.request("/api/auth/profile", {
      method: "PUT",
      data: { nickname, phone },
    })
      .then((result) => {if (!api.isSessionCurrent(session)) return;
        const user = normalizeUser(result.user) || this.data.user;
        this.setData({
          user,
          avatarText: user && user.nickname ? user.nickname.charAt(0) : this.data.avatarText,
          nickname: user && user.nickname ? user.nickname : nickname,
          phone: user && user.phone ? user.phone : phone,
        });
        wx.showToast({ title: "资料已更新", icon: "success" });
      })
      .catch((error) => {if (!api.isSessionCurrent(session)) return;
        if (api.isAuthError(error)) {
          api.clearAuthToken();
          this.returnToMember("登录状态已失效，请重新登录");
          return;
        }
        const message = api.toUserMessage(error, "member");
        this.setData({ error: message });
        wx.showToast({ title: message, icon: "none" });
      })
      .finally(() => { if (!api.isSessionCurrent(session)) return; return this.setData({ savingProfile: false }); });
  },

  changePassword() {
    const session = api.getSessionContext();
    const oldPassword = String(this.data.oldPassword || "");
    const newPassword = String(this.data.newPassword || "");
    const newPasswordConfirm = String(this.data.newPasswordConfirm || "");
    if (oldPassword.length < 6 || newPassword.length < 6) {
      wx.showToast({ title: "密码至少需要6位", icon: "none" });
      return;
    }
    if (newPassword !== newPasswordConfirm) {
      wx.showToast({ title: "两次输入的新密码不一致", icon: "none" });
      return;
    }
    if (this.data.savingProfile || this.data.savingPassword) return;
    this.setData({ savingPassword: true, error: "" });
    api.request("/api/auth/password", {
      method: "PUT",
      data: { old_password: oldPassword, new_password: newPassword },
    })
      .then(() => {if (!api.isSessionCurrent(session)) return;
        api.clearAuthToken();
        const loggedOutSession = api.getSessionContext();
        wx.showModal({
          title: "密码已更新",
          content: "为保护账号安全，请使用新密码重新登录。",
          showCancel: false,
          success: () => { if (!api.isSessionCurrent(loggedOutSession)) return; return wx.switchTab({ url: "/pages/member/index" }); },
        });
      })
      .catch((error) => {if (!api.isSessionCurrent(session)) return;
        if (api.isAuthError(error)) {
          api.clearAuthToken();
          this.returnToMember("登录状态已失效，请重新登录");
          return;
        }
        const message = api.toUserMessage(error, "member");
        this.setData({ error: message });
        wx.showToast({ title: message, icon: "none" });
      })
      .finally(() => { if (!api.isSessionCurrent(session)) return; return this.setData({ savingPassword: false }); });
  },

  deleteAccount() {
    const session = api.getSessionContext();
    wx.showModal({
      title: "确认注销账号",
      content: "账号注销后将立即退出，历史订单和积分记录会保留。确定继续吗？",
      confirmText: "确认注销",
      confirmColor: "#a13b35",
      success: (result) => {if (!api.isSessionCurrent(session)) return;
        if (!result.confirm || this.data.savingProfile || this.data.savingPassword) return;
        this.setData({ savingProfile: true });
        api.request("/api/auth/account", { method: "DELETE" })
          .then(() => {if (!api.isSessionCurrent(session)) return;
            api.clearAuthToken();
            wx.showToast({ title: "账号已注销", icon: "success" });
            const loggedOutSession = api.getSessionContext();
            setTimeout(() => { if (api.isSessionCurrent(loggedOutSession)) wx.switchTab({ url: "/pages/member/index" }); }, 500);
          })
          .catch((error) => {if (!api.isSessionCurrent(session)) return;
            const message = api.toUserMessage(error, "member");
            this.setData({ error: message });
            wx.showToast({ title: message, icon: "none" });
          })
          .finally(() => { if (!api.isSessionCurrent(session)) return; return this.setData({ savingProfile: false }); });
      },
    });
  },
}));
