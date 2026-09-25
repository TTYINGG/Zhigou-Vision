<script setup>
import { ref, onMounted, onUnmounted } from "vue";
import { api, post, act, browserMediaUrl } from "@/shared/api";
const data = ref(null),
  state = ref(null),
  error = ref(""),
  frame = ref(""),
  frameError = ref(false),
  busy = ref(false);
let timer,
  alive = true;
async function load() {
  try {
    const [a, b] = await Promise.all([api("/admin/device"), api("/state")]);
    if (alive) {
      data.value = a;
      state.value = b;
      error.value = "";
      const wifi = a.video?.connected && a.video?.available
        && !a.video?.stale && a.video?.stage === "streaming";
      const usb = b.camera?.available && !b.camera?.stale;
      frame.value = b.device?.cart_binding === "busy" ? ""
        : wifi ? browserMediaUrl(`/api/video/frame?t=${Date.now()}`)
          : usb ? browserMediaUrl(`/api/camera/frame?t=${Date.now()}`) : "";
      frameError.value = false;
    }
  } catch (e) {
    error.value = e.message;
  }
}
async function control(command, target_fps) {
  busy.value = true;
  await act(() =>
    post("/video/control", { command, ...(target_fps ? { target_fps } : {}) }),
  );
  await load();
  busy.value = false;
}
async function poll() {
  await load();
  if (alive) timer = setTimeout(poll, 5000);
}
onMounted(poll);
onUnmounted(() => {
  alive = false;
  clearTimeout(timer);
});
</script>
<template>
  <p class="hint">
    设备识别与视频链路独立显示。设备离线时请检查 USB
    接线与心跳；视频异常时请检查摄像头和网络连接。
  </p>
  <p v-if="error" class="error-message">
    {{ error }} <button @click="load">重试</button>
  </p>
  <div class="two-columns" v-if="data">
    <section class="panel">
      <h2>识别终端</h2>
      <div class="device-status">
        <span class="live-dot" :class="{ offline: !data.terminal?.online }" />{{
          data.terminal?.online ? "设备在线" : "设备离线或无响应"
        }}
      </div>
      <p>{{ data.message }}</p>
      <p class="muted">
        串口：{{ state?.server?.serial_reader?.active_port || "未连接" }}
      </p>
      <p class="muted">
        {{ state?.server?.serial_reader?.enabled ? "硬件模式" : "无硬件模式" }}
      </p>
      <p class="muted">
        视频链路：{{ data.video?.connected ? "已连接" : "未连接" }} ·
        当前帧率：{{ data.performance?.active_fps || 0 }} FPS
      </p>
      <p class="muted">
        推理耗时：{{ data.performance?.inference_ms || 0 }} ms
      </p>
      <label
        >视频目标帧率<select
          :value="data.performance?.target_fps"
          :disabled="busy"
          @change="control('TARGET_FPS', Number($event.target.value))"
        >
          <option
            v-for="fps in data.controls?.target_fps_values"
            :key="fps"
            :value="fps"
          >
            {{ fps }} FPS
          </option>
        </select></label
      >
      <div class="toolbar">
        <button :disabled="busy" @click="control('START')">启动视频</button
        ><button :disabled="busy" @click="control('STOP')">停止视频</button>
      </div>
    </section>
    <section class="panel">
      <h2>摄像头预览</h2>
      <img
        v-if="frame && !frameError"
        class="camera-frame"
        :src="frame"
        alt="设备实时画面"
        @error="frameError = true"
      />
      <div v-else class="empty">
        <img
          class="device-illustration"
          src="/images/smart-cart-device.png"
          alt="智能购物车设备示意图"
        />
        <p>{{ state?.device?.cart_binding === "busy" ? "设备正由其他登录会话使用" : "暂无可用画面，请检查设备与视频链路。" }}</p>
      </div>
    </section>
  </div>
  <section v-if="data?.alerts?.length" class="panel">
    <h2>设备提醒</h2>
    <article v-for="alert in data.alerts" :key="alert.code" class="hint">
      <b>{{ alert.title }}</b>
      <p>{{ alert.detail }}</p>
    </article>
  </section>
</template>
