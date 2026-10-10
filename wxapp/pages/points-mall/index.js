const sessionPage = require("../../utils/session-page");
const api = require("../../utils/api");
const assets = require("../../utils/assets");

function normalizeUser(user) {
  return user && typeof user === "object" ? user : null;
}

function getMonthKey(date = new Date()) {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  return `${year}-${month}`;
}

function getMonthlyPoints(ledger) {
  const monthKey = getMonthKey();
  return (Array.isArray(ledger) ? ledger : []).reduce((total, item) => {
    const createdAt = String(item.created_at || "");
    if (!createdAt.startsWith(monthKey)) return total;
    const change = Number(item.change_points || 0);
    return {
      earned: total.earned + (change > 0 ? change : 0),
      spent: total.spent + (change < 0 ? Math.abs(change) : 0),
    };
  }, { earned: 0, spent: 0 });
}

function normalizeGifts(gifts) {
  return (Array.isArray(gifts) ? gifts : []).map((gift) => ({
    ...gift,
    visual_text: String(gift.name || "礼品").slice(0, 1),
    image_url: assets.rewardImage(gift.id),
  }));
}

Page(sessionPage.withSession({
  data: {
    user: null,
    gifts: [],
    redemptions: [],
    pointsLedger: [],
    pointsRule: "积分 = 消费金额 × 0.1，四舍五入计算，单笔最低 1 分（消费 10 元约得 1 分）",
    loading: true,
    redeemingId: 0,
    redeemResult: null,
    monthlyEarned: 0,
    monthlySpent: 0,
    error: "",
  },

  onShow() {
    this.loadMall();
  },

  onPullDownRefresh() {
    const session = api.getSessionContext();
    this.loadMall().finally(() => { if (!api.isSessionCurrent(session)) return; return wx.stopPullDownRefresh(); });
  },

  loadMall() {
    const session = api.getSessionContext();
    this.setData({ loading: true, error: "" });
    const catalog = api.request("/api/gifts");
    const member = api.getAuthToken() ? api.request("/api/member/summary").catch(error => {if (!api.isSessionCurrent(session) || api.isSessionChanged(error)) throw error;
      if (api.isAuthError(error)) { api.clearAuthToken(); return this.loadMall().then(() => null); }
      else this.setData({error: api.toUserMessage(error, "points")});
      return null;
    }) : Promise.resolve(null);
    return Promise.all([catalog, member])
      .then(([catalogData, memberData]) => {if (!api.isSessionCurrent(session)) return;
        const summary = memberData || {};
        const user = normalizeUser(summary.user);
        const pointsLedger = Array.isArray(summary.points_ledger) ? summary.points_ledger : [];
        const monthlyPoints = getMonthlyPoints(pointsLedger);
        this.setData({
          user,
          gifts: normalizeGifts(catalogData.gifts),
          redemptions: Array.isArray(summary.redemptions) ? summary.redemptions : [],
          pointsLedger,
          monthlyEarned: monthlyPoints.earned,
          monthlySpent: monthlyPoints.spent,
          pointsRule: summary.points_rule || this.data.pointsRule,
        });
      })
      .catch((error) => {if (!api.isSessionCurrent(session)) return;
        this.setData({gifts: []});
        this.setData({ error: api.toUserMessage(error, "points") });
      })
      .finally(() => { if (!api.isSessionCurrent(session)) return; return this.setData({ loading: false }); });
  },

  redeemGift(event) {
    const session = api.getSessionContext();
    if (!this.data.user || !api.getAuthToken()) { this.openLogin(); return; }
    const giftId = Number(event.currentTarget.dataset.id);
    const gift = this.data.gifts.find((item) => item.id === giftId);
    if (!gift || this.data.redeemingId || gift.stock_quantity <= 0) return;
    wx.showModal({
      title: "确认兑换",
      content: `将使用 ${gift.points_cost} 积分兑换${gift.name}，确定继续吗？`,
      confirmText: "确认兑换",
      success: (result) => {if (!api.isSessionCurrent(session)) return;
        if (!result.confirm) return;
        this.setData({ redeemingId: giftId });
        api.request("/api/member/redeem", {
          method: "POST",
          data: { gift_id: giftId },
        })
          .then((summary) => {if (!api.isSessionCurrent(session)) return;
            const nextUser = summary && summary.user;
            this.setData({
              redeemResult: {
                giftName: gift.name,
                pointsCost: gift.points_cost,
                remainingPoints: nextUser ? nextUser.points : Math.max(0, Number(this.data.user.points || 0) - gift.points_cost),
              },
            });
            wx.showToast({ title: "兑换成功", icon: "success" });
            return this.loadMall();
          })
          .catch((error) => { if (!api.isSessionCurrent(session)) return; return wx.showToast({ title: api.toUserMessage(error, "points"), icon: "none" }); })
          .finally(() => { if (!api.isSessionCurrent(session)) return; return this.setData({ redeemingId: 0 }); });
      },
    });
  },

  dismissRedeemResult() {
    this.setData({ redeemResult: null });
  },
  openLogin() { wx.switchTab({url: "/pages/member/index"}); },
  retry() { this.loadMall(); },
}));
