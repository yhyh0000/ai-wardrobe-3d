const api = require('../../utils/api');
const themeUtil = require('../../utils/theme');
const uploadQueue = require('../../utils/uploadQueue');

const CAT_LABELS = {
  top: '上衣',
  outer: '外套',
  bottom: '下装',
  dress: '连衣裙',
  shoes: '鞋子',
  bag: '包包',
  accessory: '配饰',
};

const SORT_MODES = [
  { id: 'default', label: '默认' },
  { id: 'most_worn', label: '常穿' },
  { id: 'newest', label: '最新' },
  { id: 'least_worn', label: '闲置' },
];

const VIEW_MODE_KEY = 'wardrobe_view_mode_v1';
const STICKER_KEY = 'wardrobe_diy_stickers_v1';
const CUSTOM_STICKER_KEY = 'wardrobe_custom_stickers_v1';
const LOGIN_STORAGE_KEY = 'suhm_logged_in_v1';

const STICKER_CATALOG = [
  { key: 'ootd', label: 'OOTD', src: '/assets/stickers/ootd.svg', wide: true },
  { key: 'tag_vip', label: '专属衣柜', src: '/assets/stickers/tag_vip.svg', wide: true },
  { key: 'tag_look', label: '今日穿搭', src: '/assets/stickers/tag_look.svg', wide: true },
  { key: 'sparkle', label: '星芒', src: '/assets/stickers/sparkle.svg', wide: false },
  { key: 'plant', label: '小绿植', src: '/assets/stickers/plant.svg', wide: false },
  { key: 'candle', label: '香薰蜡烛', src: '/assets/stickers/candle.svg', wide: false },
  { key: 'cat', label: '极简黑猫', src: '/assets/stickers/cat.svg', wide: false },
  { key: 'bow', label: '蝴蝶结', src: '/assets/stickers/bow.svg', wide: false },
  { key: 'heart', label: '小红心', src: '/assets/stickers/heart.svg', wide: false },
  { key: 'bolt', label: '闪电', src: '/assets/stickers/bolt.svg', wide: false },
  { key: 'cloud', label: '云朵', src: '/assets/stickers/cloud.svg', wide: false },
  { key: 'glasses', label: '墨镜', src: '/assets/stickers/glasses.svg', wide: true },
  { key: 'bear_cute', label: '奶萌小熊', src: '/assets/stickers/bear_cute.svg', wide: false },
  { key: 'cloud_smile', label: '微笑云朵', src: '/assets/stickers/cloud_smile.svg', wide: true },
  { key: 'daisy', label: '小雏菊', src: '/assets/stickers/daisy.svg', wide: false },
  { key: 'butterfly', label: '奶油蝴蝶', src: '/assets/stickers/butterfly.svg', wide: false },
  { key: 'rainbow', label: '柔和彩虹', src: '/assets/stickers/rainbow.svg', wide: true },
  { key: 'cherry', label: '甜心樱桃', src: '/assets/stickers/cherry.svg', wide: false },
  { key: 'lightning', label: '潮酷闪电', src: '/assets/stickers/lightning.svg', wide: false },
  { key: 'moon_star', label: '弯月星辰', src: '/assets/stickers/moon_star.svg', wide: false },
];

const STICKER_MAP = STICKER_CATALOG.reduce((acc, item) => {
  acc[item.key] = item;
  return acc;
}, {});

function buildStarterStickers() {
  return {
    interior: [
      { uid: 'in_1', key: 'plant', xPct: 86, yPct: 13.8, scale: 0.85, rotate: 0 },
      { uid: 'in_2', key: 'ootd', xPct: 82, yPct: 75.8, scale: 0.9, rotate: -4 },
      { uid: 'in_3', key: 'sparkle', xPct: 14, yPct: 58.0, scale: 0.72, rotate: 8 },
    ],
    doors: [
      { uid: 'dr_1', key: 'tag_vip', xPct: 27, yPct: 24, scale: 1.05, rotate: -4 },
      { uid: 'dr_2', key: 'sparkle', xPct: 37, yPct: 16.5, scale: 0.78, rotate: 10 },
      { uid: 'dr_3', key: 'ootd', xPct: 73, yPct: 29, scale: 0.98, rotate: 5 },
      { uid: 'dr_4', key: 'cat', xPct: 75, yPct: 77, scale: 0.94, rotate: 3 },
    ],
  };
}

// 计算十六进制色值的「色系整理排序键」：浅白 -> 米灰 -> 暖色 -> 绿 -> 蓝紫 -> 深黑
function colorHarmonyScore(hex) {
  const clean = (hex || '#CCCCCC').replace('#', '');
  if (clean.length !== 6) return 500;
  const r = parseInt(clean.slice(0, 2), 16) / 255;
  const g = parseInt(clean.slice(2, 4), 16) / 255;
  const b = parseInt(clean.slice(4, 6), 16) / 255;
  const max = Math.max(r, g, b);
  const min = Math.min(r, g, b);
  const d = max - min;
  const l = (max + min) / 2;
  const s = d === 0 ? 0 : d / (1 - Math.abs(2 * l - 1));

  // 低饱和度中性色按明度排：纯白/浅灰排最前，炭黑排最后
  if (s < 0.14) {
    if (l > 0.72) return 10 + (1 - l) * 40;
    if (l < 0.24) return 900 + (1 - l) * 40;
    return 120 + (1 - l) * 80;
  }
  let h = 0;
  if (max === r) h = ((g - b) / d + (g < b ? 6 : 0)) * 60;
  else if (max === g) h = ((b - r) / d + 2) * 60;
  else h = ((r - g) / d + 4) * 60;
  return 240 + h * 1.6 + (1 - l) * 20;
}

Page({
  data: {
    theme: 'gallery',
    themeName: '冷调美术馆',
    isDark: false,
    iconSuffix: '',
    primaryIconSuffix: '-white',
    placeholderColor: '#94A0B2',
    prefs: themeUtil.DEFAULT_PREFS,

    // 双展示视图：closet（实景衣柜）| shelf（货架画廊）
    viewMode: 'closet',
    filterOpen: false, // 实景衣柜模式下默认收起搜索与筛选，让首屏完整呈现衣柜
    colorSort: false,
    closetCfg: themeUtil.getResolvedCloset(),
    closetBodies: themeUtil.CLOSET_BODY_LIST,
    closetDoors: themeUtil.CLOSET_DOOR_LIST,
    closetHangers: themeUtil.CLOSET_HANGER_LIST,
    filteredClosetBodies: themeUtil.CLOSET_BODY_LIST,
    filteredClosetDoors: themeUtil.CLOSET_DOOR_LIST,
    filteredClosetHangers: themeUtil.CLOSET_HANGER_LIST,
    bodyGroup: 'all',
    doorGroup: 'all',
    hangerGroup: 'all',

    // 开场走近衣柜 -> 双门打开动画状态
    introActive: false,
    introStage: 'init', // init | approach | waiting | seamglow | opening | fadeout | done

    // 实景衣柜四大真实分区
    closetZones: {
      topShelf: [], // 包包 + 配饰
      hangers: [],  // 上衣 + 外套 + 连衣裙
      pants: [],    // 下装
      shoes: [],    // 鞋子
    },

    // 衣柜四合一 DIY 定制台（选柜体 + 选柜门 + 选衣架 + 柜内/柜门贴纸 + 相册自定义贴纸）
    decorateMode: false,
    diyTab: 'body', // body | door | hanger | sticker
    decorateSurface: 'interior', // interior | doors
    stickerCatalog: STICKER_CATALOG,
    customStickers: [],
    interiorStickers: [],
    doorStickers: [],
    doorStickersLeft: [],
    doorStickersRight: [],
    activeStickers: [],
    selectedStickerUid: '',
    stageW: 350,
    stageH: 580,

    // 「衣柜取出」浮层单品预览卡
    selectedItem: null,

    stats: { garment_count: 0, outfit_count: 0, wear_log_count: 0 },
    categories: [],
    seasons: ['春', '夏', '秋', '冬', '四季'],
    activeCategory: 'all',
    activeSeason: '全部',
    keyword: '',
    onlyFav: false,
    sortIdx: 0,
    sortMode: 'default',
    sortLabel: '默认',

    garments: [],
    displayGarments: [],
    initialLoading: true,
    listLoading: false,
    connectError: '',
    isDomainBlocked: false,
    seeding: false,
    queue: uploadQueue.getSnapshot(),
  },

  onLoad() {
    let hasLoggedIn = false;
    try {
      hasLoggedIn = !!wx.getStorageSync(LOGIN_STORAGE_KEY);
    } catch (e) {}
    if (!hasLoggedIn) {
      this._redirectingLogin = true;
      this._hideTabBarSafe();
      wx.reLaunch({ url: '/pages/login/index' });
      return;
    }

    let savedMode = 'closet';
    try {
      const m = wx.getStorageSync(VIEW_MODE_KEY);
      if (m === 'shelf' || m === 'closet') savedMode = m;
    } catch (e) {}
    this.setData({ viewMode: savedMode });
    themeUtil.applyTheme(this, { isTabPage: true });
    this._dragPos = {};
    this._loadCustomStickers();
    this._loadStickers();

    this._unsubQueue = uploadQueue.subscribe((snap) => {
      this.setData({ queue: snap });
    });
    this._unsubQueueDone = uploadQueue.onTaskDone(() => {
      if (!this.data.initialLoading) {
        this.refreshAll();
      }
    });

    // 每次冷启动小程序播放一次「走近衣柜 -> 双门打开」入场动画
    const app = getApp();
    if (app && app.globalData && !app.globalData.closetIntroPlayed) {
      app.globalData.closetIntroPlayed = true;
      this.playDoorIntro();
    }
  },

  onHide() {
    if (this.data.introActive) {
      this._clearIntroTimers();
      this._introOpened = true;
      this.setData({ introActive: false, introStage: 'done' });
    }
    this._showTabBarSafe(false);
  },

  onUnload() {
    this._clearIntroTimers();
    if (this._t) clearTimeout(this._t);
    this._showTabBarSafe(false);
    if (this._unsubQueue) this._unsubQueue();
    if (this._unsubQueueDone) this._unsubQueueDone();
  },

  onShow() {
    if (this._redirectingLogin) return;
    themeUtil.applyTheme(this, { isTabPage: true });
    if (this.data.introActive) {
      this._hideTabBarSafe();
    } else {
      this._showTabBarSafe(false);
    }
    this.setData({ queue: uploadQueue.getSnapshot() });
    this.refreshAll();

    // 支持从「我的」页面直达「装扮模式」或「开门预览」
    const app = getApp();
    const action = app && app.globalData && app.globalData.pendingWardrobeAction;
    if (action) {
      app.globalData.pendingWardrobeAction = '';
      if (action === 'decorate') {
        this.setData({ viewMode: 'closet', filterOpen: false, selectedItem: null }, () => {
          if (!this.data.decorateMode) this.toggleDecorateMode();
        });
      } else if (action === 'doorIntro') {
        this.setData({ viewMode: 'closet', filterOpen: false, decorateMode: false, selectedItem: null }, () => {
          this.playDoorIntro();
        });
      }
    }
  },

  _hideTabBarSafe() {
    this._tabBarHidden = true;
    try {
      wx.hideTabBar({ animation: false, fail() {} });
    } catch (e) {}
  },

  _showTabBarSafe(animate = true) {
    this._tabBarHidden = false;
    try {
      wx.showTabBar({ animation: !!animate, fail() {} });
    } catch (e) {}
  },

  _clearIntroTimers() {
    if (this._introTimers && this._introTimers.length) {
      this._introTimers.forEach((t) => clearTimeout(t));
    }
    this._introTimers = [];
  },

  playDoorIntro(options) {
    this._clearIntroTimers();
    this._hideTabBarSafe();
    const waitForData = !(options && options.waitForData === false) && this.data.initialLoading;
    this._introWaitData = waitForData;
    this._introApproachDone = false;
    this._introOpened = false;

    this.setData({ introActive: true, introStage: 'init' });
    this._introTimers = [
      // 1. 平稳由远及近走近衣柜（0 ~ 780ms）
      setTimeout(() => {
        this.setData({ introStage: 'approach' });
      }, 45),
      // 2. 停稳在衣柜门前：数据若已加载完立即开门；若仍在拉取衣物，先保持关门轻呼吸等待，绝不提前露骨架屏
      setTimeout(() => {
        this._introApproachDone = true;
        if (!this._introWaitData || !this.data.initialLoading) {
          this._openIntroDoors();
        } else {
          this.setData({ introStage: 'waiting' });
          // 最长兜底 8 秒，避免极端断网一直卡在门外
          const fallbackTimer = setTimeout(() => {
            if (this.data.introActive && !this._introOpened) {
              this._openIntroDoors();
            }
          }, 8000);
          this._introTimers.push(fallbackTimer);
        }
      }, 780),
    ];
  },

  _maybeOpenIntroDoors() {
    if (this.data.introActive && this._introApproachDone && !this._introOpened) {
      this._openIntroDoors();
    }
  },

  _openIntroDoors() {
    if (this._introOpened) return;
    this._introOpened = true;
    this._clearIntroTimers();
    // 门缝先透出一道感应暖光（0 ~ 180ms）
    this.setData({ introStage: 'seamglow' });
    this._introTimers = [
      // 阻尼合页优雅缓开（180 ~ 1460ms），此时门后真实衣物已全部就绪
      setTimeout(() => {
        this.setData({ introStage: 'opening' });
        if (wx.vibrateShort) {
          wx.vibrateShort({ type: 'light' });
        }
      }, 180),
      // 镜头轻推半步，柔和溶入真实可交互衣柜（1420 ~ 1960ms）
      setTimeout(() => {
        this.setData({ introStage: 'fadeout' });
      }, 1420),
      setTimeout(() => {
        this.setData({ introActive: false, introStage: 'done' });
        this._showTabBarSafe(true);
      }, 1960),
    ];
  },

  skipIntro() {
    this._clearIntroTimers();
    this._introOpened = true;
    this.setData({ introActive: false, introStage: 'done' });
    this._showTabBarSafe(true);
  },

  toggleFilterDrawer() {
    this.setData({ filterOpen: !this.data.filterOpen });
  },

  switchViewMode(e) {
    const mode = e.currentTarget.dataset.mode;
    if (!mode || mode === this.data.viewMode) return;
    try {
      wx.setStorageSync(VIEW_MODE_KEY, mode);
    } catch (err) {}
    const updates = { viewMode: mode, selectedItem: null, decorateMode: false, selectedStickerUid: '' };
    // 切入实景衣柜时自动展示全部品类，让四层衣柜都饱满呈现
    if (mode === 'closet' && this.data.activeCategory !== 'all') {
      updates.activeCategory = 'all';
      this.setData(updates, () => this.loadGarments());
    } else {
      this.setData(updates);
    }
  },

  // ==================== 衣柜 DIY 贴纸装扮系统 ====================
  _getDefaultStageSize() {
    let winW = 375;
    try {
      const info = wx.getWindowInfo ? wx.getWindowInfo() : wx.getSystemInfoSync();
      if (info && info.windowWidth) winW = info.windowWidth;
    } catch (e) {}
    // gallery-wrap 左右各 24rpx 边距 -> 内容宽 = 702rpx，舞台高 = 1160rpx
    const rpx = winW / 750;
    return {
      w: Math.round(702 * rpx),
      h: Math.round(1160 * rpx),
    };
  },

  _loadCustomStickers() {
    let list = [];
    try {
      const saved = wx.getStorageSync(CUSTOM_STICKER_KEY);
      if (Array.isArray(saved)) {
        list = saved.filter((it) => it && it.id && it.src);
      }
    } catch (e) {}
    this.setData({ customStickers: list });
  },

  _saveCustomStickers(list) {
    try {
      wx.setStorageSync(CUSTOM_STICKER_KEY, list);
    } catch (e) {}
    this.setData({ customStickers: list });
  },

  _loadStickers() {
    let raw = null;
    try {
      const saved = wx.getStorageSync(STICKER_KEY);
      if (saved && typeof saved === 'object' && Array.isArray(saved.interior) && Array.isArray(saved.doors)) {
        raw = saved;
      }
    } catch (e) {}
    if (!raw) {
      raw = buildStarterStickers();
    }
    this._rawStickers = raw;
    const sz = this._getDefaultStageSize();
    this._syncStickerViews(sz.w, sz.h);
  },

  _saveStickers() {
    try {
      wx.setStorageSync(STICKER_KEY, this._rawStickers);
    } catch (e) {}
  },

  _enrichStickerList(list, stageW, stageH) {
    const boxW = stageW * (128 / 702);
    const boxH = stageW * (128 / 702);
    return (list || [])
      .filter((it) => (it.isCustom && it.customSrc) || STICKER_MAP[it.key])
      .map((it) => {
        const isCustom = Boolean(it.isCustom && it.customSrc);
        const meta = isCustom ? { src: it.customSrc, wide: false } : STICKER_MAP[it.key];
        const xPct = Math.max(6, Math.min(94, Number(it.xPct) || 50));
        const yPct = Math.max(4, Math.min(96, Number(it.yPct) || 50));
        const scale = Math.max(0.55, Math.min(1.85, Number(it.scale) || 1));
        const rotate = Number(it.rotate) || 0;
        const x = Math.max(0, Math.min(stageW - boxW, (xPct / 100) * stageW - boxW / 2));
        const y = Math.max(0, Math.min(stageH - boxH, (yPct / 100) * stageH - boxH / 2));
        return {
          uid: it.uid,
          key: it.key || 'custom',
          isCustom,
          customSrc: it.customSrc || '',
          src: meta.src,
          wide: meta.wide,
          xPct,
          yPct,
          scale,
          rotate,
          x: Math.round(x),
          y: Math.round(y),
        };
      });
  },

  _syncStickerViews(stageW, stageH, surfaceOverride) {
    const w = stageW || this.data.stageW || 350;
    const h = stageH || this.data.stageH || 580;
    const surface = surfaceOverride || this.data.decorateSurface || 'interior';
    const raw = this._rawStickers || buildStarterStickers();

    const interiorStickers = this._enrichStickerList(raw.interior, w, h);
    const doorStickers = this._enrichStickerList(raw.doors, w, h);
    const doorStickersLeft = doorStickers
      .filter((s) => s.xPct < 50)
      .map((s) => ({ ...s, doorLeftPct: Math.max(12, Math.min(92, s.xPct * 2)) }));
    const doorStickersRight = doorStickers
      .filter((s) => s.xPct >= 50)
      .map((s) => ({ ...s, doorLeftPct: Math.max(8, Math.min(88, (s.xPct - 50) * 2)) }));

    this.setData({
      stageW: w,
      stageH: h,
      decorateSurface: surface,
      interiorStickers,
      doorStickers,
      doorStickersLeft,
      doorStickersRight,
      activeStickers: surface === 'doors' ? doorStickers : interiorStickers,
    });
  },

  _measureStageAndSync(surfaceOverride) {
    const q = wx.createSelectorQuery().in(this);
    q.select('.real-closet-stage').boundingClientRect((rect) => {
      if (rect && rect.width > 100 && rect.height > 100) {
        this._syncStickerViews(rect.width, rect.height, surfaceOverride);
      } else {
        const sz = this._getDefaultStageSize();
        this._syncStickerViews(sz.w, sz.h, surfaceOverride);
      }
    }).exec();
  },

  toggleDecorateMode() {
    if (this.data.viewMode !== 'closet') {
      this.setData({ viewMode: 'closet' });
    }
    const next = !this.data.decorateMode;
    this._dragPos = {};
    this.setData(
      {
        decorateMode: next,
        selectedItem: null,
        selectedStickerUid: '',
      },
      () => {
        if (next) {
          this._measureStageAndSync();
        }
      }
    );
    if (wx.vibrateShort) {
      wx.vibrateShort({ type: 'light' });
    }
  },

  closeDecorateMode() {
    this._dragPos = {};
    this.setData({ decorateMode: false, selectedStickerUid: '' });
    this._saveStickers();
    wx.showToast({ title: '衣柜 DIY 已保存', icon: 'success', duration: 1100 });
  },

  switchDiyTab(e) {
    const tab = e.currentTarget.dataset.tab;
    if (!tab || tab === this.data.diyTab) return;
    this._dragPos = {};
    const targetSurface =
      tab === 'door'
        ? 'doors'
        : tab === 'body' || tab === 'hanger'
          ? 'interior'
          : this.data.decorateSurface;
    this.setData({ diyTab: tab, selectedStickerUid: '' }, () => {
      this._measureStageAndSync(targetSurface);
    });
  },

  switchBodyGroup(e) {
    const group = e.currentTarget.dataset.group || 'all';
    const list =
      group === 'all'
        ? this.data.closetBodies
        : this.data.closetBodies.filter((it) => it.group === group);
    this.setData({ bodyGroup: group, filteredClosetBodies: list });
  },

  switchDoorGroup(e) {
    const group = e.currentTarget.dataset.group || 'all';
    const list =
      group === 'all'
        ? this.data.closetDoors
        : this.data.closetDoors.filter((it) => it.group === group);
    this.setData({ doorGroup: group, filteredClosetDoors: list });
  },

  switchHangerGroup(e) {
    const group = e.currentTarget.dataset.group || 'all';
    const list =
      group === 'all'
        ? this.data.closetHangers
        : this.data.closetHangers.filter((it) => it.group === group);
    this.setData({ hangerGroup: group, filteredClosetHangers: list });
  },

  pickClosetBody(e) {
    const id = e.currentTarget.dataset.id;
    if (!id) return;
    themeUtil.setDiyCombo({ bodyId: id });
    const closetCfg = themeUtil.getResolvedCloset();
    this.setData({ closetCfg });
    if (wx.vibrateShort) {
      wx.vibrateShort({ type: 'light' });
    }
  },

  pickClosetDoor(e) {
    const id = e.currentTarget.dataset.id;
    if (!id) return;
    themeUtil.setDiyCombo({ doorId: id });
    const closetCfg = themeUtil.getResolvedCloset();
    this.setData({ closetCfg });
    if (wx.vibrateShort) {
      wx.vibrateShort({ type: 'light' });
    }
  },

  pickClosetHanger(e) {
    const id = e.currentTarget.dataset.id;
    if (!id) return;
    themeUtil.setDiyCombo({ hangerId: id });
    const closetCfg = themeUtil.getResolvedCloset();
    this.setData({ closetCfg });
    if (wx.vibrateShort) {
      wx.vibrateShort({ type: 'light' });
    }
  },

  switchDecorateSurface(e) {
    const surface = e.currentTarget.dataset.surface;
    if (!surface || surface === this.data.decorateSurface) return;
    this._dragPos = {};
    this.setData({ selectedStickerUid: '' });
    this._measureStageAndSync(surface);
  },

  _pushStickerItem(itemPatch) {
    const surface = this.data.decorateSurface || 'interior';
    if (!this._rawStickers) this._rawStickers = buildStarterStickers();
    const arr = this._rawStickers[surface] || [];
    if (arr.length >= 16) {
      wx.showToast({ title: '当前面最多贴 16 张贴纸', icon: 'none' });
      return;
    }
    const offset = (arr.length % 5) * 4 - 8;
    const uid = `st_${Date.now()}_${Math.floor(Math.random() * 999)}`;
    const newItem = {
      uid,
      xPct: surface === 'doors' ? 28 + (arr.length % 2) * 44 + offset * 0.4 : 50 + offset,
      yPct: surface === 'doors' ? 42 + offset : 26 + (arr.length % 4) * 14,
      scale: 1.0,
      rotate: 0,
      ...itemPatch,
    };
    this._rawStickers[surface] = [...arr, newItem];
    this._saveStickers();
    this._syncStickerViews(this.data.stageW, this.data.stageH, surface);
    this.setData({ selectedStickerUid: uid });
    if (wx.vibrateShort) {
      wx.vibrateShort({ type: 'light' });
    }
  },

  addSticker(e) {
    const key = e.currentTarget.dataset.key;
    if (!STICKER_MAP[key]) return;
    this._pushStickerItem({ key, isCustom: false });
  },

  addSavedCustomSticker(e) {
    const src = e.currentTarget.dataset.src;
    if (!src) return;
    this._pushStickerItem({ key: 'custom', isCustom: true, customSrc: src });
  },

  removeSavedCustomSticker(e) {
    const id = e.currentTarget.dataset.id;
    if (!id) return;
    wx.showModal({
      title: '移除相册贴纸',
      content: '从贴纸库移除这张相册图片吗？（已贴在衣柜上的不受影响）',
      success: (res) => {
        if (!res.confirm) return;
        const next = (this.data.customStickers || []).filter((it) => it.id !== id);
        this._saveCustomStickers(next);
      },
    });
  },

  chooseAlbumSticker() {
    wx.chooseMedia({
      count: 1,
      mediaType: ['image'],
      sourceType: ['album', 'camera'],
      sizeType: ['compressed'],
      success: (res) => {
        const tempPath = res && res.tempFiles && res.tempFiles[0] && res.tempFiles[0].tempFilePath;
        if (!tempPath) return;
        const fs = wx.getFileSystemManager ? wx.getFileSystemManager() : null;
        const onReady = (finalPath) => {
          const cur = (this.data.customStickers || []).slice(0, 11);
          const nextLib = [{ id: `cs_${Date.now()}`, src: finalPath }, ...cur];
          this._saveCustomStickers(nextLib);
          this._pushStickerItem({ key: 'custom', isCustom: true, customSrc: finalPath });
          wx.showToast({ title: '已贴上相册贴纸', icon: 'none', duration: 1200 });
        };
        if (fs && typeof fs.saveFile === 'function') {
          fs.saveFile({
            tempFilePath: tempPath,
            success: (s) => onReady(s.savedFilePath || tempPath),
            fail: () => onReady(tempPath),
          });
        } else {
          onReady(tempPath);
        }
      },
    });
  },

  selectSticker(e) {
    const uid = e.currentTarget.dataset.uid;
    if (!uid) return;
    this.setData({ selectedStickerUid: uid });
  },

  clearStickerSelection() {
    if (this.data.selectedStickerUid) {
      this.setData({ selectedStickerUid: '' });
    }
  },

  onStickerMove(e) {
    const uid = e.currentTarget.dataset.uid;
    const src = e.detail && e.detail.source;
    if (!uid || !src) return;
    if (src === 'touch' || src === 'touch-out-of-bounds' || src === 'friction') {
      this._dragPos[uid] = { x: e.detail.x, y: e.detail.y };
    }
  },

  onStickerTouchEnd(e) {
    const uid = e.currentTarget.dataset.uid;
    const pos = this._dragPos && this._dragPos[uid];
    if (!uid || !pos) return;
    delete this._dragPos[uid];

    const w = this.data.stageW || 350;
    const h = this.data.stageH || 618;
    const box = w * (128 / 698);
    const xPct = Math.max(6, Math.min(94, ((pos.x + box / 2) / w) * 100));
    const yPct = Math.max(4, Math.min(96, ((pos.y + box / 2) / h) * 100));

    const surface = this.data.decorateSurface || 'interior';
    const arr = this._rawStickers[surface] || [];
    this._rawStickers[surface] = arr.map((it) =>
      it.uid === uid
        ? { ...it, xPct: Number(xPct.toFixed(1)), yPct: Number(yPct.toFixed(1)) }
        : it
    );
    this._saveStickers();
    this._syncStickerViews(w, h, surface);
  },

  scaleSelectedSticker(e) {
    const delta = Number(e.currentTarget.dataset.delta || 0);
    const uid = this.data.selectedStickerUid;
    if (!uid || !delta) return;
    const surface = this.data.decorateSurface || 'interior';
    this._rawStickers[surface] = (this._rawStickers[surface] || []).map((it) =>
      it.uid === uid
        ? { ...it, scale: Number(Math.max(0.55, Math.min(1.85, (it.scale || 1) + delta)).toFixed(2)) }
        : it
    );
    this._saveStickers();
    this._syncStickerViews(this.data.stageW, this.data.stageH, surface);
  },

  rotateSelectedSticker(e) {
    const delta = Number(e.currentTarget.dataset.delta || 0);
    const uid = this.data.selectedStickerUid;
    if (!uid || !delta) return;
    const surface = this.data.decorateSurface || 'interior';
    this._rawStickers[surface] = (this._rawStickers[surface] || []).map((it) =>
      it.uid === uid
        ? { ...it, rotate: ((it.rotate || 0) + delta) % 360 }
        : it
    );
    this._saveStickers();
    this._syncStickerViews(this.data.stageW, this.data.stageH, surface);
  },

  deleteSelectedSticker(e) {
    const uid = (e && e.currentTarget && e.currentTarget.dataset && e.currentTarget.dataset.uid) || this.data.selectedStickerUid;
    if (!uid) return;
    const surface = this.data.decorateSurface || 'interior';
    this._rawStickers[surface] = (this._rawStickers[surface] || []).filter((it) => it.uid !== uid);
    this._saveStickers();
    this._syncStickerViews(this.data.stageW, this.data.stageH, surface);
    this.setData({ selectedStickerUid: '' });
  },

  applyStarterStickers() {
    const preset = buildStarterStickers();
    const surface = this.data.decorateSurface || 'interior';
    this._rawStickers[surface] = preset[surface];
    this._saveStickers();
    this._syncStickerViews(this.data.stageW, this.data.stageH, surface);
    this.setData({ selectedStickerUid: '' });
    wx.showToast({ title: '已套用简约推荐贴纸', icon: 'none', duration: 1200 });
  },

  clearSurfaceStickers() {
    const surface = this.data.decorateSurface || 'interior';
    this._rawStickers[surface] = [];
    this._saveStickers();
    this._syncStickerViews(this.data.stageW, this.data.stageH, surface);
    this.setData({ selectedStickerUid: '' });
    wx.showToast({ title: surface === 'doors' ? '已清空柜门贴纸' : '已清空柜内装饰', icon: 'none', duration: 1100 });
  },

  switchClosetStyle(e) {
    const id = e.currentTarget.dataset.id;
    if (!id || id === this.data.theme) return;
    themeUtil.setThemeId(id);
    themeUtil.applyTheme(this, { isTabPage: true });
    if (wx.vibrateShort) {
      wx.vibrateShort({ type: 'light' });
    }
  },

  toggleColorSort() {
    this.setData({ colorSort: !this.data.colorSort }, () => {
      this.applyClientFilterSort();
      wx.showToast({
        title: this.data.colorSort ? '已按色系整理挂好' : '已恢复默认排列',
        icon: 'none',
        duration: 1200,
      });
    });
  },

  onPullDownRefresh() {
    this.refreshAll().finally(() => wx.stopPullDownRefresh());
  },

  async refreshAll() {
    this.setData({ listLoading: true });
    try {
      const meta = await api.getMeta();
      this.setData({
        connectError: '',
        isDomainBlocked: false,
        stats: meta.stats,
        categories: meta.categories,
        seasons: meta.seasons,
      });
      await this.loadGarments();
    } catch (e) {
      const msg = (e && e.message) || '云端连接失败';
      const isDomain = msg.indexOf('domain') !== -1 || msg.indexOf('合法域名') !== -1;
      this.setData({ connectError: msg, isDomainBlocked: isDomain });
      wx.showToast({ title: isDomain ? '请点右上角···打开调试' : '云端连接失败', icon: 'none' });
    } finally {
      this.setData({ initialLoading: false, listLoading: false }, () => {
        this._maybeOpenIntroDoors();
      });
    }
  },

  async loadGarments() {
    this.setData({ listLoading: true });
    try {
      const res = await api.listGarments({
        category: this.data.activeCategory,
        season: this.data.activeSeason,
        keyword: this.data.keyword,
      });
      const enriched = (res.items || []).map((item) => {
        let badgeText = '';
        if (item.category === 'shoes') {
          badgeText = '双脚 3D';
        } else if (item.model_3d_meta && item.model_3d_meta.has_real_back) {
          badgeText = '双面 3D';
        }
        const hangRatio = typeof item.hang_top_ratio === 'number' ? item.hang_top_ratio : 0.11;
        const hangOffsetRpx = -Math.round(18 + hangRatio * 192);
        const introHangOffsetRpx = -Math.round(16 + hangRatio * 146);
        return {
          ...item,
          catLabel: CAT_LABELS[item.category] || '单品',
          badgeText,
          hangOffsetRpx,
          introHangOffsetRpx,
        };
      });
      this.setData({ garments: enriched }, () => this.applyClientFilterSort());
    } catch (e) {
      wx.showToast({ title: e.message || '请先启动后端服务', icon: 'none' });
    } finally {
      this.setData({ listLoading: false });
    }
  },

  applyClientFilterSort() {
    let list = this.data.garments.slice();
    if (this.data.onlyFav) {
      list = list.filter((g) => g.is_favorite);
    }
    const mode = this.data.sortMode;
    if (this.data.colorSort) {
      list.sort((a, b) => colorHarmonyScore(a.color_hex) - colorHarmonyScore(b.color_hex));
    } else if (mode === 'most_worn') {
      list.sort((a, b) => (b.wear_count || 0) - (a.wear_count || 0));
    } else if (mode === 'newest') {
      list.sort((a, b) => (b.id || 0) - (a.id || 0));
    } else if (mode === 'least_worn') {
      list.sort((a, b) => (a.wear_count || 0) - (b.wear_count || 0));
    }

    // 同步按实景衣柜四大分区归位
    const topShelf = [];
    const hangers = [];
    const pants = [];
    const shoes = [];
    list.forEach((g) => {
      if (g.category === 'bag' || g.category === 'accessory') {
        topShelf.push(g);
      } else if (g.category === 'bottom') {
        pants.push(g);
      } else if (g.category === 'shoes') {
        shoes.push(g);
      } else {
        // top / outer / dress 全部挂上主挂衣杆
        hangers.push(g);
      }
    });

    // 若当前打开了取出浮层卡，同步刷新其最新数据（收藏/穿衣次数）
    let selected = this.data.selectedItem;
    if (selected) {
      const fresh = list.find((g) => g.id === selected.id);
      selected = fresh || null;
    }

    this.setData({
      displayGarments: list,
      closetZones: { topShelf, hangers, pants, shoes },
      selectedItem: selected,
    });
  },

  onClosetItemTap(e) {
    const id = Number(e.currentTarget.dataset.id);
    const target = this.data.displayGarments.find((g) => g.id === id);
    if (!target) return;
    if (wx.vibrateShort) {
      wx.vibrateShort({ type: 'light' });
    }
    this.setData({ selectedItem: target });
  },

  closePullout() {
    this.setData({ selectedItem: null });
  },

  noop() {},

  openSelectedDetail() {
    const g = this.data.selectedItem;
    if (!g) return;
    this.setData({ selectedItem: null });
    wx.navigateTo({ url: `/pages/detail/index?id=${g.id}` });
  },

  sendSelectedToStudio() {
    const g = this.data.selectedItem;
    if (!g) return;
    this.setData({ selectedItem: null });
    getApp().globalData.pendingStudioGarment = g;
    wx.switchTab({ url: '/pages/studio/index' });
  },

  async wearSelected() {
    const g = this.data.selectedItem;
    if (!g) return;
    try {
      const updated = await api.wearGarment(g.id);
      const next = this.data.garments.map((it) =>
        it.id === g.id ? { ...it, wear_count: updated.wear_count } : it
      );
      this.setData({ garments: next }, () => this.applyClientFilterSort());
      wx.showToast({ title: `已打卡 · 累计穿 ${updated.wear_count} 次`, icon: 'success' });
    } catch (err) {
      wx.showToast({ title: '打卡失败', icon: 'none' });
    }
  },

  async toggleSelectedFav() {
    const g = this.data.selectedItem;
    if (!g) return;
    try {
      const updated = await api.toggleFavorite(g.id, !g.is_favorite);
      const next = this.data.garments.map((it) =>
        it.id === g.id ? { ...it, is_favorite: updated.is_favorite } : it
      );
      this.setData({ garments: next }, () => this.applyClientFilterSort());
    } catch (err) {
      wx.showToast({ title: '操作失败', icon: 'none' });
    }
  },

  goAddWithCategory(e) {
    const cat = e.currentTarget.dataset.cat;
    if (cat) {
      getApp().globalData.pendingAddCategory = cat;
    }
    wx.switchTab({ url: '/pages/add/index' });
  },

  onKeywordInput(e) {
    this.setData({ keyword: e.detail.value });
    clearTimeout(this._t);
    this._t = setTimeout(() => this.loadGarments(), 250);
  },

  clearKeyword() {
    this.setData({ keyword: '' });
    this.loadGarments();
  },

  onSelectCategory(e) {
    this.setData({ activeCategory: e.currentTarget.dataset.cat });
    this.loadGarments();
  },

  onSelectSeason(e) {
    this.setData({ activeSeason: e.currentTarget.dataset.season });
    this.loadGarments();
  },

  toggleOnlyFav() {
    this.setData({ onlyFav: !this.data.onlyFav }, () => this.applyClientFilterSort());
  },

  cycleSort() {
    const nextIdx = (this.data.sortIdx + 1) % SORT_MODES.length;
    const item = SORT_MODES[nextIdx];
    this.setData(
      {
        sortIdx: nextIdx,
        sortMode: item.id,
        sortLabel: item.label,
        colorSort: false,
      },
      () => this.applyClientFilterSort()
    );
  },

  resetFilters() {
    this.setData({
      activeCategory: 'all',
      activeSeason: '全部',
      keyword: '',
      onlyFav: false,
      colorSort: false,
      sortIdx: 0,
      sortMode: 'default',
      sortLabel: '默认',
    });
    this.loadGarments();
  },

  async toggleCardFav(e) {
    const id = Number(e.currentTarget.dataset.id);
    const currentFav = Boolean(e.currentTarget.dataset.fav);
    try {
      const updated = await api.toggleFavorite(id, !currentFav);
      const next = this.data.garments.map((g) =>
        g.id === id ? { ...g, is_favorite: updated.is_favorite } : g
      );
      this.setData({ garments: next }, () => this.applyClientFilterSort());
    } catch (err) {
      wx.showToast({ title: '操作失败', icon: 'none' });
    }
  },

  onCardLongPress(e) {
    const id = Number(e.currentTarget.dataset.id);
    const g = this.data.displayGarments.find((item) => item.id === id);
    if (!g) return;
    const favAction = g.is_favorite ? '取消收藏' : '加入收藏';
    wx.showActionSheet({
      itemList: ['今日已穿 (+1)', '放入穿搭工作台', favAction, '移出衣柜'],
      success: async (res) => {
        const tap = res.tapIndex;
        try {
          if (tap === 0) {
            const updated = await api.wearGarment(g.id);
            wx.showToast({ title: `已穿 ${updated.wear_count} 次`, icon: 'success' });
            this.refreshAll();
          } else if (tap === 1) {
            getApp().globalData.pendingStudioGarment = g;
            wx.switchTab({ url: '/pages/studio/index' });
          } else if (tap === 2) {
            await api.toggleFavorite(g.id, !g.is_favorite);
            this.loadGarments();
          } else if (tap === 3) {
            wx.showModal({
              title: '确认删除',
              content: `确定将「${g.name}」移出衣柜吗？`,
              success: async (m) => {
                if (!m.confirm) return;
                await api.deleteGarment(g.id);
                wx.showToast({ title: '已移除', icon: 'success' });
                this.refreshAll();
              },
            });
          }
        } catch (err) {
          wx.showToast({ title: err.message || '操作失败', icon: 'none' });
        }
      },
    });
  },

  quickRandomOutfit() {
    getApp().globalData.autoRandomStudio = true;
    wx.switchTab({ url: '/pages/studio/index' });
  },

  openSettings() {
    wx.switchTab({ url: '/pages/settings/index' });
  },

  goAdd() {
    wx.switchTab({ url: '/pages/add/index' });
  },

  clearQueueDone() {
    uploadQueue.clearFinished();
  },

  async loadStarterDemo() {
    if (this.data.seeding) return;
    this.setData({ seeding: true });
    wx.showLoading({ title: '载入 3D 示例...' });
    try {
      const r = await api.seedDemo();
      wx.hideLoading();
      wx.showToast({ title: r.message || '已载入示例单品', icon: 'success' });
      await this.refreshAll();
    } catch (e) {
      wx.hideLoading();
      wx.showToast({ title: e.message || '载入失败', icon: 'none' });
    } finally {
      this.setData({ seeding: false });
    }
  },

  openDetail(e) {
    const id = e.currentTarget.dataset.id;
    wx.navigateTo({ url: `/pages/detail/index?id=${id}` });
  },

  onShareAppMessage() {
    return {
      title: '我的 3D 智能电子衣柜 · 打开实景衣帽间与 3D 穿搭',
      path: '/pages/wardrobe/index',
      imageUrl: '/assets/share-cover.jpg',
    };
  },

  onShareTimeline() {
    return {
      title: '3D 智能电子衣柜 · 实景衣帽间与 3D 穿搭体验',
      imageUrl: '/assets/share-cover.jpg',
    };
  },
});
