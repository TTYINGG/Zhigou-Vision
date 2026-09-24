import { onScopeDispose, shallowRef } from "vue";

export const confirmation = shallowRef(null);
let pending = null;

export function settleConfirmation(accepted = false) {
  const request = pending;
  pending = null;
  confirmation.value = null;
  request?.resolve(accepted === true);
}

export function useConfirm() {
  const owner = Symbol("confirmation-owner");
  onScopeDispose(() => {
    if (pending?.owner === owner) settleConfirmation(false);
  });
  return (message, options = {}) => {
    // A second click must not create a second mutation after confirmation.
    if (pending) return Promise.resolve(false);
    return new Promise((resolve) => {
      pending = { owner, resolve };
      confirmation.value = {
        title: "操作确认",
        confirmText: "确认继续",
        cancelText: "取消",
        danger: false,
        ...options,
        message,
      };
    });
  };
}
