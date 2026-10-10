import { uuid } from "./uuid.js";
import { onScopeDispose, shallowRef } from "vue";

export const confirmation = shallowRef(null);
let pending = null;
let router = null;
export const operationQuery = "operation";

function finish(accepted = false) {
  const request = pending;
  pending = null;
  confirmation.value = null;
  request?.resolve(accepted === true);
}

export function bindConfirmationRouter(instance) {
  router = instance;
  const removeHook = router.afterEach((to, from, failure) => {
    if (failure || !pending) return;
    if (to.query[operationQuery] === pending.id) return;
    finish(to.fullPath === pending.source && pending.accepted === true);
  });
  return () => { removeHook(); router = null; };
}

export function settleConfirmation(accepted = false) {
  if (!pending || pending.returning) return;
  if (router && router.currentRoute.value.query[operationQuery] === pending.id) {
    pending.accepted = accepted === true;
    pending.returning = true;
    confirmation.value = { ...confirmation.value, returning: true };
    router.back();
  } else finish(accepted);
}

export function useConfirm() {
  const owner = Symbol("confirmation-owner");
  onScopeDispose(() => {
    if (pending?.owner === owner) finish(false);
  });
  return (message, options = {}) => {
    // A second click must not create a second mutation after confirmation.
    if (pending) return Promise.resolve(false);
    return new Promise((resolve) => {
      const id = uuid();
      pending = { owner, resolve, id, source: router?.currentRoute.value.fullPath };
      confirmation.value = {
        title: "操作确认",
        confirmText: "确认继续",
        cancelText: "取消",
        danger: false,
        presentation: "dialog",
        ...options,
        message,
      };
      if (router && confirmation.value.presentation === "page") {
        const route = router.currentRoute.value;
        router.push({ path: route.path, query: { ...route.query, [operationQuery]: id }, hash: route.hash })
          .then((failure) => { if (failure && pending?.id === id) finish(false); })
          .catch(() => { if (pending?.id === id) finish(false); });
      }
    });
  };
}
