const api = require('../../utils/api');
const themeUtil = require('../../utils/theme');

function todayStr() {
  const d = new Date();
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
}

Page({
  data: {
    theme: 'gallery',
    isDark: false,
    iconSuffix: '',
    initialLoading: true,
    refreshing: false,
    wearingId: null,
    outfits: [],
    displayOutfits: [],
    occasionFilters: ['全部', '日常通勤', '休闲出街', '约会聚会', '运动健身', '居家舒适', '旅行度假'],
    activeOccasion: '全部',
    wearLogs: [],
    logsExpanded: false,

    // 沉浸式全屏左右滑动穿搭画廊
    galleryOpen: false,
    galleryIdx: 0,
    currentGalleryOutfit: null,
  },

  onShow() {
    themeUtil.applyTheme(this, { isTabPage: true });
    if (this._previewingNative) {
      this._previewingNative = false;
      if (this.data.galleryOpen) {
        this._hideTabBarSafe();
      }
      return;
    }
    if (this.data.galleryOpen) {
      this._hideTabBarSafe();
    } else {
      this._showTabBarSafe(false);
    }
    this.loadAll();
  },

  onHide() {
    if (this._previewingNative) return;
    if (this.data.galleryOpen) {
      this.setData({ galleryOpen: false });
    }
    this._showTabBarSafe(false);
  },

  onUnload() {
    this._showTabBarSafe(false);
  },

  onPullDownRefresh() {
    this.loadAll().finally(() => wx.stopPullDownRefresh());
  },

  _hideTabBarSafe() {
    try {
      wx.hideTabBar({ animation: false, fail() {} });
    } catch (e) {}
  },

  _showTabBarSafe(animate = true) {
    try {
      wx.showTabBar({ animation: !!animate, fail() {} });
    } catch (e) {}
  },

  noop() {},

  toggleLogsExpanded() {
    this.setData({ logsExpanded: !this.data.logsExpanded });
  },

  selectOccasionFilter(e) {
    const occ = e.currentTarget.dataset.occ || '全部';
    const all = this.data.outfits || [];
    const filtered = occ === '全部' ? all : all.filter((o) => o.occasion === occ);
    this.setData({ activeOccasion: occ, displayOutfits: filtered });
  },

  async loadAll() {
    this.setData({ refreshing: true });
    try {
      const [outRes, logRes] = await Promise.all([api.listOutfits(), api.listWearLogs()]);
      const outfits = outRes.items || [];
      const occ = this.data.activeOccasion || '全部';
      const displayOutfits = occ === '全部' ? outfits : outfits.filter((o) => o.occasion === occ);
      const updates = { outfits, displayOutfits, wearLogs: logRes.items || [] };
      if (this.data.galleryOpen) {
        if (!displayOutfits.length) {
          updates.galleryOpen = false;
          updates.currentGalleryOutfit = null;
          this._showTabBarSafe(true);
        } else {
          const safeIdx = Math.min(this.data.galleryIdx, displayOutfits.length - 1);
          updates.galleryIdx = safeIdx;
          updates.currentGalleryOutfit = displayOutfits[safeIdx];
        }
      }
      this.setData(updates);
    } catch (e) {
      wx.showToast({ title: e.message || '加载失败', icon: 'none' });
    } finally {
      this.setData({ initialLoading: false, refreshing: false });
    }
  },

  // ==================== 沉浸式全屏画廊交互 ====================
  openGallery(e) {
    const idx = Number(e.currentTarget.dataset.idx || 0);
    const outfits = this.data.displayOutfits || [];
    if (!outfits.length) return;
    const safeIdx = Math.max(0, Math.min(idx, outfits.length - 1));
    this._hideTabBarSafe();
    this.setData({
      galleryOpen: true,
      galleryIdx: safeIdx,
      currentGalleryOutfit: outfits[safeIdx],
    });
    if (wx.vibrateShort) wx.vibrateShort({ type: 'light' });
  },

  closeGallery() {
    this.setData({ galleryOpen: false });
    this._showTabBarSafe(true);
  },

  onGalleryChange(e) {
    const idx = Number(e.detail.current || 0);
    const outfit = (this.data.displayOutfits || [])[idx] || null;
    this.setData({
      galleryIdx: idx,
      currentGalleryOutfit: outfit,
    });
  },

  prevGallery() {
    const next = Math.max(0, this.data.galleryIdx - 1);
    const outfit = (this.data.displayOutfits || [])[next] || null;
    this.setData({ galleryIdx: next, currentGalleryOutfit: outfit });
  },

  nextGallery() {
    const max = Math.max(0, (this.data.displayOutfits || []).length - 1);
    const next = Math.min(max, this.data.galleryIdx + 1);
    const outfit = (this.data.displayOutfits || [])[next] || null;
    this.setData({ galleryIdx: next, currentGalleryOutfit: outfit });
  },

  previewGalleryPhoto(e) {
    const url = e.currentTarget.dataset.url;
    if (!url) return;
    const urls = (this.data.displayOutfits || [])
      .map((o) => o.cover_full_url)
      .filter((u) => !!u);
    this._previewingNative = true;
    wx.previewImage({
      current: url,
      urls: urls.length ? urls : [url],
    });
  },

  saveGalleryCover() {
    const cur = this.data.currentGalleryOutfit;
    const url = cur && cur.cover_full_url;
    if (!url) {
      wx.showToast({ title: '该方案还没有 AI 大片', icon: 'none' });
      return;
    }
    const doSave = (filePath) => {
      wx.saveImageToPhotosAlbum({
        filePath,
        success: () => wx.showToast({ title: '已保存到手机相册', icon: 'success' }),
        fail: () => wx.showToast({ title: '请允许保存图片到相册', icon: 'none' }),
      });
    };
    if (url.startsWith('http://') || url.startsWith('https://')) {
      // wxfile:// 或 http://usr/... 缓存路径可以直接 saveImageToPhotosAlbum，公网 URL 先 downloadFile
      if (url.startsWith('http://usr/') || url.startsWith('https://usr/')) {
        doSave(url);
      } else {
        wx.showLoading({ title: '下载原图中...' });
        wx.downloadFile({
          url,
          success: (res) => {
            wx.hideLoading();
            if (res.tempFilePath) doSave(res.tempFilePath);
            else wx.showToast({ title: '图片下载失败', icon: 'none' });
          },
          fail: () => {
            wx.hideLoading();
            wx.showToast({ title: '图片下载失败', icon: 'none' });
          },
        });
      }
    } else {
      doSave(url);
    }
  },

  editGalleryOutfit() {
    const o = this.data.currentGalleryOutfit;
    if (!o) return;
    this.setData({ galleryOpen: false });
    this._showTabBarSafe(false);
    getApp().globalData.pendingEditOutfit = o;
    wx.switchTab({ url: '/pages/studio/index' });
  },

  async wearGalleryOutfit() {
    const o = this.data.currentGalleryOutfit;
    if (!o) return;
    await this._doWearToday(o.id);
  },

  deleteGalleryOutfit() {
    const o = this.data.currentGalleryOutfit;
    if (!o) return;
    wx.showModal({
      title: '删除这套穿搭？',
      content: `确定删除「${o.name}」吗？衣柜里的单品不会被删除。`,
      confirmColor: '#D64545',
      success: async (res) => {
        if (!res.confirm) return;
        try {
          await api.deleteOutfit(o.id);
          wx.showToast({ title: '已删除', icon: 'success' });
          await this.loadAll();
        } catch (err) {
          wx.showToast({ title: err.message || '删除失败', icon: 'none' });
        }
      },
    });
  },

  // ==================== 列表卡片快捷操作 ====================
  editOutfit(e) {
    const o = this.data.displayOutfits[e.currentTarget.dataset.idx];
    if (!o) return;
    getApp().globalData.pendingEditOutfit = o;
    wx.switchTab({ url: '/pages/studio/index' });
  },

  async wearToday(e) {
    const id = Number(e.currentTarget.dataset.id);
    await this._doWearToday(id);
  },

  async _doWearToday(id) {
    if (!id || this.data.wearingId) return;
    this.setData({ wearingId: id });
    const today = todayStr();
    try {
      await api.saveWearLog({
        wear_date: today,
        outfit_id: id,
        mood: '今日 OOTD 已打卡',
      });
      wx.showToast({ title: `已打卡 ${today}`, icon: 'success' });
      await this.loadAll();
    } catch (err) {
      wx.showToast({ title: err.message || '打卡失败', icon: 'none' });
    } finally {
      this.setData({ wearingId: null });
    }
  },

  onShareAppMessage() {
    return {
      title: '我的 3D 智能衣柜穿搭 Lookbook',
      path: '/pages/outfits/index',
      imageUrl: '/assets/share-cover.jpg',
    };
  },
});
