const theme = require('./utils/theme');
const api = require('./utils/api');
const { USE_CLOUD_PROXY, CLOUD_ENV_ID } = require('./utils/config');

App({
  globalData: {
    pendingStudioGarment: null,
    pendingEditOutfit: null,
    autoRandomStudio: false,
  },
  onLaunch() {
    theme.getTheme();
    if (USE_CLOUD_PROXY && CLOUD_ENV_ID && wx.cloud) {
      wx.cloud.init({
        env: CLOUD_ENV_ID,
        traceUser: true,
      });
    }
    setTimeout(() => {
      try {
        api.pruneLocalCache();
      } catch (e) {}
    }, 2500);
  },
});
