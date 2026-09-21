const api = require("./utils/api");

App({
  globalData: {
    apiBaseUrl: "",
  },

  onLaunch() {
    this.globalData.apiBaseUrl = api.getBaseUrl();
  },
});
