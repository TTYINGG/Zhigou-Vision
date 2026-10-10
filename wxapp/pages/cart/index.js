const sessionPage = require("../../utils/session-page");
const api = require("../../utils/api");
const assets = require("../../utils/assets");
const orderCache = require("../../utils/order-cache");

const mutationPaths = {
  decrement: "/decrement",
  remove: "/remove",
};

const EMPTY_CART = { items: [], item_count: 0, total_display: "¥0.00" };
const STATE_LOOP_DELAY = 1000;
const VIDEO_DEFAULT_TARGET_FPS = 11;
const VIDEO_MIN_FRAME_INTERVAL_MS = 50;
const VIDEO_DECODE_TIMEOUT_MS = 1500;
const VIDEO_BACKOFF_DELAYS = [250, 500, 1000, 2000, 4000];
const VIDEO_STAGE_STYLES = {
  loading: "is-loading",
  offline: "is-offline",
  reconnecting: "is-reconnecting",
  streaming: "is-streaming",
};

function getBackoffDelay(failureCount) {
  const index = Math.max(0, Math.min(failureCount, VIDEO_BACKOFF_DELAYS.length - 1));
  return VIDEO_BACKOFF_DELAYS[index];
}

function clampFps(value, fallback) {
  const parsed = Number(value);
  if (!Number.isFinite(parsed) || parsed <= 0) return fallback;
  return Math.max(1, Math.min(20, Math.round(parsed)));
}

function formatMeasuredFps(value) {
  const parsed = Number(value);
  if (!Number.isFinite(parsed) || parsed <= 0) return "0.0 FPS";
  return `${parsed.toFixed(1)} FPS`;
}

function getVideoFrameIntervalMs(targetFps) {
  const fps = clampFps(targetFps, VIDEO_DEFAULT_TARGET_FPS);
  return Math.max(VIDEO_MIN_FRAME_INTERVAL_MS, Math.round(1000 / fps));
}

function getVideoLoopDelay(cycleStartedAt, targetFps = VIDEO_DEFAULT_TARGET_FPS, nowMs = Date.now()) {
  const frameIntervalMs = getVideoFrameIntervalMs(targetFps);
  const startedAt = Number(cycleStartedAt);
  const elapsed = Number.isFinite(startedAt) && startedAt > 0
    ? Math.max(0, nowMs - startedAt)
    : frameIntervalMs;
  return Math.max(0, frameIntervalMs - elapsed);
}

function getResponseHeader(headers, name) {
  const expectedName = String(name || "").toLowerCase();
  const source = headers && typeof headers === "object" ? headers : {};
  const matchingKey = Object.keys(source).find((key) => key.toLowerCase() === expectedName);
  return matchingKey ? source[matchingKey] : undefined;
}

function normalizeFrameSequence(value, fallback) {
  const parsed = Number(value);
  if (Number.isFinite(parsed) && parsed > 0 && parsed <= 0xFFFFFFFF) {
    return Math.floor(parsed);
  }
  return fallback;
}

function createCheckoutToken() {
  return `wx-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
}

function normalizeVideoStatus(payload = {}) {
  const stage = String(payload.stage || "loading").toLowerCase();
  const targetFps = clampFps(
    payload.target_fps || payload.targetFps,
    VIDEO_DEFAULT_TARGET_FPS,
  );
  const actualFps = Number(payload.actual_fps || payload.actualFps || 0);
  const rawSequence = Number(payload.sequence);
  const sequence = Number.isFinite(rawSequence) && rawSequence >= 0 ? rawSequence : 0;
  const rawConnectionGeneration = Number(
    payload.connection_generation || payload.connectionGeneration || 0,
  );
  const connectionGeneration = Number.isFinite(rawConnectionGeneration)
    && rawConnectionGeneration >= 0
    ? Math.floor(rawConnectionGeneration)
    : 0;
  const enabled = payload.enabled !== false;
  const stale = Boolean(payload.stale);
  const error = payload.error ? String(payload.error) : "";

  let uiStage = "loading";
  if (!enabled || stage === "offline" || stage === "disconnected" || stage === "stopped") {
    uiStage = "offline";
  } else if (stage === "reconnecting" || stale) {
    uiStage = "reconnecting";
  } else if ((stage === "connected" || stage === "streaming") && sequence > 0) {
    uiStage = "streaming";
  }

  return {
    enabled,
    stage,
    uiStage,
    sequence,
    connectionGeneration,
    targetFps,
    actualFps: Number.isFinite(actualFps) && actualFps > 0 ? actualFps : 0,
    stale,
    error,
  };
}

function isSystemOnline(device = {}, videoStatus = {}) {
  return Boolean(
    device.connected
    || device.responsive
    || videoStatus.uiStage === "streaming"
  );
}

function getRecognitionStatusText(state = {}, device = {}, cart = {}) {
  const message = String(state.message || "");
  const items = Array.isArray(cart.items) ? cart.items : [];
  if (/Added|加入|updated|更新/i.test(message)) return "刚刚识别到商品，购物车已更新";
  if (items.length) return "识别服务已就绪，可继续放入商品";
  if (device.inference_ok) return "识别服务已就绪，请将商品放入画面";
  if (device.connected || device.responsive) return "设备已连接，正在等待识别服务";
  return "等待智能识别终端连接";
}

function withCartImages(cart) {
  const value = cart && typeof cart === "object" ? cart : EMPTY_CART;
  return { ...value, items: (Array.isArray(value.items) ? value.items : []).map(assets.withProductImage) };
}

function getShoppingFlowState(device = {}, cart = {}) {
  const hasItems = Array.isArray(cart.items) && cart.items.length > 0;
  if (hasItems) {
    return { stage: 2, hint: "商品已加入购物车，确认后即可结算" };
  }
  if (!device.connected && !device.responsive) {
    return { stage: 0, hint: "请先连接智能识别终端" };
  }
  if (!device.inference_ok) {
    return { stage: 1, hint: "识别服务准备中，请稍候" };
  }
  return { stage: 1, hint: "请将商品放入画面，识别成功后会自动加入购物车" };
}

function getVideoPlaceholderCopy(stage, hasFallback) {
  if (hasFallback) {
    return { title: "备用画面已就绪", note: "WiFi 实时画面正在恢复，识别服务仍可继续工作" };
  }
  if (stage === "offline") {
    return { title: "暂时无法获取实时画面", note: "请检查智能购物设备连接" };
  }
  if (stage === "reconnecting") {
    return { title: "正在恢复实时画面", note: "请稍候，识别服务会自动重试" };
  }
  if (stage === "streaming") {
    return { title: "正在准备实时画面", note: "商品进入识别区域后会自动加入购物车" };
  }
  return { title: "正在连接实时画面", note: "请稍候，正在检查智能购物设备" };
}

Page(sessionPage.withSession({
  goBack() { wx.switchTab({ url: "/pages/home/index" }); },
  openGuide() { wx.navigateTo({ url: "/pages/guide/index" }); },
  openTask() { wx.navigateTo({ url: "/pages/task-assistant/index" }); },
  data: {
    hardwareEnabled: false,
    deviceBinding: "unbound",
    deviceBindingText: "正在读取识别设备状态",
    deviceBindingBusy: false,
    connected: false,
    deviceText: "设备连接中",
    portText: "",
    deviceHealthText: "设备等待响应",
    inferenceText: "识别准备中",
    wifiIpText: "WiFi 未连接",
    videoMetricsText: "画面连接中",
    modeText: "购物模式",
    messageText: "正在连接购物车服务",
    recognitionStatusText: "等待智能识别终端连接",
    estimatedPointsText: "结算后获得积分",
    checkoutPointsText: "结算后获得积分",
    flowStage: 0,
    flowHint: "请先连接智能识别终端",
    cart: EMPTY_CART,
    statusText: "正在连接购物车服务",
    loading: false,
    mutationBusy: false,
    voiceText: "",
    voiceReply: "",
    voiceStatusText: "可输入文字查询或操作指令",
    voiceBusy: false,
    voiceConfirmationToken: "",
    voiceConfirmationRequired: false,
    recording: false,
    videoUrl: "",
    videoUrlA: "",
    videoUrlB: "",
    videoSequenceA: 0,
    videoSequenceB: 0,
    videoGenerationA: 0,
    videoGenerationB: 0,
    activeVideoSlot: "",
    pendingVideoSlot: "",
    videoMode: "loading",
    videoStage: "loading",
    videoStageClass: VIDEO_STAGE_STYLES.loading,
    videoStageLabel: "连接中",
    videoStatusText: "正在检查实时画面",
    videoPlaceholderText: "正在连接实时画面",
    videoPlaceholderTitle: "正在连接实时画面",
    videoPlaceholderNote: "请稍候，正在检查智能购物设备",
    videoModeLabel: "实时画面",
    videoFpsText: "0.0 FPS",
    videoError: "",
    pendingVideoSequence: 0,
    pendingVideoGeneration: 0,
    videoExpanded: false,
    voiceExpanded: false,
  },

  onLoad() {
    this.visible = false;
    this.visibilityToken = 0;
    this.videoGeneration = 0;
    this.stateTimer = null;
    this.videoTimer = null;
    this.videoDecodeTimer = null;
    this.stateLoopInFlight = false;
    this.videoStatusInFlight = false;
    this.stateLoopRestartPending = false;
    this.videoLoopRestartPending = false;
    this.videoRequestPending = false;
    this.pendingVideoSequence = 0;
    this.pendingVideoGeneration = 0;
    this.pendingVideoCycleStartedAt = 0;
    this.loadedVideoSequence = 0;
    this.videoConnectionGeneration = 0;
    this.activeVideoSlot = "";
    this.pendingVideoSlot = "";
    this.usbFrameRequestPending = false;
    this.usbLoadedSequence = 0;
    this.stateFailureCount = 0;
    this.videoFailureCount = 0;
    this.stateBarrier = 0;
    this.lastCameraState = {};
    this.lastDeviceState = {};
    this.latestVideoStatus = normalizeVideoStatus();
    this.voiceGeneration = 0;
    this.recordingActive = false;
    this.recorderManager = null;
    this.voiceAudioContext = null;
    this.recordingSubmit = false;
    this.checkoutToken = "";
  },

  onSessionReset() {
    this.pendingMutation = false;
    this.stopPollingLoops();
    this.stopVideoLoop();
    this.voiceGeneration = (this.voiceGeneration || 0) + 1;
    this.stopVoiceRecording({ submit: false });
    this.recordingSubmit = false;
    this.pauseVoiceReply({ destroy: true });
    this.stateLoopInFlight = false;
    this.videoStatusInFlight = false;
    this.stateLoopRestartPending = false;
    this.videoLoopRestartPending = false;
    this.stateFailureCount = 0;
    this.videoFailureCount = 0;
    this.stateBarrier = (this.stateBarrier || 0) + 1;
    this.lastCameraState = {};
    this.lastDeviceState = {};
    this.latestVideoStatus = normalizeVideoStatus();
    this.loadedVideoSequence = 0;
    this.usbLoadedSequence = 0;
    this.videoConnectionGeneration = 0;
    this.activeVideoSlot = "";
    this.checkoutToken = "";
    if (this.visible) this.onShow();
  },

  onShow() {
    const session = api.getSessionContext();
    this.visible = true;
    this.visibilityToken += 1;
    this.videoGeneration += 1;
    this.voiceGeneration += 1;
    this.stopPollingLoops({ bumpToken: false });
    this.stopVideoLoop({ bumpGeneration: false });
    this.setData({ loading: true, mutationBusy: Boolean(this.pendingMutation) });
    return Promise.all([
      this.refreshState({ immediate: true }),
      this.loadVideoStatus({ immediate: true }),
    ]).finally(() => {if (!api.isSessionCurrent(session)) return;
      if (!this.isVisibleTokenActive(this.visibilityToken)) return;
      this.setData({ loading: false });
    });
  },

  onHide() {
    this.setData({
      recording: false,
      voiceBusy: false,
      voiceConfirmationToken: "",
      voiceConfirmationRequired: false,
    });
    this.visible = false;
    this.voiceGeneration += 1;
    this.stopVoiceRecording({ submit: false });
    this.pauseVoiceReply();
    this.stopPollingLoops();
    this.stopVideoLoop();
  },

  onUnload() {
    this.visible = false;
    this.voiceGeneration += 1;
    this.stopVoiceRecording({ submit: false });
    this.pauseVoiceReply({ destroy: true });
    this.stopPollingLoops();
    this.stopVideoLoop();
  },

  onPullDownRefresh() {
    const session = api.getSessionContext();
    Promise.all([
      this.refreshState({ immediate: true }),
      this.loadVideoStatus({ immediate: true }),
    ]).finally(() => { if (!api.isSessionCurrent(session)) return; return wx.stopPullDownRefresh(); });
  },

  isVisibleTokenActive(token) {
    return this.visible && token === this.visibilityToken;
  },

  isVideoLoopActive(token, generation) {
    return this.isVisibleTokenActive(token) && generation === this.videoGeneration;
  },

  isVoiceActive(generation) {
    return this.visible && generation === this.voiceGeneration;
  },

  stopPollingLoops(options = {}) {
    if (this.stateTimer) clearTimeout(this.stateTimer);
    this.stateTimer = null;
    this.stateLoopRestartPending = false;
    if (options.bumpToken !== false) this.visibilityToken += 1;
  },

  stopVideoLoop(options = {}) {
    if (this.videoTimer) clearTimeout(this.videoTimer);
    this.videoTimer = null;
    this.clearVideoDecodeWatchdog();
    this.videoLoopRestartPending = false;
    this.videoRequestPending = false;
    this.pendingVideoSequence = 0;
    this.pendingVideoGeneration = 0;
    this.pendingVideoCycleStartedAt = 0;
    this.pendingVideoSlot = "";
    if (options.bumpGeneration !== false) this.videoGeneration += 1;
    this.usbFrameRequestPending = false;
    this.setData({
      pendingVideoSequence: 0,
      pendingVideoGeneration: 0,
      pendingVideoSlot: "",
    });
  },

  scheduleStateLoop(delay = STATE_LOOP_DELAY, token = this.visibilityToken) {
    if (this.stateTimer) clearTimeout(this.stateTimer);
    if (!this.isVisibleTokenActive(token)) return;
    this.stateTimer = setTimeout(() => {
      this.stateTimer = null;
      this.refreshState({ token });
    }, delay);
  },

  scheduleVideoLoop(delay, token = this.visibilityToken, generation = this.videoGeneration) {
    if (this.videoTimer) clearTimeout(this.videoTimer);
    if (!this.isVideoLoopActive(token, generation)) return;
    delay = Math.min(Math.max(delay, 0), 4000);
    this.videoTimer = setTimeout(() => {
      this.videoTimer = null;
      this.loadVideoStatus({ token, generation });
    }, delay);
  },

  refreshState(options = {}) {
    const session = api.getSessionContext();
    const token = options.token || this.visibilityToken;
    if (!this.isVisibleTokenActive(token)) return Promise.resolve();
    if (this.stateLoopInFlight) {
      this.stateLoopRestartPending = true;
      return Promise.resolve();
    }
    if (this.data.mutationBusy) {
      if (!options.immediate) this.scheduleStateLoop(STATE_LOOP_DELAY, token);
      return Promise.resolve();
    }

    const barrier = this.stateBarrier;
    let nextDelay = STATE_LOOP_DELAY;
    const task = () => api.request("/api/state");

    this.stateLoopInFlight = true;
    return Promise.resolve(task())
      .then((state) => {if (!api.isSessionCurrent(session)) return;
        if (!this.isVisibleTokenActive(token)) return;
        if (barrier !== this.stateBarrier || this.data.mutationBusy) return;
        this.stateFailureCount = 0;
        this.applyState(state);
        nextDelay = STATE_LOOP_DELAY;
      })
      .catch((error) => {if (!api.isSessionCurrent(session)) return;
        if (!this.isVisibleTokenActive(token)) return;
        nextDelay = getBackoffDelay(this.stateFailureCount);
        this.stateFailureCount += 1;
        this.showError(error);
      })
      .finally(() => {if (!api.isSessionCurrent(session)) return;
        this.stateLoopInFlight = false;
        if (this.stateLoopRestartPending) {
          this.stateLoopRestartPending = false;
          if (this.visible) this.scheduleStateLoop(0, this.visibilityToken);
          return;
        }
        if (!this.isVisibleTokenActive(token)) return;
        this.scheduleStateLoop(nextDelay, token);
      });
  },

  loadVideoStatus(options = {}) {
    const session = api.getSessionContext();
    const token = options.token || this.visibilityToken;
    const generation = options.generation || this.videoGeneration;
    if (!this.isVideoLoopActive(token, generation)) return Promise.resolve();
    if (this.videoStatusInFlight) {
      this.videoLoopRestartPending = true;
      return Promise.resolve();
    }
    if (this.videoRequestPending) return Promise.resolve();

    const cycleStartedAt = Date.now();
    let nextDelay = null;
    const task = () => api.request("/api/video/status");

    this.videoStatusInFlight = true;
    return Promise.resolve(task())
      .then((status) => {if (!api.isSessionCurrent(session)) return;
        if (!this.isVideoLoopActive(token, generation)) return;
        this.videoFailureCount = 0;
        const result = this.applyVideoStatus(status, generation, cycleStartedAt);
        nextDelay = result.nextDelay;
      })
      .catch((error) => {if (!api.isSessionCurrent(session)) return;
        if (!this.isVideoLoopActive(token, generation)) return;
        nextDelay = getBackoffDelay(this.videoFailureCount);
        this.videoFailureCount += 1;
        this.applyVideoFailure(error);
      })
      .finally(() => {if (!api.isSessionCurrent(session)) return;
        this.videoStatusInFlight = false;
        if (this.videoLoopRestartPending) {
          this.videoLoopRestartPending = false;
          if (this.visible) {
            this.scheduleVideoLoop(0, this.visibilityToken, this.videoGeneration);
          }
          return;
        }
        if (!this.isVideoLoopActive(token, generation)) return;
        if (this.videoRequestPending) return;
        if (typeof nextDelay === "number") this.scheduleVideoLoop(nextDelay, token, generation);
      });
  },

  applyState(state) {
    const device = state.device || {};
    const camera = state.camera || {};
    const cart = withCartImages(state.cart || EMPTY_CART);
    this.lastCameraState = camera;
    this.lastDeviceState = device;

    const hardwareOnline = isSystemOnline(device, this.latestVideoStatus);
    const portSuffix = device.connected && device.port ? ` · ${device.port}` : "";

    const updates = {
      hardwareEnabled: Boolean(state.server && state.server.serial_reader && state.server.serial_reader.enabled),
      deviceBinding: device.cart_binding || "unbound",
      deviceBindingText: !(state.server && state.server.serial_reader && state.server.serial_reader.enabled)
        ? "Demo 模式：通过商品目录或演示页模拟加购"
        : device.cart_binding === "mine" ? "已绑定当前账号，识别后自动加购"
        : device.cart_binding === "busy" ? "设备正由其他登录会话使用，请先在原端释放"
        : "请先连接识别购物车，再放入商品",
      connected: hardwareOnline,
      deviceText: hardwareOnline ? "设备在线" : "设备离线",
      portText: portSuffix,
      deviceHealthText: device.responsive ? "设备响应正常" : "等待设备心跳",
      inferenceText: device.inference_ok ? "识别正常" : "识别等待中",
      wifiIpText: device.wifi_connected && device.wifi_ip
        ? `WiFi 已连接 · ${device.wifi_ip}`
        : "WiFi 未连接",
      videoMetricsText: this.formatDeviceVideoMetrics(device.video_metrics),
      modeText: state.mode === "shopping" ? "购物模式" : String(state.mode || "购物模式"),
      messageText: state.message || "购物车已就绪",
      cart,
      statusText: state.message || "购物车已就绪",
      recognitionStatusText: getRecognitionStatusText(state, device, cart),
      estimatedPointsText: cart.items && cart.items.length
        ? `本次预计获得 ${Math.max(1, Math.floor((Number(cart.total_cents || 0) + 500) / 1000))} 积分`
        : "结算后按消费金额的 10% 获得积分",
    };
    const flow = getShoppingFlowState(device, cart);
    updates.flowStage = flow.stage;
    updates.flowHint = flow.hint;
    updates.checkoutPointsText = cart.items && cart.items.length
      ? `预计获得 ${Math.max(1, Math.floor((Number(cart.total_cents || 0) + 500) / 1000))} 分`
      : "结算后获得积分";

    if (device.cart_binding !== "mine") {
      updates.videoMode = "fallback";
      updates.videoUrl = "";
      updates.videoUrlA = "";
      updates.videoUrlB = "";
      updates.activeVideoSlot = "";
    } else if (this.data.videoMode !== "wifi") {
      const fallback = this.buildFallbackFrame(camera);
      if (fallback) updates.videoUrl = fallback.url;
      if (fallback && fallback.errorText !== null) updates.videoError = fallback.errorText;
      if (!fallback && !camera.available) updates.videoUrl = "";
      Object.assign(updates, this.usbPresentation(camera, device));
    }

    this.setData(updates);
    if (device.cart_binding === "mine" && this.data.videoMode !== "wifi") {
      this.requestUsbFrame(camera);
    }
  },

  changeDeviceBinding() {
    const session = api.getSessionContext();
    if (this.data.deviceBindingBusy) return;
    const action = this.data.deviceBinding === "mine" ? "release" : "bind";
    this.setData({ deviceBindingBusy: true });
    return api.request(`/api/cart/device/${action}`, { method: "POST", data: {} })
      .then(state => {if (!api.isSessionCurrent(session)) return;
        this.applyState(state);
        wx.showToast({ title: action === "bind" ? "已连接，请重新放入商品" : "设备已释放", icon: "none" });
      })
      .catch(error => { if (!api.isSessionCurrent(session)) return; return wx.showToast({ title: api.toUserMessage(error, "cart"), icon: "none" }); })
      .finally(() => { if (!api.isSessionCurrent(session)) return; return this.setData({ deviceBindingBusy: false }); });
  },

  formatDeviceVideoMetrics(metrics) {
    if (!metrics || typeof metrics !== "object") return "暂无设备视频指标";
    const activeFps = Number(metrics.active_fps);
    const sentFrames = Number(metrics.sent_frames);
    if (!Number.isFinite(activeFps) && !Number.isFinite(sentFrames)) return "暂无设备视频指标";
    const fpsText = Number.isFinite(activeFps) ? `${activeFps.toFixed(1)} FPS` : "0.0 FPS";
    const frameText = Number.isFinite(sentFrames) ? `已发送 ${sentFrames} 帧` : "已发送 0 帧";
    return `${fpsText} · ${frameText}`;
  },

  buildFallbackFrame(camera) {
    if (!camera || !camera.available) return null;
    return {
      url: this.data.videoUrl || "",
      errorText: camera.stale ? "USB 备用画面更新较慢" : "",
    };
  },

  usbPresentation(camera = {}, device = {}) {
    const receiving = camera.available && !camera.stale;
    const stage = receiving ? "streaming" : camera.available ? "reconnecting"
      : device.connected ? "loading" : "offline";
    const label = receiving ? "USB 传输中" : camera.available ? "USB 画面中断"
      : device.connected ? "USB 已连接 · 等待画面" : "设备离线";
    return {
      videoStage: stage,
      videoStageClass: VIDEO_STAGE_STYLES[stage],
      videoStageLabel: label,
      videoStatusText: label,
      videoModeLabel: "USB 画面",
      videoFpsText: formatMeasuredFps(receiving ? camera.fps : 0),
      ...(receiving ? { connected: true, deviceText: "设备在线", videoError: "" } : {}),
    };
  },

  requestUsbFrame(camera) {
    const session = api.getSessionContext();
    const sequence = Number(camera && camera.sequence);
    if (!this.visible || this.data.deviceBinding !== "mine" || this.data.videoMode === "wifi"
      || !camera || !camera.available || !Number.isFinite(sequence) || sequence <= 0
      || (sequence === this.usbLoadedSequence && this.data.videoUrl) || this.usbFrameRequestPending) return;
    const generation = this.videoGeneration;
    this.usbFrameRequestPending = true;
    return api.requestBinary(`/api/camera/frame?sequence=${sequence}`, { timeout: 4000 })
      .then(({ data }) => {if (!api.isSessionCurrent(session)) return;
        if (!this.isVideoLoopActive(this.visibilityToken, generation)
          || this.data.deviceBinding !== "mine" || this.data.videoMode === "wifi") return;
        this.usbLoadedSequence = sequence;
        this.setData({
          videoUrl: `data:image/jpeg;base64,${wx.arrayBufferToBase64(data)}`,
          videoError: camera.stale ? "USB 备用画面更新较慢" : "",
        });
      })
      .catch((error) => {if (!api.isSessionCurrent(session)) return;
        if (this.isVideoLoopActive(this.visibilityToken, generation)
          && this.data.deviceBinding === "mine" && this.data.videoMode !== "wifi") {
          this.setData({ videoError: api.toUserMessage(error, "video") });
        }
      })
      .finally(() => {if (!api.isSessionCurrent(session)) return;
        if (generation === this.videoGeneration) this.usbFrameRequestPending = false;
      });
  },

  applyVideoStatus(statusPayload, generation, cycleStartedAt) {
    const videoStatus = normalizeVideoStatus(statusPayload);
    if (
      videoStatus.connectionGeneration > 0
      && this.videoConnectionGeneration > 0
      && videoStatus.connectionGeneration !== this.videoConnectionGeneration
    ) {
      this.clearPendingVideoRequest();
      this.loadedVideoSequence = 0;
    }
    if (videoStatus.connectionGeneration > 0) {
      this.videoConnectionGeneration = videoStatus.connectionGeneration;
    }
    this.latestVideoStatus = videoStatus;

    const stageLabelMap = {
      loading: "连接中",
      offline: "离线",
      reconnecting: "重连中",
      streaming: "WiFi 传输中",
    };
    const statusTextMap = {
      loading: "等待 WiFi 实时画面",
      offline: "WiFi 实时画面离线，USB 备用画面仍可用",
      reconnecting: "WiFi 实时画面重连中",
      streaming: "WiFi 实时画面传输中",
    };
    const systemOnline = isSystemOnline(this.lastDeviceState, videoStatus);

    const updates = {
      connected: systemOnline,
      deviceText: systemOnline ? "设备在线" : "设备离线",
      videoStage: videoStatus.uiStage,
      videoStageClass: VIDEO_STAGE_STYLES[videoStatus.uiStage],
      videoStageLabel: stageLabelMap[videoStatus.uiStage],
      videoStatusText: statusTextMap[videoStatus.uiStage],
      videoPlaceholderText: statusTextMap[videoStatus.uiStage],
      videoModeLabel: videoStatus.uiStage === "streaming" ? "WiFi 实时画面" : "USB 备用画面",
      videoFpsText: formatMeasuredFps(videoStatus.actualFps),
      videoError: videoStatus.error ? api.toUserMessage({ message: videoStatus.error }, "video") : "",
    };

    if (this.data.deviceBinding !== "mine") {
      this.clearPendingVideoRequest();
      this.setData({
        ...updates,
        videoMode: "fallback",
        videoUrl: "",
        videoUrlA: "",
        videoUrlB: "",
        activeVideoSlot: "",
        videoPlaceholderTitle: "请先连接识别购物车",
        videoPlaceholderNote: this.data.deviceBinding === "busy"
          ? "设备正由其他登录会话使用" : "连接后即可查看实时画面并接收识别商品",
      });
      return { nextDelay: getVideoLoopDelay(cycleStartedAt, videoStatus.targetFps) };
    }

    if (videoStatus.uiStage !== "streaming") {
      this.clearPendingVideoRequest();
      updates.videoMode = "fallback";
      const fallback = this.buildFallbackFrame(this.lastCameraState);
      if (fallback) {
        updates.videoUrl = fallback.url;
        if (!updates.videoError) updates.videoError = fallback.errorText;
      } else if (this.data.videoMode === "wifi") {
        updates.videoUrl = "";
      }
      const placeholder = getVideoPlaceholderCopy(videoStatus.uiStage, Boolean(fallback));
      updates.videoPlaceholderTitle = placeholder.title;
      updates.videoPlaceholderNote = placeholder.note;
      Object.assign(updates, this.usbPresentation(this.lastCameraState, this.lastDeviceState));
      this.setData(updates);
      this.requestUsbFrame(this.lastCameraState);
      return { nextDelay: getVideoLoopDelay(cycleStartedAt, videoStatus.targetFps) };
    }

    updates.videoMode = "wifi";
    this.setData(updates);

    if (this.videoRequestPending) return { nextDelay: null };
    if (videoStatus.sequence <= this.loadedVideoSequence) {
      return { nextDelay: getVideoLoopDelay(cycleStartedAt, videoStatus.targetFps) };
    }

    this.requestVideoFrame(videoStatus, generation, cycleStartedAt);
    return { nextDelay: null };
  },

  requestVideoFrame(videoStatus, generation, cycleStartedAt) {
    const session = api.getSessionContext();
    const requestedAfterSequence = this.loadedVideoSequence;
    const requestedSequence = videoStatus.sequence;
    const pendingVideoSlot = this.activeVideoSlot === "a" ? "b" : "a";
    this.videoRequestPending = true;
    this.pendingVideoSequence = requestedSequence;
    this.pendingVideoGeneration = generation;
    this.pendingVideoCycleStartedAt = cycleStartedAt;
    this.pendingVideoSlot = pendingVideoSlot;
    this.setData({
      pendingVideoSequence: requestedSequence,
      pendingVideoGeneration: generation,
      pendingVideoSlot,
      videoError: "",
      videoMode: "wifi",
      videoModeLabel: "WiFi 实时画面",
    });

    return api.requestBinary(
      `/api/video/latest?sequence=${requestedAfterSequence}&t=${Date.now()}`,
      { timeout: 4000 },
    )
      .then((binaryResponse) => {if (!api.isSessionCurrent(session)) return;
        if (!this.isVideoLoopActive(this.visibilityToken, generation)) return;
        if (generation !== this.pendingVideoGeneration) return;
        if (requestedSequence !== this.pendingVideoSequence) return;

        if (
          binaryResponse.statusCode === 204
          || !binaryResponse.data
          || !binaryResponse.data.byteLength
        ) {
          this.clearPendingVideoRequest();
          this.scheduleVideoLoop(
            getVideoLoopDelay(cycleStartedAt, videoStatus.targetFps),
            this.visibilityToken,
            generation,
          );
          return;
        }

        const frameSequence = normalizeFrameSequence(
          getResponseHeader(binaryResponse.headers, "x-video-sequence"),
          requestedSequence,
        );
        const nextUrl = `data:image/jpeg;base64,${wx.arrayBufferToBase64(binaryResponse.data)}`;
        const bufferUpdates = pendingVideoSlot === "a"
          ? {
            videoUrlA: nextUrl,
            videoSequenceA: frameSequence,
            videoGenerationA: generation,
          }
          : {
            videoUrlB: nextUrl,
            videoSequenceB: frameSequence,
            videoGenerationB: generation,
          };
        this.pendingVideoSequence = frameSequence;
        this.startVideoDecodeWatchdog(frameSequence, generation, pendingVideoSlot);
        this.setData(bufferUpdates);
      })
      .catch((error) => {if (!api.isSessionCurrent(session)) return;
        if (!this.isVideoLoopActive(this.visibilityToken, generation)) return;
        if (generation !== this.pendingVideoGeneration) return;
        if (pendingVideoSlot !== this.pendingVideoSlot) return;

        this.videoFailureCount += 1;
        this.applyVideoFailure(error);
        this.scheduleVideoLoop(
          getBackoffDelay(this.videoFailureCount - 1),
          this.visibilityToken,
          generation,
        );
      });
  },

  applyVideoFailure(error) {
    this.clearVideoDecodeWatchdog();
    const failureMessage = api.toUserMessage(error, "video");
    this.latestVideoStatus = {
      ...this.latestVideoStatus,
      stage: "reconnecting",
      uiStage: "reconnecting",
      stale: true,
      error: failureMessage,
    };
    const systemOnline = isSystemOnline(this.lastDeviceState, this.latestVideoStatus);
    const fallback = this.buildFallbackFrame(this.lastCameraState);
    this.videoRequestPending = false;
    this.pendingVideoSequence = 0;
    this.pendingVideoGeneration = 0;
    this.pendingVideoCycleStartedAt = 0;
    this.pendingVideoSlot = "";
    this.setData({
      connected: systemOnline,
      deviceText: systemOnline ? "设备在线" : "设备离线",
      pendingVideoSequence: 0,
      pendingVideoGeneration: 0,
      pendingVideoSlot: "",
      videoMode: "fallback",
      videoStage: "reconnecting",
      videoStageClass: VIDEO_STAGE_STYLES.reconnecting,
      videoStageLabel: "重连中",
      videoStatusText: "WiFi 实时画面重连中",
      videoPlaceholderText: "WiFi 实时画面重连中",
      videoPlaceholderTitle: "正在恢复实时画面",
      videoPlaceholderNote: "请稍候，识别服务会自动重试",
      videoModeLabel: "USB 备用画面",
      videoError: failureMessage,
      videoUrl: fallback ? fallback.url : "",
      videoFpsText: formatMeasuredFps(this.latestVideoStatus.actualFps),
      ...(this.data.deviceBinding === "mine"
        ? this.usbPresentation(this.lastCameraState, this.lastDeviceState) : {}),
    });
    this.requestUsbFrame(this.lastCameraState);
  },

  handleVideoLoad(event) {
    if (!this.visible || !this.videoRequestPending) return;
    const slot = String(event.currentTarget.dataset.slot || "");
    const sequence = Number(event.currentTarget.dataset.sequence);
    const generation = Number(event.currentTarget.dataset.generation);
    if (slot !== this.pendingVideoSlot) return;
    if (!Number.isFinite(sequence) || sequence !== this.pendingVideoSequence) return;
    if (!Number.isFinite(generation) || generation !== this.pendingVideoGeneration) return;
    if (generation !== this.videoGeneration) return;

    this.clearVideoDecodeWatchdog();
    const cycleStartedAt = this.pendingVideoCycleStartedAt;
    this.videoRequestPending = false;
    this.loadedVideoSequence = sequence;
    this.pendingVideoSequence = 0;
    this.pendingVideoGeneration = 0;
    this.pendingVideoCycleStartedAt = 0;
    this.activeVideoSlot = slot;
    this.pendingVideoSlot = "";
    this.videoFailureCount = 0;
    this.setData({
      activeVideoSlot: slot,
      pendingVideoSlot: "",
      pendingVideoSequence: 0,
      pendingVideoGeneration: 0,
      videoMode: "wifi",
      videoStage: "streaming",
      videoStageClass: VIDEO_STAGE_STYLES.streaming,
      videoStageLabel: "WiFi 传输中",
      videoStatusText: "WiFi 实时画面传输中",
      videoPlaceholderText: "WiFi 实时画面传输中",
      videoModeLabel: "WiFi 实时画面",
      videoError: "",
      videoPlaceholderTitle: "实时画面已连接",
      videoPlaceholderNote: "商品进入识别区域后会自动加入购物车",
      videoFpsText: formatMeasuredFps(this.latestVideoStatus.actualFps),
    });
    this.scheduleVideoLoop(
      getVideoLoopDelay(cycleStartedAt, this.latestVideoStatus.targetFps),
      this.visibilityToken,
      this.videoGeneration,
    );
  },

  handleVideoError(event) {
    const slot = String(event.currentTarget.dataset.slot || "");
    const sequence = Number(event.currentTarget.dataset.sequence);
    const generation = Number(event.currentTarget.dataset.generation);
    if (!this.visible || !this.videoRequestPending) return;
    if (slot !== this.pendingVideoSlot) return;
    if (!Number.isFinite(sequence) || sequence !== this.pendingVideoSequence) return;
    if (!Number.isFinite(generation) || generation !== this.pendingVideoGeneration) return;
    if (generation !== this.videoGeneration) return;
    if (this.data.videoMode !== "wifi") return;

    this.videoFailureCount += 1;
    this.applyVideoFailure({ message: "WiFi 画面请求失败" });
    this.scheduleVideoLoop(getBackoffDelay(this.videoFailureCount - 1), this.visibilityToken, this.videoGeneration);
  },

  reconnectVideo() {
    if (!this.visible) return;
    this.videoFailureCount = 0;
    this.stopVideoLoop({ bumpGeneration: true });
    this.setData({
      videoMode: "loading",
      videoStage: "loading",
      videoStageClass: VIDEO_STAGE_STYLES.loading,
      videoStatusText: "正在重新连接实时画面",
      videoPlaceholderText: "正在重新连接实时画面",
      videoPlaceholderTitle: "正在重新连接实时画面",
      videoPlaceholderNote: "请稍候，正在检查智能购物设备",
      videoError: "",
    });
    this.loadVideoStatus({ immediate: true, generation: this.videoGeneration });
    this.refreshState({ immediate: true });
  },

  startShopping() {
    this.reconnectVideo();
  },

  openCatalog() {
    wx.switchTab({ url: "/pages/catalog/index" });
  },

  toggleVideo() {
    this.setData({ videoExpanded: !this.data.videoExpanded });
  },

  toggleVoice() {
    this.setData({ voiceExpanded: !this.data.voiceExpanded });
  },

  retryRecognition() {
    this.reconnectVideo();
  },

  clearPendingVideoRequest() {
    this.clearVideoDecodeWatchdog();
    this.videoRequestPending = false;
    this.pendingVideoSequence = 0;
    this.pendingVideoGeneration = 0;
    this.pendingVideoCycleStartedAt = 0;
    this.pendingVideoSlot = "";
    this.setData({
      pendingVideoSequence: 0,
      pendingVideoGeneration: 0,
      pendingVideoSlot: "",
    });
  },

  startVideoDecodeWatchdog(sequence, generation, slot) {
    this.clearVideoDecodeWatchdog();
    this.videoDecodeTimer = setTimeout(() => {
      this.videoDecodeTimer = null;
      if (!this.visible || !this.videoRequestPending) return;
      if (sequence !== this.pendingVideoSequence) return;
      if (generation !== this.pendingVideoGeneration) return;
      if (generation !== this.videoGeneration) return;
      if (slot !== this.pendingVideoSlot) return;

      this.videoFailureCount += 1;
      this.applyVideoFailure({ message: "手机画面解码超时" });
      this.scheduleVideoLoop(
        getBackoffDelay(this.videoFailureCount - 1),
        this.visibilityToken,
        generation,
      );
    }, VIDEO_DECODE_TIMEOUT_MS);
  },

  clearVideoDecodeWatchdog() {
    if (this.videoDecodeTimer) clearTimeout(this.videoDecodeTimer);
    this.videoDecodeTimer = null;
  },

  clearCart() {
    const session = api.getSessionContext();
    const token=this.visibilityToken;
    if (!this.visible || this.data.mutationBusy) return Promise.resolve();
    if (!this.data.cart || !this.data.cart.items || !this.data.cart.items.length) {
      return Promise.resolve();
    }

    return new Promise((resolve) => {
      wx.showModal({
        title: "清空购物车",
        content: "确定要清空当前购物车吗？清空后无法恢复。",
        confirmText: "确定清空",
        cancelText: "取消",
        success: (result) => {if (!api.isSessionCurrent(session) || !this.isVisibleTokenActive(token) || this.data.mutationBusy) { resolve(); return; }
          if (!result.confirm) {
            resolve();
            return;
          }

          this.beginMutation();
          api.request("/api/cart/clear", {
            method: "POST",
            data: {},
            timeout: 5000,
          })
            .then((state) => { if (!api.isSessionCurrent(session) || !this.isVisibleTokenActive(token)) return; return this.applyState(state); })
            .catch((error) => { if (!api.isSessionCurrent(session) || !this.isVisibleTokenActive(token)) return; return this.showError(error, { toast: true, preserveDevice: true }); })
            .finally(() => {
              if(api.isSessionCurrent(session))this.finishMutation();
              resolve();
            });
        },
        fail: () => resolve(),
      });
    });
  },

  updateVoiceText(event) {
    this.setData({ voiceText: event.detail.value || "" });
  },

  ensureRecorderManager() {
    if (this.recorderManager) return this.recorderManager;
    const manager = wx.getRecorderManager();
    manager.onStop((result) => {
      const shouldSubmit = this.recordingSubmit;
      this.recordingActive = false;
      if (!this.visible && !shouldSubmit) return;
      this.setData({ recording: false });
      if (!shouldSubmit) return;
      this.transcribeRecording(result && result.tempFilePath, this.voiceGeneration);
    });
    manager.onError((error) => {
      this.recordingActive = false;
      this.recordingSubmit = false;
      if (!this.visible) return;
      this.setData({
        recording: false,
        voiceStatusText: api.toUserMessage(error, "voice"),
      });
    });
    this.recorderManager = manager;
    return manager;
  },

  startVoiceRecording() {
    if (this.data.voiceBusy || this.recordingActive) return;
    try {
      const manager = this.ensureRecorderManager();
      this.recordingActive = true;
      this.recordingSubmit = true;
      this.setData({
        recording: true,
        voiceStatusText: "正在聆听，说完后请点击停止",
      });
      manager.start({
        duration: 60000,
        sampleRate: 16000,
        numberOfChannels: 1,
        encodeBitRate: 96000,
        format: "wav",
        frameSize: 50,
      });
    } catch (error) {
      this.recordingActive = false;
      this.recordingSubmit = false;
      this.setData({ recording: false, voiceStatusText: api.toUserMessage(error, "voice") });
    }
  },

  stopVoiceRecording(options = {}) {
    if (!this.recordingActive || !this.recorderManager) return;
    this.recordingSubmit = options.submit !== false;
    this.recordingActive = false;
    this.setData({ recording: false });
    try {
      this.recorderManager.stop();
    } catch (error) {
      this.recordingSubmit = false;
    }
  },

  transcribeRecording(filePath, generation = this.voiceGeneration) {
    const session = api.getSessionContext();
    if (!this.isVoiceActive(generation)) return Promise.resolve();
    if (!filePath) {
      this.setData({ voiceStatusText: "没有获取到录音" });
      return Promise.resolve();
    }
    this.setData({ voiceBusy: true, voiceStatusText: "正在识别语音" });
    return api.upload("/api/voice/transcribe", filePath, "audio")
      .then((payload) => {if (!api.isSessionCurrent(session)) return;
        if (!this.isVoiceActive(generation)) return null;
        const text = String(payload.text || "").trim();
        if (!text) throw new Error("语音服务没有返回文字");
        this.setData({ voiceText: text, voiceStatusText: "已识别语音指令" });
        return this.sendVoiceText(text, { keepBusy: true, generation });
      })
      .catch((error) => {if (!api.isSessionCurrent(session)) return;
        if (!this.isVoiceActive(generation)) return null;
        const message = api.toUserMessage(error, "voice");
        this.setData({ voiceStatusText: message });
        wx.showToast({ title: message, icon: "none" });
      })
      .finally(() => {if (!api.isSessionCurrent(session)) return;
        if (this.isVoiceActive(generation)) this.setData({ voiceBusy: false });
      });
  },

  submitVoiceText() {
    const text = String(this.data.voiceText || "").trim();
    if (!text) {
      wx.showToast({ title: "请输入文字指令", icon: "none" });
      return Promise.resolve();
    }
    return this.sendVoiceText(text, { generation: this.voiceGeneration });
  },

  sendVoiceText(text, options = {}) {
    const session = api.getSessionContext();
    const keepBusy = options.keepBusy === true;
    const generation = options.generation === undefined
      ? this.voiceGeneration
      : options.generation;
    if (!this.isVoiceActive(generation)) return Promise.resolve();
    if (!keepBusy && this.data.voiceBusy) return Promise.resolve();
    if (!keepBusy) this.setData({ voiceBusy: true });
    return api.request("/api/voice/command", {
      method: "POST",
      data: { text },
      timeout: 8000,
    })
      .then((reply) => {if (!api.isSessionCurrent(session)) return;
        if (!this.isVoiceActive(generation)) return null;
        this.setData({
          voiceReply: reply.text || "",
          voiceStatusText: reply.confirmation_required ? "请确认这项操作" : "文字指令已完成",
          voiceConfirmationToken: reply.confirmation_token || "",
          voiceConfirmationRequired: Boolean(
            reply.confirmation_required && reply.confirmation_token,
          ),
        });
        if (reply.state) this.applyState(reply.state);
        return null;
      })
      .catch((error) => {if (!api.isSessionCurrent(session)) return;
        if (!this.isVoiceActive(generation)) return null;
        const message = api.toUserMessage(error, "voice");
        this.setData({ voiceStatusText: message });
        wx.showToast({ title: message, icon: "none" });
      })
      .finally(() => {if (!api.isSessionCurrent(session)) return;
        if (!keepBusy && this.isVoiceActive(generation)) this.setData({ voiceBusy: false });
      });
  },

  sendVoiceConfirmation(confirmed) {
    const session = api.getSessionContext();
    const token = this.data.voiceConfirmationToken;
    if (!token || this.data.voiceBusy) return Promise.resolve();
    this.setData({ voiceBusy: true, voiceStatusText: confirmed ? "正在执行操作" : "正在取消操作" });
    return api.request("/api/voice/command", {
      method: "POST",
      data: {
        text: confirmed ? "确认" : "取消",
        confirmation_token: token,
        confirmed,
      },
      timeout: 8000,
    })
      .then((reply) => {if (!api.isSessionCurrent(session)) return;
        if (!this.isVoiceActive(this.voiceGeneration)) return null;
        this.setData({
          voiceReply: reply.text || "",
          voiceStatusText: confirmed ? "操作已完成" : "操作已取消",
          voiceConfirmationToken: "",
          voiceConfirmationRequired: false,
        });
        if (reply.state) this.applyState(reply.state);
        const order = reply.order || (reply.state && reply.state.order);
        if (confirmed && order && order.order_number && order.payment_status === "pending") {
          orderCache.putOrder(order);
          wx.navigateTo({
            url: `/pages/payment/index?orderNumber=${encodeURIComponent(order.order_number)}`,
          });
        }
        return null;
      })
      .catch((error) => {if (!api.isSessionCurrent(session)) return;
        if (!this.isVoiceActive(this.voiceGeneration)) return null;
        const message = api.toUserMessage(error, "voice");
        this.setData({ voiceStatusText: message });
        wx.showToast({ title: message, icon: "none" });
      })
      .finally(() => {if (!api.isSessionCurrent(session)) return;
        if (this.isVoiceActive(this.voiceGeneration)) this.setData({ voiceBusy: false });
      });
  },

  confirmVoiceAction() {
    return this.sendVoiceConfirmation(true);
  },

  cancelVoiceAction() {
    return this.sendVoiceConfirmation(false);
  },

  playVoiceReply(text, generation = this.voiceGeneration) {
    const session = api.getSessionContext();
    if (!this.isVoiceActive(generation)) return Promise.resolve();
    if (!text) return Promise.resolve();
    const ensureAudio = () => {
      if (this.voiceAudioContext) return this.voiceAudioContext;
      const audio = wx.createInnerAudioContext();
      audio.obeyMuteSwitch = false;
      audio.onError(() => this.setData({ voiceStatusText: "回复文字已生成，暂时无法播放语音" }));
      this.voiceAudioContext = audio;
      return audio;
    };
    return api.download(`/api/voice/speak?text=${encodeURIComponent(text)}`)
      .then((filePath) => {if (!api.isSessionCurrent(session)) return;
        if (!this.isVoiceActive(generation)) return;
        const audio = ensureAudio();
        audio.src = filePath;
        audio.play();
      });
  },

  pauseVoiceReply(options = {}) {
    if (!this.voiceAudioContext) return;
    this.voiceAudioContext.pause();
    if (options.destroy) {
      this.voiceAudioContext.destroy();
      this.voiceAudioContext = null;
    }
  },

  decrementItem(event) {
    this.mutateItem(event.currentTarget.dataset.id, "decrement");
  },

  removeItem(event) {
    const session = api.getSessionContext();
    const token = this.visibilityToken;
    const productId = event.currentTarget.dataset.id;
    wx.showModal({
      title: "移除商品",
      content: "确定从购物车中移除这件商品吗？",
      success: (result) => {if (!api.isSessionCurrent(session) || !this.isVisibleTokenActive(token)) return;
        if (result.confirm) this.mutateItem(productId, "remove");
      },
    });
  },

  beginMutation() {
    this.pendingMutation = true;
    this.stateBarrier += 1;
    this.setData({ mutationBusy: true });
  },

  finishMutation() {
    this.pendingMutation = false;
    if (this.visible) this.setData({ mutationBusy: false });
    if (this.visible) this.scheduleStateLoop(STATE_LOOP_DELAY, this.visibilityToken);
  },

  mutateItem(productId, action) {
    const session = api.getSessionContext();
    const token=this.visibilityToken;
    if (!this.visible || this.data.mutationBusy || !mutationPaths[action]) return;
    this.beginMutation();
    api.request(`/api/cart/items/${productId}${mutationPaths[action]}`, {
      method: "POST",
      data: action === "decrement" ? { quantity: 1 } : {},
    })
      .then((state) => { if (!api.isSessionCurrent(session) || !this.isVisibleTokenActive(token)) return; return this.applyState(state); })
      .catch((error) => { if (!api.isSessionCurrent(session) || !this.isVisibleTokenActive(token)) return; return this.showError(error, { toast: true, preserveDevice: true }); })
      .finally(() => { if (!api.isSessionCurrent(session)) return; return this.finishMutation(); });
  },

  checkout() {
    const session = api.getSessionContext();
    const token=this.visibilityToken;
    if (!this.visible || this.data.mutationBusy || !this.data.cart.items.length) return;
    if (!this.checkoutToken) this.checkoutToken = createCheckoutToken();
    const checkoutToken = this.checkoutToken;
    this.beginMutation();
    api.request("/api/checkout", {
      method: "POST",
      data: { checkout_token: checkoutToken },
    })
      .then((state) => {if (!api.isSessionCurrent(session)) return;
        if (state.order && state.order.order_number) {
          orderCache.putOrder(state.order);
          this.checkoutToken = "";
        }
        if(!this.isVisibleTokenActive(token))return;
        this.applyState(state);
        if (state.order && state.order.order_number) {
          wx.navigateTo({
            url: `/pages/payment/index?orderNumber=${encodeURIComponent(state.order.order_number)}`,
          });
          return;
        }
        wx.showToast({ title: "结算完成", icon: "success" });
      })
      .catch((error) => { if (!api.isSessionCurrent(session) || !this.isVisibleTokenActive(token)) return; return this.showError(error, { toast: true, preserveDevice: true }); })
      .finally(() => { if (!api.isSessionCurrent(session)) return; return this.finishMutation(); });
  },

  showError(error, options = {}) {
    if (api.isAuthError(error)) {
      this.stopPollingLoops();
      this.stopVideoLoop();
      wx.showToast({ title: "请先登录会员账号", icon: "none" });
      api.openMemberCenter();
      return;
    }
    const message = api.toUserMessage(error, "cart");
    const updates = { statusText: message };
    if (!options.preserveDevice && (!error || typeof error.statusCode !== "number")) {
      updates.connected = false;
      updates.deviceText = "服务离线";
    }
    this.setData(updates);
    if (options.toast) wx.showToast({ title: message, icon: "none" });
  },
}));
