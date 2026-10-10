const sessionPage = require("../../utils/session-page");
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

Page(sessionPage.withSession({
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
    videoStageText: "尚未检测",
    deviceStatusText: "尚未检测",
    portText: "—",
    wifiIpText: "未连接",
    resolutionText: "暂无画面",
    frameSizeText: "0 KB",
    droppedFramesText: "0",
    protocolErrorsText: "0",
    deviceErrorText: "",
    demoModeEnabled: false,
    needsLogin: true,
    canManage: false,
  },

  onShow() {
    const savedUrl = api.getBaseUrl();
    const demoModeEnabled = Boolean(wx.getStorageSync("smartCartDemoModeEnabled"));
    this.setData({ apiBaseUrl: savedUrl, savedUrl, demoModeEnabled });
    if (!savedUrl) {
      this.setData({ canManage: false, deviceStatusText: "等待设置服务器地址", videoStatusText: "等待设置服务器地址" });
      return;
    }
    this.refreshSession();
    this.loadDeviceStatus();
  },

  refreshSession() {
    const session = api.getSessionContext();
    if (!api.getAuthToken()) {
      this.setData({ needsLogin: true, canManage: false });
      return Promise.resolve();
    }
    return api.request('/api/auth/me').then(({ user }) => {if (!api.isSessionCurrent(session)) return;
      if (!user) api.clearAuthToken();
      this.setData({ needsLogin: !user, canManage: Boolean(user && ['admin', 'merchant'].includes(user.role)) });
    }).catch(() => { if (!api.isSessionCurrent(session)) return; return this.setData({ needsLogin: true, canManage: false }); });
  },

  openLogin() { api.openMemberCenter(); },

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

  loadDeviceStatus(health) {
    const session = api.getSessionContext();
    return (health ? Promise.resolve(health) : api.request("/api/health", { timeout: 4000 }))
      .then((status) => {if (!api.isSessionCurrent(session)) return;
        if (status.hardware) return this.applyHardwareStatus(status.hardware);
        if (api.getAuthToken()) {
          return api.request("/api/state", { timeout: 4000 }).then((state) => {if (!api.isSessionCurrent(session)) return;
            this.applyHardwareStatus(state);
            return this.loadVideoStatus();
          });
        }
        this.setData({ deviceStatusText: "请重启后端以读取设备诊断", videoStageText: "尚未检测" });
      }).catch((error) => {if (!api.isSessionCurrent(session)) return;
        this.setData({ deviceStatusText: api.toUserMessage(error, "device"),
          portText: "—", videoStageText: "状态读取失败", resolutionText: "未知", frameSizeText: "—" });
      });
  },

  applyHardwareStatus(hardware) {
    const device = hardware.device || {};
    const serial = hardware.serial_reader || {};
    this.cameraStatus = hardware.camera || {};
    this.wifiVideoStatus = hardware.video || {};
    this.setData({
      deviceStatusText: device.connected ? "已连接" : "未连接",
      portText: device.port || serial.active_port || serial.configured_port || "无",
      wifiIpText: device.wifi_connected && device.wifi_ip ? device.wifi_ip : "未连接（USB 可独立使用）",
      deviceErrorText: device.error || "",
    });
    this.renderVideoDetails();
  },

  renderVideoDetails() {
    const wifi = this.wifiVideoStatus || {};
    const camera = this.cameraStatus || {};
    const normalized = normalizeVideoStatus(wifi);
    const wifiActive = wifi.connected && wifi.available && !wifi.stale;
    const usbActive = camera.available && !camera.stale;
    const selected = wifiActive ? wifi : camera;
    const stage = wifiActive ? "WiFi 传输中" : usbActive ? "USB 传输中"
      : camera.available ? "USB 画面已中断" : "等待设备发送画面";
    const width = Number(selected.width);
    const height = Number(selected.height);
    const size = Number(selected.byte_size || 0);
    this.setData({
      videoEnabled: normalized.enabled,
      targetFps: normalized.targetFps,
      videoStatusText: `WiFi 画面：${VIDEO_STAGE_LABELS[normalized.stage] || "连接中"}`,
      wifiVideoStageText: VIDEO_STAGE_LABELS[normalized.stage] || "连接中",
      wifiMeasuredFps: formatMeasuredFps(normalized.actualFps),
      videoStageText: stage,
      measuredFps: formatMeasuredFps(wifiActive ? normalized.actualFps : usbActive ? camera.fps : 0),
      resolutionText: width > 0 && height > 0 ? `${width} × ${height}` : "暂无画面",
      frameSizeText: size > 0 ? `${(size / 1024).toFixed(1)} KB` : "0 KB",
      droppedFramesText: String(Number(selected.dropped_frames || 0)),
      protocolErrorsText: String(Number(selected.protocol_errors || 0) + Number(selected.crc_errors || 0)
        + Number(selected.jpeg_content_errors || 0) + Number(selected.jpeg_marker_errors || 0)),
    });
  },

  loadVideoStatus() {
    const session = api.getSessionContext();
    return api.request("/api/video/status", { timeout: 4000 }).then((status) => {if (!api.isSessionCurrent(session)) return;
      this.wifiVideoStatus = status;
      this.renderVideoDetails();
    });
  },

  sendVideoControl(command, value) {
    const session = api.getSessionContext();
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
      .then(() => { if (!api.isSessionCurrent(session)) return; return this.loadVideoStatus(); })
      .then(() => {if (!api.isSessionCurrent(session)) return;
        this.setData({
          result: "视频设置已更新",
          resultOk: true,
        });
        wx.showToast({ title: "已更新", icon: "success" });
        return true;
      })
      .catch((error) => {if (!api.isSessionCurrent(session)) return;
        const message = api.toUserMessage(error, "video");
        this.setData({ result: message, resultOk: false });
        wx.showToast({ title: message, icon: "none" });
        return false;
      })
      .finally(() => { if (!api.isSessionCurrent(session)) return; return this.setData({ videoBusy: false }); });
  },

  toggleVideoEnabled(event) {
    const session = api.getSessionContext();
    const nextEnabled = !!event.detail.value;
    this.setData({ videoEnabled: nextEnabled });
    this.sendVideoControl(nextEnabled ? "START" : "STOP")
      .then((ok) => {if (!api.isSessionCurrent(session)) return;
        if (!ok) this.loadVideoStatus();
      });
  },

  changeTargetFps(event) {
    const session = api.getSessionContext();
    const nextFps = clampTargetFps(event.detail.value);
    this.setData({ targetFps: nextFps });
    this.sendVideoControl("TARGET_FPS", nextFps)
      .then((ok) => {if (!api.isSessionCurrent(session)) return;
        if (!ok) this.loadVideoStatus();
      });
  },

  testConnection() {
    if (this.data.testing || !this.saveAddress()) return;
    const session = api.getSessionContext();
    this.setData({
      testing: true,
      result: "正在测试连接",
      resultOk: false,
    });

    api.request("/api/health", { timeout: 4000 })
      .then((state) => {if (!api.isSessionCurrent(session)) return;
        const build = state.server && state.server.build_id
          ? state.server.build_id
          : "服务器可访问";
        this.setData({ result: `服务器连接成功：${build}`, resultOk: true });
        this.loadDeviceStatus(state);
        this.refreshSession();
        wx.showToast({ title: "服务器连接成功", icon: "success" });
      })
      .catch((error) => {if (!api.isSessionCurrent(session)) return;
        const message = api.toUserMessage(error, "settings");
        this.setData({ result: message, resultOk: false });
        wx.showToast({ title: message, icon: "none" });
      })
      .finally(() => { if (!api.isSessionCurrent(session)) return; return this.setData({ testing: false }); });
  },
}));
