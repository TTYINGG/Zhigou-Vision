export const tabStorageKey = "zhigou.browser-tab";

// Web Locks arbitrate ownership even when another renderer is busy or frozen.
export async function claimTabSession(storage, locks, createSelector) {
  let selector = storage.getItem(tabStorageKey);
  if (!/^[a-f0-9]{32}$/.test(selector || "")) selector = createSelector();
  if (!locks) {
    // Never trust copied sessionStorage without an ownership primitive.
    selector = createSelector();
    storage.setItem(tabStorageKey, selector);
    return { selector, release() {} };
  }
  for (;;) {
    const claim = await new Promise((resolve, reject) => {
      locks.request(`zhigou.tab.${selector}`, { ifAvailable: true }, lock => {
        if (!lock) { resolve(null); return; }
        return new Promise(release => resolve({ selector, release }));
      }).catch(reject);
    });
    if (claim) {
      storage.setItem(tabStorageKey, selector);
      return claim;
    }
    selector = createSelector();
  }
}
