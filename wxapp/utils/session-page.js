const api = require('./api');
function clone(value) { return JSON.parse(JSON.stringify(value)); }
function withSession(definition) {
  const initialData = clone(definition.data || {});
  function sync(page) {
    const context = api.getSessionContext();
    if (page.sessionContext === undefined) {
      page.sessionContext = context;
      page.unsubscribeSession = api.subscribeSession(() => sync(page));
    } else if (page.sessionContext !== context) {
      page.sessionContext = context;
      page.loadPromise = null;
      page.checkoutToken = '';
      page.setData(clone(initialData));
      if (typeof page.onSessionReset === 'function') page.onSessionReset();
    }
  }
  Object.keys(definition).forEach((key) => {
    if (typeof definition[key] !== 'function') return;
    const method = definition[key];
    definition[key] = function (...args) { sync(this); return method.apply(this, args); };
  });
  const unload = definition.onUnload;
  definition.onUnload = function (...args) {
    if (unload) unload.apply(this, args);
    if (this.unsubscribeSession) this.unsubscribeSession();
    this.unsubscribeSession = null;
  };
  return definition;
}
async function awaitCurrent(context, promise) {
  const result = await promise;
  if (!api.isSessionCurrent(context)) throw api.createApiError('登录状态或服务器已改变', {code:'SESSION_CHANGED'});
  return result;
}
module.exports = { withSession, awaitCurrent };
