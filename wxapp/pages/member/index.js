const sessionPage = require("../../utils/session-page");
const api = require("../../utils/api");

function normalizeUser(user) {
  return user && typeof user === "object" ? user : null;
}

Page(sessionPage.withSession({
  data: {
    user: null,
    avatarText: "会",
    loggedIn: false,
    authMode: "login",
    identifier: "",
    nickname: "",
    phone: "",
    password: "",
    confirmPassword: "",
    registerUsername: "",
    pointsLedger: [],
    pointsRule: "积分 = 消费金额 × 0.1，四舍五入计算，单笔最低 1 分（消费 10 元约得 1 分）",
    loading: true,
    saving: false,
    error: "",
  },

  onShow() {
    this.loadMember();
  },

  onPullDownRefresh() {
    const session = api.getSessionContext();
    this.loadMember().finally(() => { if (!api.isSessionCurrent(session)) return; return wx.stopPullDownRefresh(); });
  },

  loadMember() {
    const session = api.getSessionContext();
    this.setData({ loading: true, error: "" });
    return api.request("/api/auth/me")
      .then((identity) => {if (!api.isSessionCurrent(session)) return;
        const user = normalizeUser(identity.user);
        const hasToken = Boolean(api.getAuthToken());
        const loggedIn = Boolean(hasToken && user);
        this.setData({
          user: loggedIn ? user : null,
          avatarText: loggedIn && user.nickname ? user.nickname.charAt(0) : "会",
          loggedIn,
          nickname: loggedIn ? user.nickname || "" : "",
          phone: loggedIn ? user.phone || "" : "",
        });
        if (!loggedIn) return null;
        return api.request("/api/member/summary").then((summary) => {if (!api.isSessionCurrent(session)) return;
          const member = normalizeUser(summary.user) || user;
          this.setData({
            user: member,
            avatarText: member.nickname ? member.nickname.charAt(0) : "会",
            nickname: member.nickname || "",
            phone: member.phone || "",
            pointsRule: summary.points_rule || this.data.pointsRule,
            pointsLedger: Array.isArray(summary.points_ledger) ? summary.points_ledger.slice(0, 3) : [],
          });
        });
      })
      .catch((error) => {if (!api.isSessionCurrent(session)) return;
        this.setData({ error: api.toUserMessage(error, "member") });
      })
      .finally(() => { if (!api.isSessionCurrent(session)) return; return this.setData({ loading: false }); });
  },

  updateNickname(event) {
    this.setData({ nickname: event.detail.value });
  },

  updateIdentifier(event) {
    this.setData({ identifier: event.detail.value });
  },

  updatePhone(event) {
    this.setData({ phone: event.detail.value });
  },

  updatePassword(event) {
    this.setData({ password: event.detail.value });
  },

  updateConfirmPassword(event) {
    this.setData({ confirmPassword: event.detail.value });
  },

  updateRegisterUsername(event) {
    this.setData({ registerUsername: event.detail.value });
  },

  switchAuthMode(event) {
    const mode = event.currentTarget.dataset.mode;
    if (mode !== "login" && mode !== "register") return;
    this.setData({ authMode: mode, error: "", password: "", confirmPassword: "" });
  },

  login() {
    const session = api.getSessionContext();
    const identifier = String(this.data.identifier || "").trim();
    const password = String(this.data.password || "");
    if (!identifier) {
      wx.showToast({ title: "请输入账号名或手机号", icon: "none" });
      return;
    }
    if (password.length < 6) {
      wx.showToast({ title: "密码至少需要6位", icon: "none" });
      return;
    }
    if (this.data.saving) return;
    this.setData({ saving: true, error: "" });
    api.request("/api/auth/login", {
      method: "POST",
      data: { identifier, password },
    })
      .then((result) => {if (!api.isSessionCurrent(session)) return;
        api.setAuthToken(result.token);
        wx.showToast({ title: "登录成功", icon: "success" });
        return this.loadMember();
      })
      .catch((error) => {if (!api.isSessionCurrent(session)) return;
        if (error && error.code === "ACCOUNT_DISABLED" && error.data && error.data.can_re_register) {
          wx.showModal({
            title: "账号已停用",
            content: "是否使用原账号信息重新注册一个新账号？历史订单仍会保留。",
            confirmText: "重新注册",
            success: (result) => {if (!api.isSessionCurrent(session)) return;
              if (!result.confirm) return;
              const looksLikePhone = /^\d{6,30}$/.test(identifier);
              this.setData({
                authMode: "register",
                registerUsername: looksLikePhone ? "" : identifier,
                phone: looksLikePhone ? identifier : "",
                error: "已切换到重新注册，请补充注册信息",
              });
            },
          });
          return;
        }
        const message = api.toUserMessage(error, "member");
        this.setData({ error: message });
        wx.showToast({ title: message, icon: "none" });
      })
      .finally(() => { if (!api.isSessionCurrent(session)) return; return this.setData({ saving: false }); });
  },

  register() {
    const session = api.getSessionContext();
    const username = String(this.data.registerUsername || "").trim();
    const nickname = String(this.data.nickname || "").trim();
    const phone = String(this.data.phone || "").trim();
    const password = String(this.data.password || "");
    const confirmPassword = String(this.data.confirmPassword || "");
    if (!username || !nickname) {
      wx.showToast({ title: "请填写账号名和昵称", icon: "none" });
      return;
    }
    if (password.length < 6) {
      wx.showToast({ title: "密码至少需要6位", icon: "none" });
      return;
    }
    if (password !== confirmPassword) {
      wx.showToast({ title: "两次输入的密码不一致", icon: "none" });
      return;
    }
    if (this.data.saving) return;
    this.setData({ saving: true, error: "" });
    api.request("/api/auth/register", {
      method: "POST",
      data: { username, nickname, password, phone },
    })
      .then((result) => {if (!api.isSessionCurrent(session)) return;
        api.setAuthToken(result.token);
        wx.showToast({ title: "注册成功", icon: "success" });
        return this.loadMember();
      })
      .catch((error) => {if (!api.isSessionCurrent(session)) return;
        const message = api.toUserMessage(error, "member");
        this.setData({ error: message });
        wx.showToast({ title: message, icon: "none" });
      })
      .finally(() => { if (!api.isSessionCurrent(session)) return; return this.setData({ saving: false }); });
  },

  logout() {
    const session = api.getSessionContext();
    wx.showModal({
      title: "退出当前账号",
      content: "退出后仍可浏览商品和积分礼品，购物与兑换需要登录。",
      success: async (result) => {if (!api.isSessionCurrent(session)) return;
        if (!result.confirm) return;
        try { await sessionPage.awaitCurrent(session, api.request('/api/auth/logout', {method:'POST'})); }
        catch (error) {if (!api.isSessionCurrent(session)) return; wx.showToast({title:'退出失败，请检查连接后重试',icon:'none'}); return; }
        api.clearAuthToken();
        this.setData({
          user: null,
          avatarText: "会",
          loggedIn: false,
          nickname: "",
          phone: "",
          password: "",
          confirmPassword: "",
          registerUsername: "",
          pointsLedger: [],
        });
        wx.showToast({ title: "已退出", icon: "none" });
      },
    });
  },

  openSettings() {
    wx.navigateTo({ url: "/pages/settings/index" });
  },
  openMerchant() { wx.navigateTo({url:'/pages/merchant/index'}); },

  openProfileEditor() {
    wx.navigateTo({ url: "/pages/member-edit/index" });
  },

  openPointsMall() {
    wx.navigateTo({ url: "/pages/points-mall/index" });
  },
}));
