const api = require('../../utils/api');
const themeUtil = require('../../utils/theme');
const { BASE_URL, USE_CLOUD_PROXY, CLOUD_ENV_ID } = require('../../utils/config');

const LOGIN_STORAGE_KEY = 'suhm_logged_in_v1';
const MODEL_PREF_KEY = 'studio_doll_model_v1';

const LIGHT_LABELS = {
  auto: '跟随主题',
  natural: '自然棚拍',
  warm: '暖调漫射',
  dark: '暗调展厅',
};

const GENDER_LABELS = {
  male: '男模',
  female: '女模',
  unisex: '通用',
};

Page({
  data: {
    theme: 'white',
    themeName: '纯白 DIY',
    isDark: false,
    iconSuffix: '',
    primaryIconSuffix: '-white',
    placeholderColor: '#98A1AE',
    themeList: themeUtil.THEME_LIST,
    prefs: themeUtil.DEFAULT_PREFS,
    profileLoading: true,
    stats: { garment_count: 0, outfit_count: 0, wear_log_count: 0 },
    stickerSummary: '暖白原木 · 白框磨砂玻璃 · 极简奶白衣架',
    prefSummary: '女模 · 双列货架 · 跟随主题',
    aiProviderSummary: '供应商与模型配置',
    themeSheetOpen: false,
    prefSheetOpen: false,
    syncClosetOnTheme: false,
    cacheSizeText: '0 B',
    clearingCache: false,
    profile: {
      uid_tag: '',
      nickname: '微信用户',
      avatar_full_url: '',
      gender: 'unisex',
      height_cm: 170,
      is_owner: false,
    },
    versionText: 'SUHM v2.17.1',
  },

  onShow() {
    themeUtil.applyTheme(this, { isTabPage: true });
    this._refreshSummaries();
    this.loadAll();
  },

  onPullDownRefresh() {
    this._refreshSummaries();
    this.loadAll().finally(() => wx.stopPullDownRefresh());
  },

  noop() {},

  _refreshSummaries(profileOverride) {
    const c = themeUtil.getResolvedCloset();
    const prefs = themeUtil.getPrefs();
    const prof = profileOverride || this.data.profile || {};
    const gTxt = GENDER_LABELS[prof.gender] || '通用';
    const colTxt = prefs.gridCols === 3 ? '三列货架' : '双列货架';
    const lightTxt = LIGHT_LABELS[prefs.default3dLight] || '跟随主题';
    this.setData({
      prefs,
      stickerSummary: `${c.bodyName} · ${c.doorName} · ${c.hangerName}衣架`,
      prefSummary: `${gTxt} · ${colTxt} · ${lightTxt}`,
    });
  },

  async loadAll() {
    try {
      const [me, meta] = await Promise.all([
        api.getMe().catch(() => null),
        api.getMeta().catch(() => null),
      ]);
      const updates = { profileLoading: false };
      if (me) updates.profile = me;
      if (meta && meta.stats) updates.stats = meta.stats;
      this.setData(updates, () => this._refreshSummaries(me || this.data.profile));
      if (me && me.is_owner) {
        api.listAiProviders().then((pRes) => {
          const act = pRes && pRes.active;
          if (act) {
            this.setData({ aiProviderSummary: `${act.name} · ${act.model}` });
          }
        }).catch(() => {});
      }
    } catch (e) {
      this.setData({ profileLoading: false });
    }
  },

  openThemeSheet() {
    this.setData({ themeSheetOpen: true, prefSheetOpen: false });
  },

  openPrefSheet() {
    const st = api.getLocalCacheStats();
    this.setData({
      prefSheetOpen: true,
      themeSheetOpen: false,
      cacheSizeText: st.sizeText,
    });
  },

  clearLocalCache() {
    if (this.data.clearingCache) return;
    this.setData({ clearingCache: true });
    try {
      const res = api.clearLocalCache();
      this.setData({ clearingCache: false, cacheSizeText: '0 B' });
      wx.showToast({
        title: res.removed > 0 ? `已清理 ${res.sizeText} 缓存` : '暂无可清理缓存',
        icon: 'none',
      });
    } catch (e) {
      this.setData({ clearingCache: false });
      wx.showToast({ title: '清理失败', icon: 'none' });
    }
  },

  closeSheets() {
    this.setData({ themeSheetOpen: false, prefSheetOpen: false });
  },

  async onChooseAvatar(e) {
    const tempPath = e.detail && e.detail.avatarUrl;
    if (!tempPath) return;
    wx.showLoading({ title: '同步头像...' });
    try {
      const me = await api.updateMe({}, tempPath);
      this.setData({ profile: me });
      wx.hideLoading();
      wx.showToast({ title: '头像已更新', icon: 'success' });
    } catch (err) {
      wx.hideLoading();
      wx.showToast({ title: '头像保存失败', icon: 'none' });
    }
  },

  async onNicknameSave(e) {
    const nick = (e.detail && e.detail.value ? e.detail.value : '').trim();
    if (!nick || nick === this.data.profile.nickname) return;
    try {
      const me = await api.updateMe({ nickname: nick });
      this.setData({ profile: me });
      wx.showToast({ title: '昵称已保存', icon: 'none' });
    } catch (err) {}
  },

  async setGender(e) {
    const gender = e.currentTarget.dataset.g;
    const nextProfile = { ...this.data.profile, gender };
    this.setData({ profile: nextProfile }, () => this._refreshSummaries(nextProfile));
    if (gender === 'male' || gender === 'female') {
      try {
        wx.setStorageSync(MODEL_PREF_KEY, gender);
      } catch (err) {}
    }
    try {
      const me = await api.updateMe({ gender });
      this.setData({ profile: me }, () => this._refreshSummaries(me));
    } catch (err) {}
  },

  onToggleSyncCloset(e) {
    this.setData({ syncClosetOnTheme: Boolean(e.detail.value) });
  },

  selectTheme(e) {
    const id = e.currentTarget.dataset.id;
    const cfg = themeUtil.setThemeId(id, { syncCloset: this.data.syncClosetOnTheme });
    themeUtil.applyTheme(this, { isTabPage: true });
    this._refreshSummaries();
    if (wx.vibrateShort) {
      wx.vibrateShort({ type: 'light' });
    }
    wx.showToast({
      title: this.data.syncClosetOnTheme ? `已切换主题并重置衣柜：${cfg.name}` : `已切换主题：${cfg.name}`,
      icon: 'none',
      duration: 1200,
    });
  },

  goAiAdmin() {
    wx.navigateTo({ url: '/pages/ai-admin/index' });
  },

  goDecorateCloset() {
    getApp().globalData.pendingWardrobeAction = 'decorate';
    wx.switchTab({ url: '/pages/wardrobe/index' });
  },

  goPreviewDoorIntro() {
    getApp().globalData.pendingWardrobeAction = 'doorIntro';
    wx.switchTab({ url: '/pages/wardrobe/index' });
  },

  quickRandomOutfit() {
    getApp().globalData.autoRandomStudio = true;
    wx.switchTab({ url: '/pages/studio/index' });
  },

  setGridCols(e) {
    const cols = Number(e.currentTarget.dataset.cols);
    themeUtil.setPrefs({ gridCols: cols });
    this._refreshSummaries();
  },

  setWearMode(e) {
    const mode = e.currentTarget.dataset.mode;
    themeUtil.setPrefs({ wearCountMode: mode });
    this._refreshSummaries();
  },

  setDefaultLight(e) {
    const light = e.currentTarget.dataset.light;
    themeUtil.setPrefs({ default3dLight: light });
    this._refreshSummaries();
  },

  handleLogout() {
    wx.showModal({
      title: '退出当前登录？',
      content: '退出后你的云端衣服、3D 模型与穿搭记录都会保留，随时可重新登录。',
      confirmText: '退出登录',
      confirmColor: '#D64545',
      success: (res) => {
        if (!res.confirm) return;
        try {
          wx.removeStorageSync(LOGIN_STORAGE_KEY);
        } catch (e) {}
        const app = getApp();
        if (app && app.globalData) {
          app.globalData.closetIntroPlayed = false;
        }
        wx.reLaunch({ url: '/pages/login/index' });
      },
    });
  },
});
