<script setup>
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { CircleHelp, TriangleAlert, X } from "lucide-vue-next";
import { confirmation, settleConfirmation } from "@/shared/confirmation";

const request = computed(() => confirmation.value?.presentation === "dialog" ? confirmation.value : null);
const dialog = ref(null), cancelButton = ref(null);
let previousFocus = null, previousOverflow = null;
function restorePage() {
  if (previousOverflow !== null) document.body.style.overflow = previousOverflow;
  previousOverflow = null;
  if (previousFocus?.isConnected) previousFocus.focus();
  previousFocus = null;
}
function trapFocus(event) {
  const buttons = dialog.value.querySelectorAll("button");
  const first = buttons[0], last = buttons[buttons.length - 1];
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault();
    first.focus();
  }
}
watch(request, (value) => {
  if (value) {
    previousFocus = document.activeElement;
    previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    dialog.value.showModal();
    cancelButton.value.focus();
  } else {
    dialog.value?.close();
    restorePage();
  }
}, { flush: "post" });
onBeforeUnmount(() => {
  if (request.value) settleConfirmation(false);
  restorePage();
});
</script>

<template>
  <Teleport to="body">
    <dialog ref="dialog" class="confirmation-dialog" aria-labelledby="confirmation-title"
      aria-describedby="confirmation-message" @cancel.prevent="settleConfirmation(false)" @keydown.tab="trapFocus">
      <template v-if="request">
        <div class="confirmation-heading">
          <span class="confirmation-icon" :class="{ danger: request.danger }">
            <component :is="request.danger ? TriangleAlert : CircleHelp" :size="24" aria-hidden="true" />
          </span>
          <button class="confirmation-close" aria-label="关闭确认框" @click="settleConfirmation(false)"><X :size="20" aria-hidden="true" /></button>
        </div>
        <h2 id="confirmation-title">{{ request.title }}</h2>
        <p id="confirmation-message">{{ request.message }}</p>
        <div class="confirmation-actions">
          <button ref="cancelButton" @click="settleConfirmation(false)">{{ request.cancelText }}</button>
          <button class="primary" :class="{ 'confirmation-danger': request.danger }" @click="settleConfirmation(true)">{{ request.confirmText }}</button>
        </div>
      </template>
    </dialog>
  </Teleport>
</template>

<style scoped>
.confirmation-dialog { border: 1px solid var(--border); border-radius: 16px; padding: 28px; width: min(440px, calc(100vw - 32px)); max-height: calc(100dvh - 48px); overflow-y: auto; background: #fff; color: #243b31; box-shadow: 0 24px 80px #16302330; }
.confirmation-dialog::backdrop { background: #16302366; backdrop-filter: blur(3px); }
.confirmation-heading { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; }
.confirmation-icon { display: grid; place-items: center; width: 48px; height: 48px; border-radius: 14px; background: #edf3ed; color: var(--green); }
.confirmation-icon.danger { background: #fbefec; color: #b04d40; }
.confirmation-close { border: 0; padding: 6px; color: var(--muted); }
.confirmation-dialog h2 { margin: 20px 0 10px; font-size: 21px; line-height: 1.4; }
.confirmation-dialog p { margin: 0; color: #65776c; line-height: 1.8; white-space: pre-wrap; overflow-wrap: anywhere; }
.confirmation-actions { display: flex; justify-content: flex-end; gap: 12px; margin-top: 28px; }
.confirmation-actions button { min-width: 96px; }
.confirmation-danger { background: #b04d40; border-color: #b04d40; }
.confirmation-danger:hover { background: #923d32; border-color: #923d32; }
button:focus-visible { outline: 2px solid #86ad97; outline-offset: 3px; }
@media (max-width: 480px) { .confirmation-dialog { padding: 22px; } .confirmation-actions button { flex: 1; min-width: 0; } }
</style>
