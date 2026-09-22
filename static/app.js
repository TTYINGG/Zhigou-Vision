const simulatorCounts = new Map();

let products = [];
let stateEpoch = 0;
let pollInFlight = false;
let mutationInFlight = false;
let lastState = null;
let toastTimer = null;
let requestedCameraSequence = null;
let cameraFetchInFlight = false;
let pendingCameraSequence = null;
let currentCameraObjectUrl = null;
let latestCameraSequence = null;
let cameraAvailable = false;
let voiceRecognition = null;
let voiceInFlight = false;
let voiceListening = false;
let voiceConfirmationToken = null;
let productLoadInFlight = false;
let productRetryTimer = null;
let networkVideoUrl = null;
let failedNetworkVideoUrl = null;
let activePaymentOrder = null;
let checkoutToken = null;
let selectedPaymentMethod = "wechat_demo";
let paymentInFlight = false;

const modeLabels = {
  shopping: "购物中",
  awaiting_clear: "等待清空",
};

const cartMutationPaths = {
  decrement: "/decrement",
  remove: "/remove",
};

function byId(id) {
  return document.getElementById(id);
}

async function requestJson(url, options = {}) {
  const response = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "请求失败");
  return data;
}

async function requestVoiceCommand(text, extras = {}) {
  const response = await fetch("/api/voice/command", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text, ...extras }),
  });
  const data = await response.json();
  if (!response.ok && typeof data.text !== "string") {
    throw new Error(data.error || "文字指令处理失败");
  }
  return data;
}

function showToast(message) {
  const region = byId("toast-region");
  region.textContent = message;
  region.classList.add("is-visible");
  if (toastTimer) window.clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => region.classList.remove("is-visible"), 4200);
}

function snapshotLabel(snapshot) {
  const entries = Object.entries(snapshot || {}).filter(([, quantity]) => quantity > 0);
  if (!entries.length) return "空快照";
  return entries.map(([label, quantity]) => `${label} x${quantity}`).join(" / ");
}

function createCheckoutToken() {
  if (globalThis.crypto && typeof globalThis.crypto.randomUUID === "function") {
    return globalThis.crypto.randomUUID();
  }
  return `checkout-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function paymentStatusLabel(order) {
  if (order && order.order_status === "cancelled") return "已取消";
  return order && order.payment_status_display
    ? order.payment_status_display
    : "待支付";
}

function paymentResultLabel(order) {
  if (!order || order.payment_status !== "paid") return "请选择支付方式后完成演示付款。";
  const fields = [paymentStatusLabel(order), order.payment_method_display, order.payment_number]
    .filter(Boolean);
  return fields.join(" / ");
}

function renderPaymentDialog() {
  const dialog = byId("payment-dialog");
  if (!dialog || !activePaymentOrder) return;

  byId("payment-order-number").textContent = activePaymentOrder.order_number || "--";
  byId("payment-order-total").textContent = activePaymentOrder.total_display || "￥0.00";
  byId("payment-status").textContent = paymentResultLabel(activePaymentOrder);

  for (const button of byId("payment-methods").querySelectorAll("button[data-payment-method]")) {
    const selected = button.dataset.paymentMethod === selectedPaymentMethod;
    button.classList.toggle("is-selected", selected);
    button.disabled = paymentInFlight || activePaymentOrder.payment_status === "paid";
    button.setAttribute("aria-pressed", String(selected));
  }

  const confirm = byId("payment-confirm-button");
  confirm.disabled = paymentInFlight || activePaymentOrder.payment_status === "paid";
  confirm.textContent = activePaymentOrder.payment_status === "paid"
    ? "已完成模拟支付"
    : paymentInFlight
      ? "正在处理..."
      : "模拟支付成功";
}

function openPaymentDialog(order) {
  if (!order || !order.order_number) return;
  activePaymentOrder = order;
  selectedPaymentMethod = order.payment_method || "wechat_demo";
  renderPaymentDialog();
  const dialog = byId("payment-dialog");
  if (!dialog.open) dialog.showModal();
}

function closePaymentDialog() {
  const dialog = byId("payment-dialog");
  if (dialog && dialog.open) dialog.close();
}

async function submitDemoPayment() {
  if (!activePaymentOrder || paymentInFlight || activePaymentOrder.payment_status === "paid") return;
  stateEpoch += 1;
  paymentInFlight = true;
  setMutationBusy(true);
  renderPaymentDialog();
  try {
    const state = await requestJson(
      `/api/orders/${encodeURIComponent(activePaymentOrder.order_number)}/pay`,
      {
        method: "POST",
        body: JSON.stringify({ payment_method: selectedPaymentMethod }),
      },
    );
    activePaymentOrder = state.order;
    renderState(state);
  } catch (error) {
    byId("payment-status").textContent = error.message;
    showToast(error.message);
  } finally {
    paymentInFlight = false;
    setMutationBusy(false);
    renderPaymentDialog();
  }
}

function setCameraPlaceholder(frame) {
  const placeholder = frame.dataset.placeholderSrc;
  if (!placeholder) return;
  const placeholderUrl = new URL(placeholder, window.location.href).href;
  if (frame.src !== placeholderUrl) frame.src = placeholderUrl;
}

function releaseCurrentCameraObjectUrl() {
  if (!currentCameraObjectUrl) return;
  URL.revokeObjectURL(currentCameraObjectUrl);
  currentCameraObjectUrl = null;
}

function renderNetworkVideo(video = {}) {
  const frame = byId("camera-frame");
  const stage = frame.closest(".camera-stage");
  const status = byId("camera-status");
  const streamUrl = video.enabled && video.kind === "mjpeg" && typeof video.url === "string"
    ? video.url
    : null;

  if (!streamUrl || streamUrl === failedNetworkVideoUrl) {
    if (!streamUrl) {
      networkVideoUrl = null;
      failedNetworkVideoUrl = null;
    }
    return false;
  }

  cameraAvailable = false;
  latestCameraSequence = null;
  pendingCameraSequence = null;
  requestedCameraSequence = null;
  releaseCurrentCameraObjectUrl();
  if (networkVideoUrl !== streamUrl || frame.src !== streamUrl) frame.src = streamUrl;
  networkVideoUrl = streamUrl;
  if (stage) stage.className = "camera-stage is-live is-network";
  status.textContent = "WiFi 实时视频";
  status.className = "camera-status camera-live";
  byId("camera-updated").textContent = "K230 局域网视频流";
  byId("camera-fps").textContent = "MJPEG";
  byId("camera-size").textContent = "网络模式";
  return true;
}

function readableRequestError(error) {
  return error instanceof TypeError
    ? "电脑端服务未运行或网页无法访问"
    : error.message;
}

async function loadCameraFrame(sequence) {
  if (cameraFetchInFlight) {
    pendingCameraSequence = sequence;
    return;
  }
  if (sequence === requestedCameraSequence) return;

  cameraFetchInFlight = true;
  try {
    const response = await fetch(
      `/api/camera/frame?sequence=${encodeURIComponent(sequence)}`,
      { cache: "no-store" },
    );
    if (!response.ok) throw new Error("摄像画面暂时没有更新");
    const blob = await response.blob();
    const objectUrl = URL.createObjectURL(blob);
    if (!cameraAvailable || latestCameraSequence !== sequence) {
      URL.revokeObjectURL(objectUrl);
      return;
    }

    const previous = currentCameraObjectUrl;
    currentCameraObjectUrl = objectUrl;
    byId("camera-frame").src = objectUrl;
    requestedCameraSequence = sequence;
    if (previous) URL.revokeObjectURL(previous);
  } catch (error) {
    if (cameraAvailable && latestCameraSequence === sequence) {
      requestedCameraSequence = null;
      releaseCurrentCameraObjectUrl();
      setCameraPlaceholder(byId("camera-frame"));
      byId("camera-status").textContent = readableRequestError(error);
      byId("camera-status").className = "camera-status camera-error";
      showToast(readableRequestError(error));
    }
  } finally {
    cameraFetchInFlight = false;
    const next = pendingCameraSequence;
    pendingCameraSequence = null;
    if (next !== null && next !== requestedCameraSequence) void loadCameraFrame(next);
  }
}

function syncSimulatorCounts(cart) {
  const quantities = new Map((cart.items || []).map((item) => [item.recognition_label, item.quantity]));
  for (const product of products) {
    simulatorCounts.set(product.recognition_label, quantities.get(product.recognition_label) || 0);
  }
}

function buildSourceText(item) {
  return Number(item.vision_quantity) > 0 ? `视觉识别 ${item.vision_quantity}` : "来源未知";
}

function renderCart(cart) {
  const list = byId("cart-items");
  const empty = byId("empty-cart");
  list.replaceChildren();
  const items = cart.items || [];
  empty.hidden = items.length > 0;

  for (const item of items) {
    const row = document.createElement("li");
    row.className = "cart-row";

    const product = document.createElement("div");
    product.className = "cart-product";
    const name = document.createElement("strong");
    name.textContent = item.name;
    const label = document.createElement("small");
    label.textContent = item.recognition_label;
    const source = document.createElement("small");
    source.className = "cart-source";
    source.textContent = buildSourceText(item);
    product.append(name, label, source);

    const quantity = document.createElement("span");
    quantity.className = "cart-quantity";
    quantity.textContent = `数量 ${item.quantity}`;

    const subtotal = document.createElement("strong");
    subtotal.className = "cart-subtotal";
    subtotal.textContent = item.subtotal_display;

    const actions = document.createElement("div");
    actions.className = "cart-item-actions";
    const decrement = document.createElement("button");
    decrement.className = "tool-button cart-decrement";
    decrement.type = "button";
    decrement.textContent = "−";
    decrement.title = `减少一件${item.name}`;
    decrement.setAttribute("aria-label", `减少一件${item.name}`);
    decrement.disabled = mutationInFlight;
    decrement.addEventListener("click", () => void mutateCartItem(item.product_id, "decrement"));
    const remove = document.createElement("button");
    remove.className = "tool-button cart-remove";
    remove.type = "button";
    remove.textContent = "×";
    remove.title = `移除${item.name}`;
    remove.setAttribute("aria-label", `移除${item.name}`);
    remove.disabled = mutationInFlight;
    remove.addEventListener("click", () => void mutateCartItem(item.product_id, "remove"));
    actions.append(decrement, remove);

    row.append(product, quantity, subtotal, actions);
    list.append(row);
  }
}

function renderOrders(orders) {
  const list = byId("recent-orders");
  list.replaceChildren();
  if (!orders || !orders.length) {
    const empty = document.createElement("p");
    empty.className = "orders-empty";
    empty.textContent = "暂无已完成订单";
    list.append(empty);
    return;
  }

  for (const order of orders) {
    const row = document.createElement("article");
    row.className = "order-row";
    const fields = [
      ["订单号", order.order_number],
      ["件数", `${order.item_count} 件`],
      ["金额", order.total_display],
      ["时间", order.created_at],
      ["支付状态", paymentStatusLabel(order)],
    ];
    for (const [keyText, valueText] of fields) {
      const field = document.createElement("div");
      const key = document.createElement("span");
      key.className = "order-key";
      key.textContent = keyText;
      const value = document.createElement("strong");
      value.className = "order-value";
      value.textContent = valueText;
      field.append(key, value);
      row.append(field);
    }
    if (order.payment_status === "pending" && order.order_status !== "cancelled") {
      const action = document.createElement("div");
      action.className = "order-action";
      const payButton = document.createElement("button");
      payButton.type = "button";
      payButton.className = "button button-secondary order-pay-button";
      payButton.textContent = "继续付款";
      payButton.addEventListener("click", () => openPaymentDialog(order));
      action.append(payButton);
      const cancelButton = document.createElement("button");
      cancelButton.type = "button";
      cancelButton.className = "button button-secondary order-cancel-button";
      cancelButton.textContent = "取消订单";
      cancelButton.addEventListener("click", () => void cancelPendingOrder(order));
      action.append(cancelButton);
      row.append(action);
    }
    list.append(row);
  }
}

function renderCamera(camera = {}) {
  const frame = byId("camera-frame");
  const stage = frame.closest(".camera-stage");
  const status = byId("camera-status");
  const updated = byId("camera-updated");
  const size = byId("camera-size");
  const fps = byId("camera-fps");
  const available = Boolean(camera.available);
  const frameWidth = Math.max(0, Number(camera.width) || 0);
  const frameHeight = Math.max(0, Number(camera.height) || 0);

  status.textContent = camera.error
    ? "画面异常"
    : camera.stale
      ? "画面已停滞"
      : available
        ? "实时画面"
        : "等待画面";
  status.className = `camera-status ${
    camera.error
      ? "camera-error"
      : camera.stale
        ? "camera-stale"
        : available
          ? "camera-live"
          : "camera-waiting"
  }`;
  updated.textContent = camera.received_at ? `更新于 ${camera.received_at}` : "尚未收到 K230 画面";
  fps.textContent = `${Number(camera.fps || 0).toFixed(2)} FPS`;
  const byteSize = `${(Math.max(0, Number(camera.byte_size) || 0) / 1024).toFixed(1)} KB`;
  size.textContent = camera.resolution ? `${camera.resolution} / ${byteSize}` : byteSize;
  if (stage) {
    stage.className = available ? "camera-stage is-live" : "camera-stage";
    if (frameWidth) stage.style.setProperty("--camera-frame-width", `${frameWidth}px`);
    else stage.style.removeProperty("--camera-frame-width");
    if (frameHeight) stage.style.setProperty("--camera-frame-height", `${frameHeight}px`);
    else stage.style.removeProperty("--camera-frame-height");
  }

  if (!available) {
    cameraAvailable = false;
    latestCameraSequence = null;
    pendingCameraSequence = null;
    requestedCameraSequence = null;
    releaseCurrentCameraObjectUrl();
    setCameraPlaceholder(frame);
    return;
  }

  cameraAvailable = true;
  latestCameraSequence = camera.sequence;
  if (camera.sequence !== requestedCameraSequence) {
    void loadCameraFrame(camera.sequence);
  }
}

function renderState(state) {
  lastState = state;
  const device = state.device || {};
  const hardware = Boolean(state.server?.serial_reader?.enabled);
  const binding = device.cart_binding || "unbound";
  byId("hardware-mode").textContent = hardware ? "真机识别" : "Demo 模拟识别";
  byId("device-binding-help").hidden = !hardware;
  byId("device-binding-status").textContent = !hardware ? "无硬件 Demo：通过下方模拟器或商品目录加入当前账号购物车" : binding === "mine" ? "已绑定当前账号，识别后自动加购" : binding === "busy" ? "设备由其他账号使用，请先释放或联系管理员" : "尚未绑定：请连接识别购物车";
  byId("bind-device-button").hidden = !hardware || binding === "mine";
  byId("bind-device-button").disabled = binding === "busy";
  byId("release-device-button").hidden = !hardware || binding !== "mine";
  const connected = Boolean(device.connected);
  const simulatorOnly = !connected && device.last_snapshot_source === "http";
  const awaitingClear = state.mode === "awaiting_clear";
  const deviceStatus = byId("device-status");
  const mode = byId("runtime-mode");

  deviceStatus.textContent = connected ? "在线" : simulatorOnly ? "模拟运行" : "离线";
  deviceStatus.className = `status-value ${
    connected ? "status-online" : simulatorOnly ? "status-simulator" : "status-offline"
  }`;
  const portLabel = simulatorOnly
    ? "HTTP / 模拟器"
    : device.port || "未连接";
  byId("device-port").textContent = device.wifi_connected && device.wifi_ip
    ? `${portLabel} / WiFi ${device.wifi_ip}`
    : portLabel;
  const heartbeatStatus = byId("heartbeat-status");
  heartbeatStatus.textContent = device.responsive ? "心跳正常" : "等待心跳";
  heartbeatStatus.className = `status-value ${device.responsive ? "status-online" : "status-offline"}`;
  const visionStatus = byId("vision-status");
  visionStatus.textContent = device.inference_ok ? "识别正常" : "等待识别";
  visionStatus.className = `status-value ${device.inference_ok ? "status-online" : "status-offline"}`;
  byId("server-build").textContent = state.server && state.server.build_id
    ? state.server.build_id
    : "等待服务";
  mode.textContent = modeLabels[state.mode] || state.mode || "未知";
  mode.className = `status-value ${awaitingClear ? "status-awaiting" : "status-online"}`;
  byId("last-snapshot").textContent = snapshotLabel(device.last_snapshot);
  const unknownLabels = Array.isArray(state.unknown_labels)
    ? state.unknown_labels.filter((label) => typeof label === "string" && label)
    : [];
  const sourceLabel = device.last_snapshot_source === "http"
    ? "模拟器快照"
    : device.last_snapshot_source === "http_scan_event" ? "模拟识别事件"
    : device.last_snapshot_source === "scan_event" ? "CanMV 串口识别事件"
    : device.last_snapshot_source === "serial"
      ? "CanMV 串口快照"
      : "暂无快照";
  const statusMessage = device.error
    ? "串口连接失败：" + device.error
    : (state.message || "等待商品识别。") + " 数据来源：" + sourceLabel;
  byId("status-message").textContent = unknownLabels.length
    ? `${statusMessage} Unknown labels: ${unknownLabels.join(", ")}`
    : statusMessage;
  if (!renderNetworkVideo(state.video || {})) renderCamera(state.camera || {});
  byId("item-count").textContent = String(state.cart.item_count || 0);
  byId("total-amount").textContent = state.cart.total_display || "￥0.00";

  syncSimulatorCounts(state.cart);
  renderCart(state.cart);
  renderOrders(state.orders);
  byId("checkout-button").disabled = mutationInFlight || awaitingClear || !state.cart.items.length;
  byId("clear-button").disabled = mutationInFlight;
  byId("send-empty-snapshot").disabled = mutationInFlight;
  byId("simulator-state").textContent = awaitingClear ? "请先移除商品，再发送空快照" : "完整快照已就绪";
  updateSimulatorControls(awaitingClear || mutationInFlight);
}

function updateSimulatorControls(disabled) {
  for (const button of document.querySelectorAll(".quantity-control button")) {
    button.disabled = disabled;
  }
}

function setMutationBusy(busy) {
  mutationInFlight = busy;
  updateVoiceControls();
  if (!busy && lastState) {
    renderState(lastState);
    return;
  }
  byId("checkout-button").disabled = busy;
  byId("clear-button").disabled = busy;
  byId("send-empty-snapshot").disabled = busy;
  updateSimulatorControls(busy || byId("runtime-mode").textContent === modeLabels.awaiting_clear);
}

async function refreshState() {
  if (pollInFlight || mutationInFlight) return;
  pollInFlight = true;
  const requestEpoch = stateEpoch;
  try {
    const state = await requestJson("/api/state");
    if (!mutationInFlight && requestEpoch === stateEpoch) renderState(state);
  } catch (error) {
    showToast(error.message);
  } finally {
    pollInFlight = false;
  }
  if (!products.length) void loadProducts();
}

function currentSimulationItems() {
  return Object.fromEntries(
    [...simulatorCounts.entries()].filter(([, quantity]) => quantity > 0),
  );
}

async function sendSimulation(forceEmpty = false) {
  if (mutationInFlight) return;
  const items = forceEmpty ? {} : currentSimulationItems();
  stateEpoch += 1;
  setMutationBusy(true);
  try {
    const state = await requestJson("/api/snapshot", {
      method: "POST",
      body: JSON.stringify({ items }),
    });
    renderState(state);
  } catch (error) {
    showToast(error.message);
  } finally {
    setMutationBusy(false);
  }
}

async function checkout() {
  if (mutationInFlight) return;
  checkoutToken = checkoutToken || createCheckoutToken();
  stateEpoch += 1;
  setMutationBusy(true);
  try {
    const state = await requestJson("/api/checkout", {
      method: "POST",
      body: JSON.stringify({ checkout_token: checkoutToken }),
    });
    checkoutToken = null;
    renderState(state);
    openPaymentDialog(state.order);
  } catch (error) {
    showToast(error.message);
  } finally {
    setMutationBusy(false);
  }
}

async function clearCart() {
  if (mutationInFlight) return;
  stateEpoch += 1;
  setMutationBusy(true);
  try {
    const state = await requestJson("/api/cart/clear", { method: "POST", body: "{}" });
    renderState(state);
  } catch (error) {
    showToast(error.message);
  } finally {
    setMutationBusy(false);
  }
}

async function mutateCartItem(productId, action) {
  if (mutationInFlight) return;
  const actionPath = cartMutationPaths[action];
  if (!actionPath) throw new Error("不支持的购物车操作");
  stateEpoch += 1;
  setMutationBusy(true);
  try {
    const state = await requestJson(`/api/cart/items/${productId}${actionPath}`, {
      method: "POST",
      body: action === "decrement" ? JSON.stringify({ quantity: 1 }) : "{}",
    });
    renderState(state);
  } catch (error) {
    showToast(error.message);
  } finally {
    setMutationBusy(false);
  }
}

function supportsSpeechRecognition() {
  return Boolean(window.SpeechRecognition || window.webkitSpeechRecognition);
}

function speakVoiceText(text) {
  try {
    if (!("speechSynthesis" in window) || typeof SpeechSynthesisUtterance === "undefined") return false;
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = "zh-CN";
    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(utterance);
    return true;
  } catch (error) {
    return false;
  }
}

function updateVoiceControls() {
  const disabled = voiceInFlight || mutationInFlight;
  const input = byId("voice-input");
  const send = byId("voice-send");
  const toggle = byId("voice-toggle");
  if (input) input.disabled = disabled;
  if (send) send.disabled = disabled;
  if (toggle && supportsSpeechRecognition()) toggle.disabled = disabled || voiceListening;
  const confirm = byId("voice-confirm");
  const cancel = byId("voice-cancel");
  if (confirm) confirm.disabled = disabled;
  if (cancel) cancel.disabled = disabled;
}

function setVoiceBusy(busy) {
  voiceInFlight = busy;
  updateVoiceControls();
}

function renderVoiceConfirmation(required) {
  const panel = byId("voice-confirmation");
  if (!panel) return;
  panel.hidden = !required;
  if (!required) voiceConfirmationToken = null;
}

function openPaymentForVoiceResponse(response) {
  const order = response && (response.order || response.state?.order);
  if (order && order.payment_status === "pending") openPaymentDialog(order);
}

function openPendingPayment(order) {
  if (!order || order.payment_status !== "pending") return;
  window.setTimeout(() => openPaymentDialog(order), 0);
}

async function sendVoiceCommand(text) {
  const commandText = (text || "").trim();
  if (!commandText || voiceInFlight) return;
  if (mutationInFlight) {
    byId("voice-response").textContent = "正在处理上一项操作，请稍后再发文字指令。";
    return;
  }

  stateEpoch += 1;
  setMutationBusy(true);
  setVoiceBusy(true);
  byId("voice-transcript").textContent = `收到文字指令：${commandText}`;
  byId("voice-response").textContent = "正在处理文字指令...";

  try {
    const response = await requestVoiceCommand(commandText);
    const reply = response.text || "指令已处理。";
    byId("voice-transcript").textContent = `处理内容：${commandText}`;
    byId("voice-response").textContent = reply;
    if (response.state) renderState(response.state);
    if (response.confirmation_required && response.confirmation_token) {
      voiceConfirmationToken = response.confirmation_token;
      renderVoiceConfirmation(true);
    } else {
      renderVoiceConfirmation(false);
      openPaymentForVoiceResponse(response);
    }
    speakVoiceText(reply);
  } catch (error) {
    byId("voice-response").textContent = error.message;
    showToast(error.message);
  } finally {
    setMutationBusy(false);
    setVoiceBusy(false);
  }
}

async function submitVoiceConfirmation(confirmed) {
  if (!voiceConfirmationToken || voiceInFlight || mutationInFlight) return;
  const token = voiceConfirmationToken;
  stateEpoch += 1;
  setMutationBusy(true);
  setVoiceBusy(true);
  byId("voice-response").textContent = confirmed ? "正在执行操作..." : "正在取消操作...";
  let pendingPaymentOrder = null;
  try {
    const response = await requestVoiceCommand(confirmed ? "确认" : "取消", {
      confirmation_token: token,
      confirmed,
    });
    byId("voice-transcript").textContent = confirmed ? "已确认操作" : "已取消操作";
    byId("voice-response").textContent = response.text || "操作已处理。";
    renderVoiceConfirmation(false);
    if (response.state) renderState(response.state);
    pendingPaymentOrder = response.order || response.state?.order || null;
    speakVoiceText(response.text || "操作已处理。");
  } catch (error) {
    renderVoiceConfirmation(false);
    byId("voice-response").textContent = error.message;
    showToast(error.message);
  } finally {
    setMutationBusy(false);
    setVoiceBusy(false);
    openPendingPayment(pendingPaymentOrder);
  }
}

async function cancelPendingOrder(order) {
  if (!order || mutationInFlight) return;
  const confirmed = window.confirm(`确定取消订单 ${order.order_number} 吗？`);
  if (!confirmed) return;
  stateEpoch += 1;
  setMutationBusy(true);
  try {
    const response = await requestJson(
      `/api/orders/${encodeURIComponent(order.order_number)}/cancel`,
      { method: "POST", body: "{}" },
    );
    renderState(response);
    showToast("订单已取消");
  } catch (error) {
    showToast(error.message);
  } finally {
    setMutationBusy(false);
  }
}

function bindVoiceActions() {
  const toggle = byId("voice-toggle");
  const input = byId("voice-input");
  const send = byId("voice-send");
  const confirm = byId("voice-confirm");
  const cancel = byId("voice-cancel");
  if (!toggle || !input || !send) return;

  const submitTypedCommand = () => {
    void sendVoiceCommand(input.value);
  };

  send.addEventListener("click", submitTypedCommand);
  if (confirm) confirm.addEventListener("click", () => void submitVoiceConfirmation(true));
  if (cancel) cancel.addEventListener("click", () => void submitVoiceConfirmation(false));
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter") submitTypedCommand();
  });

  if (!supportsSpeechRecognition()) {
    toggle.disabled = true;
    toggle.textContent = "不支持语音";
    byId("voice-transcript").textContent = "当前浏览器无法直接听写，请使用文字输入。";
    return;
  }

  try {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    voiceRecognition = new SpeechRecognition();
    voiceRecognition.lang = "zh-CN";
    voiceRecognition.interimResults = false;
    voiceRecognition.continuous = false;
  } catch (error) {
    voiceRecognition = null;
    toggle.disabled = true;
    toggle.textContent = "不支持语音";
    byId("voice-transcript").textContent = "当前浏览器语音启动不可用，请使用文字输入。";
    return;
  }

  voiceRecognition.onstart = () => {
    voiceListening = true;
    updateVoiceControls();
    toggle.textContent = "正在听";
    byId("voice-transcript").textContent = "正在聆听...";
  };

  voiceRecognition.onend = () => {
    voiceListening = false;
    toggle.textContent = "开始听";
    updateVoiceControls();
  };

  voiceRecognition.onresult = (event) => {
    const result = event.results && event.results[0] && event.results[0][0];
    const transcript = result && result.transcript ? result.transcript : "";
    input.value = transcript;
    void sendVoiceCommand(transcript);
  };

  voiceRecognition.onerror = () => {
    voiceListening = false;
    byId("voice-transcript").textContent = "语音识别失败，请改用文字输入。";
    updateVoiceControls();
  };

  toggle.addEventListener("click", () => {
    if (voiceInFlight || mutationInFlight || voiceListening) return;
    try {
      voiceRecognition.start();
    } catch (error) {
      voiceListening = false;
      byId("voice-transcript").textContent = "语音识别启动失败，请改用文字输入。";
      updateVoiceControls();
    }
  });
}

function renderProducts(productList) {
  products = (productList || []).filter((product) => product.recognition_mode === "vision");
  if (lastState && lastState.cart) syncSimulatorCounts(lastState.cart);
  const host = byId("product-simulator");
  host.replaceChildren();
  for (const product of products) {
    if (!simulatorCounts.has(product.recognition_label)) simulatorCounts.set(product.recognition_label, 0);

    const row = document.createElement("div");
    row.className = "product-row";
    const copy = document.createElement("div");
    copy.className = "product-copy";
    const name = document.createElement("strong");
    name.textContent = product.name;
    const price = document.createElement("small");
    price.textContent = `${product.recognition_label} / ${product.price_display}`;
    copy.append(name, price);

    const controls = document.createElement("div");
    controls.className = "quantity-control";
    const minus = document.createElement("button");
    minus.className = "tool-button";
    minus.type = "button";
    minus.textContent = "−";
    minus.setAttribute("aria-label", `减少${product.name}`);
    const value = document.createElement("span");
    value.className = "quantity-value";
    value.textContent = String(simulatorCounts.get(product.recognition_label));
    const plus = document.createElement("button");
    plus.className = "tool-button";
    plus.type = "button";
    plus.textContent = "+";
    plus.setAttribute("aria-label", `增加${product.name}`);

    const adjust = (delta) => {
      const current = simulatorCounts.get(product.recognition_label) || 0;
      const next = Math.max(0, current + delta);
      simulatorCounts.set(product.recognition_label, next);
      value.textContent = String(next);
      void sendSimulation();
    };
    minus.addEventListener("click", () => adjust(-1));
    plus.addEventListener("click", () => adjust(1));
    controls.append(minus, value, plus);
    row.append(copy, controls);
    host.append(row);
  }
}

async function loadProducts() {
  if (products.length || productLoadInFlight) return;
  productLoadInFlight = true;
  try {
    const productResponse = await requestJson("/api/products");
    renderProducts(productResponse.products);
    if (productRetryTimer) {
      window.clearTimeout(productRetryTimer);
      productRetryTimer = null;
    }
  } catch (error) {
    byId("simulator-state").textContent = "商品目录加载失败，正在重试";
    if (!productRetryTimer) {
      productRetryTimer = window.setTimeout(() => {
        productRetryTimer = null;
        void loadProducts();
      }, 1000);
    }
  } finally {
    productLoadInFlight = false;
  }
}

function bindPaymentActions() {
  const dialog = byId("payment-dialog");
  const methods = byId("payment-methods");
  const confirm = byId("payment-confirm-button");
  if (!dialog || !methods || !confirm) return;

  methods.addEventListener("click", (event) => {
    const button = event.target.closest("button[data-payment-method]");
    if (!button || paymentInFlight || !activePaymentOrder) return;
    selectedPaymentMethod = button.dataset.paymentMethod;
    renderPaymentDialog();
  });
  confirm.addEventListener("click", () => void submitDemoPayment());
  dialog.addEventListener("close", () => {
    activePaymentOrder = null;
    paymentInFlight = false;
  });
}

function bindActions() {
  for (const [id, action] of [["bind-device-button", "bind"], ["release-device-button", "release"]]) {
    byId(id).addEventListener("click", async () => {
      byId(id).disabled = true;
      try {
        renderState(await requestJson(`/api/cart/device/${action}`, {method: "POST", body: "{}"}));
        showToast(action === "bind" ? "已连接，请将商品移出镜头后重新放入" : "设备已释放");
      } catch (error) { showToast(error.message); }
      finally { byId(id).disabled = false; }
    });
  }
  byId("checkout-button").addEventListener("click", () => void checkout());
  byId("clear-button").addEventListener("click", () => void clearCart());
  byId("send-empty-snapshot").addEventListener("click", () => {
    for (const product of products) simulatorCounts.set(product.recognition_label, 0);
    renderProducts(products);
    void sendSimulation(true);
  });
  const cameraFrame = byId("camera-frame");
  cameraFrame.addEventListener("error", () => {
    if (networkVideoUrl) {
      failedNetworkVideoUrl = networkVideoUrl;
      networkVideoUrl = null;
      showToast("WiFi 视频暂不可用，已切换到串口画面");
      if (lastState) renderCamera(lastState.camera || {});
      return;
    }
    requestedCameraSequence = null;
    releaseCurrentCameraObjectUrl();
    setCameraPlaceholder(cameraFrame);
    byId("camera-status").textContent = "画面加载失败";
    byId("camera-status").className = "camera-status camera-error";
  });
  window.addEventListener("beforeunload", releaseCurrentCameraObjectUrl, { once: true });
}

async function initialize() {
  bindActions();
  bindPaymentActions();
  bindVoiceActions();
  try {
    const [state, video] = await Promise.all([
      requestJson("/api/state"),
      requestJson("/api/video/config"),
    ]);
    state.video = video;
    renderState(state);
  } catch (error) {
    showToast(error.message);
  }
  void loadProducts();
  window.setInterval(refreshState, 1000);
}

initialize();
