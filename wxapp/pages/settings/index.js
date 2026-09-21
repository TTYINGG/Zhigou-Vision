const api = require("../../utils/api");
const DEFAULT_TARGET_FPS = 11;

function clampTargetFps(value) {
  const parsed = Number(value);
  if (!Number.isFinite(parsed) || parsed <= 0) return DEFAULT_TARGET_FPS;
  return Math.max(10, Math.min(20, Math.round(parsed)));
}

function formatMeasuredFps(value) {
  const parsed = Number(value);
  if (!Number.isFinite(parsed) || parsed <= 0) return "0.0 FPS";
  return `${parsed.toFixed(1)} FPS`;
}

function normalizeVideoStatus(status = {}) {
  const stage = String(status.stage || "offline").toLowerCase();
  const enabled = status.enabled !== false;
  const targetFps = clampTargetFps(
    status.target_fps || status.targetFps || DEFAULT_TARGET_FPS,
  );
  const actualFps = Number(status.actual_fps || status.actualFps || 0);
  return {
    enabled,
    stage,
    targetFps,
    actualFps: Number.isFinite(actualFps) && actualFps > 0 ? actualFps : 0,
  };
}

const VIDEO_STAGE_LABELS = {
  streaming: "传输中",
  connected: "已连接",
  reconnecting: "重连中",
  disconnected: "未连接",
  stopped: "已停止",
  error: "异常",
  offline: "离线",
};

Page({
  data: {
    apiBaseUrl: "",
    savedUrl: "",
    testing: false,
    videoBusy: false,
    result: "",
    resultOk: false,
    videoEnabled: false,
    targetFps: DEFAULT_TARGET_FPS,
    measuredFps: "0.0 FPS",
    videoStatusText: "WiFi 实时画面未连接",
    videoStageText: "未连接",
    deviceStatusText: "未连接",
    portText: "无",
    wifiIpText: "未连接",
    resolutionText: "暂无画面",
    frameSizeText: "0 KB",
    droppedFramesText: "0",
    protocolErrorsText: "0",
    demoModeEnabled: false,
  },

  onShow() {
    api.request('/api/auth/me').then(({user})=>this.setData({canManage:Boolean(user && ['admin','merchant'].includes(user.role))})).catch(()=>this.setData({canManage:false}));
    const savedUrl = api.getBaseUrl();
    const demoModeEnabled = Boolean(wx.getStorageSync("smartCartDemoModeEnabled"));
    this.setData({ apiBaseUrl: savedUrl, savedUrl, demoModeEnabled });
    Promise.all([
      this.loadDeviceStatus(),
      this.loadVideoStatus(),
    ]).catch(() => {});
  },

  updateAddress(event) {
    this.setData({ apiBaseUrl: event.detail.value });
  },

  toggleDemoMode(event) {
    const demoModeEnabled = Boolean(event.detail.value);
    wx.setStorageSync("smartCartDemoModeEnabled", demoModeEnabled);
    this.setData({ demoModeEnabled });
    wx.showToast({
      title: demoModeEnabled ? "演示模式已开启" : "演示模式已关闭",
      icon: "none",
    });
  },

  openDemoTools() {
    if (!this.data.demoModeEnabled) {
      wx.showToast({ title: "请先开启演示模式", icon: "none" });
      return;
    }
    wx.navigateTo({ url: "/pages/demo/index" });
  },

  saveAddress() {
    try {
      const savedUrl = api.setBaseUrl(this.data.apiBaseUrl);
      this.setData({
        apiBaseUrl: savedUrl,
        savedUrl,
        result: "服务器地址已保存",
        resultOk: true,
      });
      wx.showToast({ title: "已保存", icon: "success" });
      return true;
    } catch (error) {
      const message = api.toUserMessage(error, "settings");
      this.setData({ result: message, resultOk: false });
      wx.showToast({ title: message, icon: "none" });
      return false;
    }
  },

  loadDeviceStatus() {
    return api.request("/api/state", { timeout: 4000 })
      .then((state) => {
        const device = state.device || {};
        const wifiConnected = Boolean(device.wifi_connected && device.wifi_ip);
        this.setData({
          deviceStatusText: device.connected ? "已连接" : "未连接",
          portText: device.port || "无",
          wifiIpText: wifiConnected ? device.wifi_ip : "未连接",
        });
      })
      .catch((error) => {
        this.setData({
          deviceStatusText: api.toUserMessage(error, "device"),
          portText: "无",
          wifiIpText: "未连接",
        });
      });
  },

  loadVideoStatus() {
    return api.request("/api/video/status", { timeout: 4000 })
      .then((status) => {
        const normalized = normalizeVideoStatus(status);
        const width = Number(status.width);
        const height = Number(status.height);
        const byteSize = Number(status.byte_size || 0);
        const dropped = Number(status.dropped_frames || 0);
        const protocolErrors = Number(status.protocol_errors || 0)
          + Number(status.crc_errors || 0)
          + Number(status.jpeg_content_errors || 0)
          + Number(status.jpeg_marker_errors || 0);
        const stageLabel = VIDEO_STAGE_LABELS[normalized.stage] || "连接中";
        this.setData({
          videoEnabled: normalized.enabled,
          targetFps: normalized.targetFps,
          measuredFps: formatMeasuredFps(normalized.actualFps),
          videoStageText: stageLabel,
          videoStatusText: normalized.enabled
            ? `WiFi 画面：${stageLabel}`
            : "WiFi 画面已停止",
          resolutionText: width > 0 && height > 0 ? `${width} × ${height}` : "暂无画面",
          frameSizeText: byteSize > 0 ? `${(byteSize / 1024).toFixed(1)} KB` : "0 KB",
          droppedFramesText: Number.isFinite(dropped) ? String(dropped) : "0",
          protocolErrorsText: Number.isFinite(protocolErrors) ? String(protocolErrors) : "0",
        });
      })
      .catch((error) => {
        this.setData({
          measuredFps: "0.0 FPS",
          videoStageText: "未连接",
          videoStatusText: api.toUserMessage(error, "video"),
          resolutionText: "暂无画面",
          frameSizeText: "0 KB",
        });
      });
  },

  sendVideoControl(command, value) {
    if (this.data.videoBusy || !this.saveAddress()) return Promise.resolve(false);

    const payload = { command };
    if (typeof value === "number") payload.target_fps = value;

    this.setData({
      videoBusy: true,
      result: "正在更新视频设置",
      resultOk: false,
    });

    return api.request("/api/video/control", {
      method: "POST",
      data: payload,
      timeout: 4000,
    })
      .then(() => this.loadVideoStatus())
      .then(() => {
        this.setData({
          result: "视频设置已更新",
          resultOk: true,
        });
        wx.showToast({ title: "已更新", icon: "success" });
        return true;
      })
      .catch((error) => {
        const message = api.toUserMessage(error, "video");
        this.setData({ result: message, resultOk: false });
        wx.showToast({ title: message, icon: "none" });
        return false;
      })
      .finally(() => this.setData({ videoBusy: false }));
  },

  toggleVideoEnabled(event) {
    const nextEnabled = !!event.detail.value;
    this.setData({ videoEnabled: nextEnabled });
    this.sendVideoControl(nextEnabled ? "START" : "STOP")
      .then((ok) => {
        if (!ok) this.loadVideoStatus();
      });
  },

  changeTargetFps(event) {
    const nextFps = clampTargetFps(event.detail.value);
    this.setData({ targetFps: nextFps });
    this.sendVideoControl("TARGET_FPS", nextFps)
      .then((ok) => {
        if (!ok) this.loadVideoStatus();
      });
  },

  testConnection() {
    if (this.data.testing || !this.saveAddress()) return;
    this.setData({
      testing: true,
      result: "正在测试连接",
      resultOk: false,
    });

    api.request("/api/state", { timeout: 4000 })
      .then((state) => {
        const build = state.server && state.server.build_id
          ? state.server.build_id
          : "服务器可访问";
        this.setData({ result: `连接成功：${build}`, resultOk: true });
        wx.showToast({ title: "连接成功", icon: "success" });
      })
      .catch((error) => {
        const message = api.toUserMessage(error, "settings");
        this.setData({ result: message, resultOk: false });
        wx.showToast({ title: message, icon: "none" });
      })
      .finally(() => this.setData({ testing: false }));
  },
});
