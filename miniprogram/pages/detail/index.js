const api = require('../../utils/api');
const themeUtil = require('../../utils/theme');

const CAT_LABELS = {
  top: '上衣',
  outer: '外套',
  bottom: '下装',
  dress: '连衣裙',
  shoes: '鞋子',
  bag: '包包',
  accessory: '配饰',
};

const CATEGORY_OPTIONS = [
  { key: 'top', label: '上衣' },
  { key: 'outer', label: '外套' },
  { key: 'bottom', label: '下装' },
  { key: 'dress', label: '连衣裙' },
  { key: 'shoes', label: '鞋子' },
  { key: 'bag', label: '包包' },
  { key: 'accessory', label: '配饰' },
];

const SEASON_OPTIONS = ['春', '夏', '秋', '冬', '四季'];

const COLOR_PRESETS = [
  { name: '纯白', hex: '#F5F5F3' },
  { name: '奶杏', hex: '#E8DEC8' },
  { name: '浅灰', hex: '#C4C9D2' },
  { name: '炭黑', hex: '#23262B' },
  { name: '藏青', hex: '#253553' },
  { name: '牛仔蓝', hex: '#5A7AA3' },
  { name: '雾霾蓝', hex: '#8CA4BA' },
  { name: '军绿', hex: '#4E5D47' },
  { name: '焦糖棕', hex: '#8D5B3E' },
  { name: '复古红', hex: '#A83B40' },
  { name: '温柔粉', hex: '#E4B8C4' },
  { name: '香芋紫', hex: '#8B5FA8' },
];

Page({
  data: {
    theme: 'gallery',
    isDark: false,
    iconSuffix: '',
    primaryIconSuffix: '-white',
    id: null,
    garment: null,
    loading: true,
    xrLoading: false,
    xrVisible: true,
    categoryLabel: '',
    isShoes: false,
    canIron: false,
    ironing: false,
    viewMode: 'parallax',
    moreOpen: false,
    autoSpin: true,
    lightPreset: 'natural',
    viewAngle: 'iso',
    angleTick: 0,
    showBackImage: false,

    upgrading: false,
    upgradeProgress: 0,
    upgradeMessage: '',

    xrWidth: 340,
    xrHeight: 300,
    xrRenderWidth: 680,
    xrRenderHeight: 600,
    tiltX: 0,
    tiltY: 0,

    editOpen: false,
    editSaving: false,
    categoryOptions: CATEGORY_OPTIONS,
    seasonOptions: SEASON_OPTIONS,
    colorPresets: COLOR_PRESETS,
    editForm: {
      name: '',
      category: 'top',
      season: '四季',
      color_name: '',
      color_hex: '#888888',
      brand: '',
      tags: '',
      notes: '',
    },
  },

  onLoad(options) {
    const win = wx.getWindowInfo ? wx.getWindowInfo() : wx.getSystemInfoSync();
    const dpr = win.pixelRatio || 2;
    const w = Math.round(win.windowWidth - 28);
    const h = 300;
    this.setData({
      id: options.id,
      lightPreset: themeUtil.resolve3dLightPreset(),
      xrWidth: w,
      xrHeight: h,
      xrRenderWidth: Math.round(w * dpr),
      xrRenderHeight: Math.round(h * dpr),
    });
    this.loadDetail();
  },

  onShow() {
    themeUtil.applyTheme(this);
  },

  onUnload() {
    this._disposed = true;
    this._upgradeSeq = (this._upgradeSeq || 0) + 1;
    if (this._pollTimer) clearTimeout(this._pollTimer);
    if (this._xrFallbackTimer) clearTimeout(this._xrFallbackTimer);
  },

  _remountXrStage() {
    this.setData({ xrVisible: false, xrLoading: true }, () => {
      setTimeout(() => {
        if (this._disposed) return;
        this.setData({ xrVisible: true });
        if (this._xrFallbackTimer) clearTimeout(this._xrFallbackTimer);
        this._xrFallbackTimer = setTimeout(() => {
          if (!this._disposed && this.data.xrLoading) this.setData({ xrLoading: false });
        }, 3200);
      }, 60);
    });
  },

  onXrLoaded() {
    if (this._xrFallbackTimer) clearTimeout(this._xrFallbackTimer);
    this.setData({ xrLoading: false });
  },

  async loadDetail() {
    this.setData({ loading: true });
    try {
      const g = await api.getGarment(this.data.id);
      this.setData({
        garment: g,
        loading: false,
        categoryLabel: CAT_LABELS[g.category] || g.category,
        isShoes: g.category === 'shoes',
        canIron: ['top', 'outer', 'bottom', 'dress'].indexOf(g.category) !== -1,
      });
    } catch (e) {
      this.setData({ loading: false, xrLoading: false });
      wx.showToast({ title: e.message || '加载失败', icon: 'none' });
    }
  },

  switchMode(e) {
    const mode = e.currentTarget.dataset.mode;
    if (!mode || mode === this.data.viewMode) return;
    if (mode === 'xr3d') {
      this.setData({ viewMode: 'xr3d', xrLoading: true });
      if (this._xrFallbackTimer) clearTimeout(this._xrFallbackTimer);
      this._xrFallbackTimer = setTimeout(() => {
        if (!this._disposed && this.data.xrLoading) this.setData({ xrLoading: false });
      }, 2800);
    } else {
      this.setData({ viewMode: 'parallax', xrLoading: false });
    }
  },

  toggleMoreOpen() {
    this.setData({ moreOpen: !this.data.moreOpen });
  },

  previewCutout() {
    const g = this.data.garment;
    if (!g) return;
    const urls = [g.cutout_full_url, g.back_cutout_full_url].filter((u) => !!u);
    if (!urls.length) return;
    const cur = this.data.showBackImage && g.back_cutout_full_url ? g.back_cutout_full_url : g.cutout_full_url;
    wx.previewImage({ current: cur, urls });
  },

  toggleSpin() {
    this.setData({ autoSpin: !this.data.autoSpin });
  },

  setAngle(e) {
    const angle = e.currentTarget.dataset.angle;
    this.setData({
      autoSpin: false,
      viewAngle: angle,
      angleTick: this.data.angleTick + 1,
    });
  },

  setLight(e) {
    this.setData({ lightPreset: e.currentTarget.dataset.light });
  },

  toggleFlatSide() {
    this.setData({ showBackImage: !this.data.showBackImage });
  },

  onCardTouchStart(e) {
    if (e.touches[0]) {
      this._sx = e.touches[0].clientX;
      this._sy = e.touches[0].clientY;
    }
  },

  onCardTouchMove(e) {
    if (!e.touches[0]) return;
    const dx = e.touches[0].clientX - (this._sx || 0);
    const dy = e.touches[0].clientY - (this._sy || 0);
    this.setData({
      tiltY: Math.max(-24, Math.min(24, dx * 0.22)),
      tiltX: Math.max(-20, Math.min(20, -dy * 0.22)),
    });
  },

  onCardTouchEnd() {
    this.setData({ tiltX: 0, tiltY: 0 });
  },

  async ironGarment() {
    if (this.data.ironing || this.data.upgrading) return;
    const seq = (this._upgradeSeq || 0) + 1;
    this._upgradeSeq = seq;
    if (this._pollTimer) clearTimeout(this._pollTimer);

    this.setData({
      ironing: true,
      upgradeProgress: 16,
      upgradeMessage: '正在熨平褶皱、拉直版型...',
    });

    try {
      const start = await api.startIronGarment(this.data.id);
      const jobId = start && start.job_id;
      if (!jobId) throw new Error('启动熨平任务失败');
      for (let attempt = 0; attempt < 75; attempt += 1) {
        if (this._disposed || this._upgradeSeq !== seq) return;
        await new Promise((resolve) => {
          this._pollTimer = setTimeout(resolve, 1200);
        });
        if (this._disposed || this._upgradeSeq !== seq) return;
        const st = await api.getIronStatus(jobId);
        if (this._disposed || this._upgradeSeq !== seq) return;
        if (st.status === 'done' && st.garment) {
          this.setData({
            garment: st.garment,
            ironing: false,
            upgradeProgress: 100,
            upgradeMessage: '',
            viewMode: 'parallax',
          });
          this._remountXrStage();
          wx.showToast({ title: '已完成熨平整理', icon: 'success' });
          return;
        }
        if (st.status === 'error') {
          this.setData({ ironing: false });
          wx.showToast({ title: st.message || '熨平失败', icon: 'none' });
          return;
        }
        this.setData({
          upgradeProgress: Math.min(92, Math.max(st.progress || 24, this.data.upgradeProgress + 4)),
          upgradeMessage: st.message || '正在拉直熨平中...',
        });
      }
      this.setData({ ironing: false });
      wx.showToast({ title: '熨平超时，请稍后再试', icon: 'none' });
    } catch (e) {
      if (this._disposed || this._upgradeSeq !== seq) return;
      this.setData({ ironing: false });
      wx.showToast({ title: (e && e.message) || '熨平失败', icon: 'none' });
    }
  },

  addOrUpdateBack() {
    wx.chooseMedia({
      count: 1,
      mediaType: ['image'],
      sourceType: ['camera', 'album'],
      success: async (res) => {
        if (!res.tempFiles || !res.tempFiles.length) return;
        wx.showLoading({ title: '正在融合双面 3D...' });
        try {
          const r = await api.uploadBackPhoto(this.data.id, res.tempFiles[0].tempFilePath);
          wx.hideLoading();
          this.setData({ garment: r.garment });
          this._remountXrStage();
          wx.showToast({ title: '双面 3D 已更新', icon: 'success' });
        } catch (e) {
          wx.hideLoading();
          wx.showToast({ title: e.message || '融合失败', icon: 'none' });
        }
      },
    });
  },

  upgrade3D() {
    if (this.data.upgrading) return;
    wx.showActionSheet({
      itemList: [
        'AI 真 360° 立体建模（本地显卡 TripoSR）',
        '高清贴图双面 3D（保复杂印花锐利）',
      ],
      success: (res) => {
        const engine = res.tapIndex === 0 ? 'triposr' : 'hd';
        this._runUpgrade3D(engine);
      },
    });
  },

  async _runUpgrade3D(engine = 'auto') {
    if (this.data.upgrading) return;
    const seq = (this._upgradeSeq || 0) + 1;
    this._upgradeSeq = seq;
    if (this._pollTimer) clearTimeout(this._pollTimer);

    this.setData({
      upgrading: true,
      upgradeProgress: 12,
      upgradeMessage: engine === 'triposr' ? '正在提交本地 RTX 4060 Ti 真 360° 建模...' : '正在提交高清双面 3D 精雕...',
    });

    try {
      await api.startUpgrade3D(this.data.id, engine);
      // 顺序轮询：严格等上一次请求返回后再发下一次，彻底杜绝多个并发回调重复弹窗
      for (let attempt = 0; attempt < 60; attempt += 1) {
        if (this._disposed || this._upgradeSeq !== seq) return;
        await new Promise((resolve) => {
          this._pollTimer = setTimeout(resolve, 1100);
        });
        if (this._disposed || this._upgradeSeq !== seq) return;

        const st = await api.get3DStatus(this.data.id);
        if (this._disposed || this._upgradeSeq !== seq) return;

        this.setData({
          upgradeProgress: st.progress || 0,
          upgradeMessage: st.message || '正在重建...',
        });

        if (st.status === 'ready') {
          this.setData({ upgrading: false, garment: st.garment });
          this._remountXrStage();
          wx.showToast({ title: '3D 模型已更新', icon: 'success', duration: 1800 });
          return;
        }
        if (st.status === 'error') {
          this.setData({ upgrading: false });
          wx.showToast({ title: st.message || '重建失败', icon: 'none' });
          return;
        }
      }
      if (!this._disposed && this._upgradeSeq === seq) {
        this.setData({ upgrading: false });
        wx.showToast({ title: '重建超时，请稍后刷新', icon: 'none' });
      }
    } catch (e) {
      if (!this._disposed && this._upgradeSeq === seq) {
        this.setData({ upgrading: false });
        wx.showToast({ title: (e && e.message) || '启动重建失败', icon: 'none' });
      }
    }
  },

  async markWorn() {
    const g = await api.wearGarment(this.data.id);
    this.setData({ garment: g });
    wx.showToast({ title: `已穿 ${g.wear_count} 次`, icon: 'success' });
  },

  async toggleFav() {
    const g = await api.toggleFavorite(this.data.id, !this.data.garment.is_favorite);
    this.setData({ garment: g });
  },

  noop() {},

  openEditSheet() {
    const g = this.data.garment;
    if (!g) return;
    this.setData({
      editOpen: true,
      editSaving: false,
      editForm: {
        name: g.name || '',
        category: g.category || 'top',
        season: g.season || '四季',
        color_name: g.color_name || '',
        color_hex: g.color_hex || '#888888',
        brand: g.brand || '',
        tags: g.tags || (Array.isArray(g.tags_list) ? g.tags_list.join(',') : ''),
        notes: g.notes || '',
      },
    });
  },

  closeEditSheet() {
    if (this.data.editSaving) return;
    this.setData({ editOpen: false });
  },

  onEditInput(e) {
    const field = e.currentTarget.dataset.field;
    if (!field) return;
    this.setData({ [`editForm.${field}`]: e.detail.value });
  },

  pickEditCategory(e) {
    const key = e.currentTarget.dataset.key;
    if (!key) return;
    this.setData({ 'editForm.category': key });
  },

  pickEditSeason(e) {
    const season = e.currentTarget.dataset.season;
    if (!season) return;
    this.setData({ 'editForm.season': season });
  },

  pickEditColor(e) {
    const { name, hex } = e.currentTarget.dataset;
    if (!name || !hex) return;
    this.setData({
      'editForm.color_name': name,
      'editForm.color_hex': hex,
    });
  },

  async saveGarmentEdits() {
    if (this.data.editSaving) return;
    const f = this.data.editForm || {};
    const name = (f.name || '').trim();
    if (!name) {
      wx.showToast({ title: '请填写单品名称', icon: 'none' });
      return;
    }

    const rawTags = (f.tags || '').trim();
    const cleanTags = rawTags
      ? Array.from(new Set(rawTags.split(/[,，、/\s]+/).map((s) => s.trim()).filter(Boolean))).join(',')
      : '';

    const payload = {
      name,
      category: f.category || 'top',
      season: f.season || '四季',
      color_name: (f.color_name || '').trim() || '自然色',
      color_hex: f.color_hex || '#888888',
      brand: (f.brand || '').trim(),
      tags: cleanTags,
      notes: (f.notes || '').trim(),
    };

    this.setData({ editSaving: true });
    try {
      const updated = await api.updateGarment(this.data.id, payload);
      this.setData({
        garment: updated,
        categoryLabel: CAT_LABELS[updated.category] || updated.category,
        isShoes: updated.category === 'shoes',
        canIron: ['top', 'outer', 'bottom', 'dress'].indexOf(updated.category) !== -1,
        editSaving: false,
        editOpen: false,
      });
      wx.showToast({ title: '已保存', icon: 'success' });
    } catch (e) {
      this.setData({ editSaving: false });
      wx.showToast({ title: (e && e.message) || '保存失败', icon: 'none' });
    }
  },

  sendToStudio() {
    getApp().globalData.pendingStudioGarment = this.data.garment;
    wx.switchTab({ url: '/pages/studio/index' });
  },

  removeGarment() {
    wx.showModal({
      title: '确认删除',
      content: '确定把这件单品移出衣柜吗？',
      success: async (res) => {
        if (!res.confirm) return;
        await api.deleteGarment(this.data.id);
        wx.showToast({ title: '已移除', icon: 'success' });
        setTimeout(() => wx.navigateBack(), 400);
      },
    });
  },

  onShareAppMessage() {
    const g = this.data.garment;
    return {
      title: g ? `快看我的 3D 单品：${g.name}` : '3D 智能电子衣柜单品展示',
      path: `/pages/detail/index?id=${this.data.id}`,
      imageUrl: (g && g.cutout_full_url) || '/assets/share-cover.jpg',
    };
  },

  onShareTimeline() {
    const g = this.data.garment;
    return {
      title: g ? `3D 智能衣柜 · ${g.name}` : '3D 智能电子衣柜',
      query: `id=${this.data.id}`,
      imageUrl: (g && g.cutout_full_url) || '/assets/share-cover.jpg',
    };
  },
});
