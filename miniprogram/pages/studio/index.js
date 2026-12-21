const api = require('../../utils/api');
const themeUtil = require('../../utils/theme');

const ITEM_SIZE = 130;
const MODEL_PREF_KEY = 'wardrobe_doll_model_v2';
const POSE_PREF_KEY = 'wardrobe_doll_pose_v1';

const SLOT_LABELS = {
  top: '上衣',
  outer: '外套',
  bottom: '下装',
  dress: '连衣裙',
  shoes: '鞋子',
  bag: '包包',
  accessory: '配饰',
};

const SLOT_BASE_Z = {
  bottom: 2,
  top: 4,
  dress: 5,
  outer: 6,
};

// 多套极简无脸雕塑姿势底模（女模 10 套含小红书拍照/OOTD热门姿势；男模 5 套）
const POSE_ASSETS = {
  male: {
    apose: '/assets/models/doll_male.jpg',
    casual: '/assets/models/pose_casual_male.jpg',
    side: '/assets/models/pose_side_male.jpg',
    walk: '/assets/models/pose_walk_male.jpg',
    arms: '/assets/models/pose_arms_male.jpg',
  },
  female: {
    apose: '/assets/models/doll_female.jpg',
    mirror: '/assets/models/pose_mirror_female.jpg',
    crouch: '/assets/models/pose_crouch_female.jpg',
    leg1: '/assets/models/pose_leg1_female.jpg',
    kick: '/assets/models/pose_kick_female.jpg',
    lean: '/assets/models/pose_lean_female.jpg',
    stride: '/assets/models/pose_stride_female.jpg',
    crossleg: '/assets/models/pose_crossleg_female.jpg',
    peace: '/assets/models/pose_peace_female.jpg',
    cheek: '/assets/models/pose_cheek_female.jpg',
    sit: '/assets/models/pose_sit_female.jpg',
    glance: '/assets/models/pose_glance_female.jpg',
    casual: '/assets/models/pose_casual_female.jpg',
    arms: '/assets/models/pose_arms_female.jpg',
    side: '/assets/models/pose_side_female.jpg',
    walk: '/assets/models/pose_walk_female.jpg',
  },
};

const POSE_OPTIONS = {
  male: [
    { id: 'apose', label: 'A字站' },
    { id: 'casual', label: '插兜' },
    { id: 'side', label: '微侧' },
    { id: 'arms', label: '抱臂' },
    { id: 'walk', label: '迈步' },
  ],
  female: [
    { id: 'apose', label: 'A字站' },
    { id: 'mirror', label: '对镜拍' },
    { id: 'crouch', label: '酷感微蹲' },
    { id: 'leg1', label: '伸腿1字' },
    { id: 'kick', label: '俏皮勾脚' },
    { id: 'lean', label: '单膝靠墙' },
    { id: 'stride', label: '大步抓拍' },
    { id: 'crossleg', label: '交叉腿' },
    { id: 'peace', label: '比耶' },
    { id: 'cheek', label: '托腮' },
    { id: 'sit', label: '坐姿' },
    { id: 'glance', label: '回眸' },
    { id: 'casual', label: '叉腰' },
    { id: 'arms', label: '抱臂' },
    { id: 'side', label: '微侧' },
    { id: 'walk', label: '迈步' },
  ],
};

// 针对 640rpx 高 3:4 娃娃底模精确标定的默认着装锚点（手指拖动后实时记住坐标）
const DOLL_LAYOUT = {
  male: {
    top: { box: 304, anchorY: 124, defaultTopRatio: 0.095 },
    outer: { box: 328, anchorY: 120, defaultTopRatio: 0.14 },
    bottom: { box: 330, anchorY: 308, defaultTopRatio: 0.08 },
    dress: { box: 394, anchorY: 124, defaultTopRatio: 0.09 },
  },
  female: {
    top: { box: 278, anchorY: 130, defaultTopRatio: 0.095 },
    outer: { box: 304, anchorY: 126, defaultTopRatio: 0.14 },
    bottom: { box: 314, anchorY: 298, defaultTopRatio: 0.08 },
    dress: { box: 384, anchorY: 130, defaultTopRatio: 0.09 },
  },
};

const POSE_NUDGE = {
  apose: { dxRpx: 0, dyRpx: 0, rot: 0 },
  casual: { dxRpx: 0, dyRpx: 4, rot: 0 },
  side: { dxRpx: -4, dyRpx: 6, rot: -2 },
  walk: { dxRpx: 0, dyRpx: 4, rot: 0 },
  crossleg: { dxRpx: 0, dyRpx: 4, rot: 0 },
  peace: { dxRpx: 0, dyRpx: 4, rot: -2 },
  cheek: { dxRpx: 0, dyRpx: 4, rot: 0 },
  glance: { dxRpx: 4, dyRpx: 4, rot: 2 },
  sit: { dxRpx: -10, dyRpx: 14, rot: 2 },
  arms: { dxRpx: 0, dyRpx: 4, rot: 0 },
  mirror: { dxRpx: 0, dyRpx: 4, rot: 0 },
  leg1: { dxRpx: 0, dyRpx: 4, rot: 0 },
  crouch: { dxRpx: 8, dyRpx: 30, rot: -4 },
  kick: { dxRpx: -4, dyRpx: 4, rot: -2 },
  lean: { dxRpx: 0, dyRpx: 4, rot: 2 },
  stride: { dxRpx: 0, dyRpx: 4, rot: 2 },
};

const PICKER_CATS = [
  { id: 'all', label: '全部' },
  { id: 'top', label: '上衣' },
  { id: 'outer', label: '外套' },
  { id: 'bottom', label: '下装' },
  { id: 'dress', label: '裙装' },
  { id: 'shoes', label: '鞋子' },
  { id: 'bag', label: '包包' },
];

const BG_SCENES = [
  { id: 'studio', label: '默认影棚' },
  { id: 'cafe', label: '街角咖啡' },
  { id: 'beach', label: '日落海边' },
  { id: 'bedroom', label: '奶油客厅' },
  { id: 'street_night', label: '霓虹夜街' },
  { id: 'park', label: '梧桐街头' },
  { id: 'boutique', label: '买手展厅' },
];

Page({
  data: {
    theme: 'white',
    isDark: false,
    iconSuffix: '',
    primaryIconSuffix: '-white',
    themeAccent: '#181B20',
    placeholderColor: '#98A1AE',

    // 双模式：doll（娃娃自由拖动换装 + 多姿势 + AI 融合）| flat（平面拼贴）
    studioMode: 'doll',

    // 无脸模特 & 预设姿势 & 背景环境状态
    modelType: 'male', // male | female | custom
    pose: 'apose',
    poseOptions: POSE_OPTIONS.male,
    customModelPath: '',
    currentModelSrc: POSE_ASSETS.male.apose,
    bgScenes: BG_SCENES,
    bgScene: 'studio',
    customBgPath: '',

    // 舞台像素尺寸（纯 touch 手势自由拖动用，零 native 触控劫持）
    stageW: 345,
    stageH: 320,

    // 可自由拖动的娃娃衣服图层列表
    dollLayerList: [],
    activeDollSlot: '',
    activeDollName: '',
    activeScalePct: 100,
    activeRotation: 0,

    wornShoesUrl: '',
    wornBagUrl: '',
    wornAccUrl: '',

    // AI 融合状态
    fusedUrl: '',
    fusedEngineLabel: 'AI 无脸模融合',
    comparingOrig: false,
    tryonBusy: false,
    tryonProgress: 0,
    tryonStatusMsg: '',

    selectedList: [],
    selectedIdMap: {},

    // 平面拼贴画布状态
    canvasW: 340,
    canvasPx: 360,
    bgStyle: 'studio-cool',
    canvasItems: [],
    selectedIdx: -1,

    // 衣柜单品与筛选
    pickerCats: PICKER_CATS,
    activePickerCat: 'all',
    garments: [],
    filteredGarments: [],
    loadingGarments: true,
    mixing: false,
    saving: false,

    outfitName: '',
    occasions: ['日常通勤', '休闲出街', '运动健身', '约会聚会', '居家舒适', '旅行度假'],
    occasionIdx: 0,
  },

  onLoad() {
    const win = wx.getWindowInfo ? wx.getWindowInfo() : wx.getSystemInfoSync();
    const pxPerRpx = (win.windowWidth || 375) / 750;
    const stageW = Math.max(280, Math.round(win.windowWidth - Math.round(48 * pxPerRpx)));
    const stageH = Math.round(640 * pxPerRpx);

    let savedType = 'male';
    let savedPose = 'apose';
    try {
      const t = wx.getStorageSync(MODEL_PREF_KEY);
      if (t === 'male' || t === 'female') savedType = t;
      const p = wx.getStorageSync(POSE_PREF_KEY);
      if (p && POSE_ASSETS[savedType] && POSE_ASSETS[savedType][p]) savedPose = p;
    } catch (e) {}

    this._pxPerRpx = pxPerRpx;
    this._selectedSlots = {};
    this._tunes = {};
    this._dragCtx = null;
    this._zCounter = 10;
    this._seq = 0;
    this._fusedRelUrl = '';

    this.setData({
      canvasW: stageW,
      canvasPx: 360,
      stageW,
      stageH,
      modelType: savedType,
      pose: savedPose,
      poseOptions: POSE_OPTIONS[savedType] || POSE_OPTIONS.male,
      currentModelSrc: (POSE_ASSETS[savedType] && POSE_ASSETS[savedType][savedPose]) || POSE_ASSETS.male.apose,
    });
  },

  onUnload() {
    this._disposed = true;
    this._seq += 1;
    if (this._pollTimer) clearTimeout(this._pollTimer);
  },

  async onShow() {
    const { cfg } = themeUtil.applyTheme(this, { isTabPage: true });
    if (!this.data.canvasItems.length) {
      this.setData({ bgStyle: cfg.defaultStudioBg || 'studio-cool' });
    }
    if (!this.data.garments.length) {
      this.setData({ loadingGarments: true });
    }
    try {
      const gRes = await api.listGarments();
      const items = gRes.items || [];
      this.setData({ garments: items }, () => {
        this._applyPickerFilter();
        this._refreshDollLayers();
      });
    } catch (e) {
    } finally {
      this.setData({ loadingGarments: false });
    }

    const app = getApp();
    if (app.globalData.autoRandomStudio) {
      app.globalData.autoRandomStudio = false;
      this.randomMix();
    }
    if (app.globalData.pendingStudioGarment) {
      const g = app.globalData.pendingStudioGarment;
      app.globalData.pendingStudioGarment = null;
      this._wearGarmentInstant(g, true);
    }
    if (app.globalData.pendingEditOutfit) {
      const o = app.globalData.pendingEditOutfit;
      app.globalData.pendingEditOutfit = null;
      const mapped = (o.items || []).map((it, i) => this._toCanvasItem(it, i));
      this._selectedSlots = {};
      (o.items || []).forEach((it) => {
        if (it.garment) {
          const k = SLOT_LABELS[it.garment.category] ? it.garment.category : 'top';
          this._selectedSlots[k] = it.garment;
        }
      });
      this._syncSelectedViews(false);
      this._refreshDollLayers();
      this._fusedRelUrl = o.cover_url || '';
      this.setData({
        canvasItems: mapped,
        bgStyle: o.bg_style || 'studio-warm',
        outfitName: o.name || '',
        fusedUrl: o.cover_full_url || '',
        fusedEngineLabel: o.cover_full_url ? '已保存的 AI 穿搭大片 · 点图看高清' : 'AI 无脸模融合',
        selectedIdx: mapped.length ? 0 : -1,
      });
    }
  },

  switchStudioMode(e) {
    const mode = e.currentTarget.dataset.mode;
    if (!mode || mode === this.data.studioMode) return;
    this.setData({ studioMode: mode, activeDollSlot: '' });
  },

  // ==================== 模特 & 预设姿势切换 ====================
  switchModelType(e) {
    const type = e.currentTarget.dataset.type;
    if (!type || type === this.data.modelType) return;
    try {
      wx.setStorageSync(MODEL_PREF_KEY, type);
    } catch (err) {}
    const curPose = this.data.pose || 'apose';
    const nextPose = POSE_ASSETS[type] && POSE_ASSETS[type][curPose] ? curPose : 'apose';
    const src = (POSE_ASSETS[type] && POSE_ASSETS[type][nextPose]) || POSE_ASSETS.male.apose;
    this._fusedRelUrl = '';
    this.setData(
      {
        modelType: type,
        pose: nextPose,
        poseOptions: POSE_OPTIONS[type] || POSE_OPTIONS.male,
        currentModelSrc: src,
        fusedUrl: '',
        comparingOrig: false,
        activeDollSlot: '',
      },
      () => {
        this._refreshDollLayers();
      }
    );
    if (wx.vibrateShort) wx.vibrateShort({ type: 'light' });
  },

  switchPose(e) {
    const pose = e.currentTarget.dataset.pose;
    if (!pose || pose === this.data.pose || this.data.modelType === 'custom') return;
    try {
      wx.setStorageSync(POSE_PREF_KEY, pose);
    } catch (err) {}
    const mtype = this.data.modelType === 'female' ? 'female' : 'male';
    const src = (POSE_ASSETS[mtype] && POSE_ASSETS[mtype][pose]) || POSE_ASSETS[mtype].apose;
    this._fusedRelUrl = '';
    this.setData(
      {
        pose,
        currentModelSrc: src,
        fusedUrl: '',
        comparingOrig: false,
      },
      () => {
        this._refreshDollLayers();
      }
    );
    if (wx.vibrateShort) wx.vibrateShort({ type: 'light' });
  },

  chooseCustomModel() {
    wx.chooseMedia({
      count: 1,
      mediaType: ['image'],
      sourceType: ['album', 'camera'],
      sizeType: ['compressed'],
      success: (res) => {
        const tempPath = res && res.tempFiles && res.tempFiles[0] && res.tempFiles[0].tempFilePath;
        if (!tempPath) return;
        this._fusedRelUrl = '';
        this.setData(
          {
            modelType: 'custom',
            customModelPath: tempPath,
            currentModelSrc: tempPath,
            fusedUrl: '',
            comparingOrig: false,
            activeDollSlot: '',
          },
          () => {
            this._refreshDollLayers();
          }
        );
        wx.showToast({ title: '已换上你的照片，可自由拖动衣服或点 AI 融合', icon: 'none', duration: 2000 });
      },
    });
  },

  switchBgScene(e) {
    const scene = e.currentTarget.dataset.scene;
    if (!scene || scene === this.data.bgScene) return;
    this._fusedRelUrl = '';
    this.setData({ bgScene: scene, fusedUrl: '', comparingOrig: false });
    if (wx.vibrateShort) wx.vibrateShort({ type: 'light' });
  },

  chooseCustomBg() {
    wx.chooseMedia({
      count: 1,
      mediaType: ['image'],
      sourceType: ['album', 'camera'],
      sizeType: ['compressed'],
      success: (res) => {
        const tempPath = res && res.tempFiles && res.tempFiles[0] && res.tempFiles[0].tempFilePath;
        if (!tempPath) return;
        this._fusedRelUrl = '';
        this.setData({
          bgScene: 'custom_bg',
          customBgPath: tempPath,
          fusedUrl: '',
          comparingOrig: false,
        });
        wx.showToast({ title: '已选自定义背景图，点 AI 融合即可融进该场景', icon: 'none', duration: 2000 });
      },
    });
  },

  clearCustomBg() {
    this._fusedRelUrl = '';
    this.setData({
      customBgPath: '',
      bgScene: 'studio',
      fusedUrl: '',
      comparingOrig: false,
    });
  },

  exitFusedView() {
    this._fusedRelUrl = '';
    this.setData({ fusedUrl: '', comparingOrig: false });
  },

  previewStageImage() {
    const url = this.data.fusedUrl;
    if (!url) return;
    wx.previewImage({ current: url, urls: [url] });
  },

  saveFusedToAlbum() {
    const url = this.data.fusedUrl;
    if (!url) return;
    wx.saveImageToPhotosAlbum({
      filePath: url,
      success: () => wx.showToast({ title: '已保存到手机相册', icon: 'success' }),
      fail: () => wx.showToast({ title: '请允许保存图片权限', icon: 'none' }),
    });
  },

  // ==================== 纯 touch 手势自由拖衣核心（真机零卡死、零按钮遮挡） ====================
  _getTuneKey(gid) {
    const mtype = this.data.modelType === 'female' ? 'female' : (this.data.modelType === 'custom' ? 'custom' : 'male');
    const pose = mtype === 'custom' ? 'custom' : (this.data.pose || 'apose');
    return `${gid}_${mtype}_${pose}`;
  },

  _buildDefaultDollPlacement(g, slotKey) {
    const pxPerRpx = this._pxPerRpx || 0.5;
    const mtype = this.data.modelType === 'female' ? 'female' : 'male';
    const pose = this.data.modelType === 'custom' ? 'apose' : (this.data.pose || 'apose');
    const profile = DOLL_LAYOUT[mtype];
    const spec = profile[slotKey] || profile.top;
    const nudge = POSE_NUDGE[pose] || POSE_NUDGE.apose;

    const rawTopRatio =
      typeof g.hang_top_ratio === 'number' && g.hang_top_ratio >= 0.02 && g.hang_top_ratio <= 0.35
        ? g.hang_top_ratio
        : spec.defaultTopRatio;

    const boxPx = Math.round(spec.box * pxPerRpx);
    const pxX = Math.round((this.data.stageW - boxPx) / 2 + nudge.dxRpx * pxPerRpx);
    const pxY = Math.round((spec.anchorY - rawTopRatio * spec.box + nudge.dyRpx) * pxPerRpx);

    return {
      boxPx,
      pxX,
      pxY,
      scalePct: 100,
      rotation: nudge.rot || 0,
      zIndex: SLOT_BASE_Z[slotKey] || 4,
    };
  },

  _refreshDollLayers() {
    const slots = this._selectedSlots || {};
    const list = [];
    ['bottom', 'top', 'dress', 'outer'].forEach((slotKey) => {
      const g = slots[slotKey];
      if (!g || !g.cutout_full_url) return;
      const key = this._getTuneKey(g.id);
      const def = this._buildDefaultDollPlacement(g, slotKey);
      const saved = this._tunes[key] || {};
      const scalePct = saved.scalePct != null ? saved.scalePct : def.scalePct;
      const rotation = saved.rotation != null ? saved.rotation : def.rotation;
      const pxX = saved.pxX != null ? saved.pxX : def.pxX;
      const pxY = saved.pxY != null ? saved.pxY : def.pxY;
      const zIndex = saved.zIndex != null ? saved.zIndex : def.zIndex;

      list.push({
        uid: `${slotKey}_${g.id}`,
        id: g.id,
        slotKey,
        name: g.name,
        url: g.cutout_full_url,
        boxPx: def.boxPx,
        pxX,
        pxY,
        scalePct,
        scale: (scalePct / 100).toFixed(3),
        rotation,
        zIndex,
      });
    });

    let activeSlot = this.data.activeDollSlot;
    const activeItem = list.find((it) => it.slotKey === activeSlot);
    if (!activeItem) activeSlot = '';

    this.setData({
      dollLayerList: list,
      activeDollSlot: activeSlot,
      activeDollName: activeItem ? activeItem.name : '',
      activeScalePct: activeItem ? activeItem.scalePct : 100,
      activeRotation: activeItem ? activeItem.rotation : 0,
      wornShoesUrl: slots.shoes ? slots.shoes.cutout_full_url : '',
      wornBagUrl: slots.bag ? slots.bag.cutout_full_url : '',
      wornAccUrl: slots.accessory ? slots.accessory.cutout_full_url : '',
    });
  },

  // 单指按住衣物直接拖动，轻点则选中弹出微调条（真机 iOS/Android 100% 灵敏）
  onGarmentTouchStart(e) {
    const touch = e.touches && e.touches[0];
    if (!touch) return;
    const slotKey = e.currentTarget.dataset.slot;
    const idx = (this.data.dollLayerList || []).findIndex((it) => it.slotKey === slotKey);
    if (idx < 0) return;
    const item = this.data.dollLayerList[idx];
    this._dragCtx = {
      slotKey,
      idx,
      id: item.id,
      boxPx: item.boxPx,
      startX: touch.clientX,
      startY: touch.clientY,
      origX: item.pxX,
      origY: item.pxY,
      moved: false,
      lastTs: 0,
    };
  },

  onGarmentTouchMove(e) {
    const ctx = this._dragCtx;
    const touch = e.touches && e.touches[0];
    if (!ctx || !touch) return;
    const dx = touch.clientX - ctx.startX;
    const dy = touch.clientY - ctx.startY;
    if (!ctx.moved && Math.abs(dx) < 5 && Math.abs(dy) < 5) return;
    ctx.moved = true;

    const now = Date.now();
    if (now - ctx.lastTs < 16) return;
    ctx.lastTs = now;

    const minX = -Math.round(ctx.boxPx * 0.45);
    const maxX = Math.round(this.data.stageW - ctx.boxPx * 0.55);
    const minY = -Math.round(ctx.boxPx * 0.35);
    const maxY = Math.round(this.data.stageH - ctx.boxPx * 0.55);

    const nx = Math.max(minX, Math.min(maxX, Math.round(ctx.origX + dx)));
    const ny = Math.max(minY, Math.min(maxY, Math.round(ctx.origY + dy)));

    const key = this._getTuneKey(ctx.id);
    this._tunes[key] = { ...(this._tunes[key] || {}), pxX: nx, pxY: ny };
    this.setData({
      [`dollLayerList[${ctx.idx}].pxX`]: nx,
      [`dollLayerList[${ctx.idx}].pxY`]: ny,
    });
  },

  onGarmentTouchEnd() {
    const ctx = this._dragCtx;
    this._dragCtx = null;
    if (!ctx) return;
    if (!ctx.moved) {
      // 轻点衣物 -> 选中并弹出大小/倾角精调条
      const item = (this.data.dollLayerList || []).find((it) => it.slotKey === ctx.slotKey);
      if (item) {
        this.setData({
          activeDollSlot: ctx.slotKey,
          activeDollName: item.name,
          activeScalePct: item.scalePct,
          activeRotation: item.rotation,
        });
      }
    }
  },

  selectDollSlot(e) {
    const slotKey = e.currentTarget.dataset.slot;
    const item = (this.data.dollLayerList || []).find((it) => it.slotKey === slotKey);
    if (!item) return;
    this.setData({
      activeDollSlot: slotKey,
      activeDollName: item.name,
      activeScalePct: item.scalePct,
      activeRotation: item.rotation,
    });
  },

  clearActiveDollSlot() {
    if (this.data.activeDollSlot) {
      this.setData({ activeDollSlot: '' });
    }
  },

  noop() {},

  toggleTuneBar() {
    if (this.data.activeDollSlot) {
      this.setData({ activeDollSlot: '' });
      return;
    }
    const list = this.data.dollLayerList || [];
    if (!list.length) {
      wx.showToast({ title: '请先穿上一件衣服', icon: 'none' });
      return;
    }
    const topItem = list[list.length - 1];
    this.setData({
      activeDollSlot: topItem.slotKey,
      activeDollName: topItem.name,
      activeScalePct: topItem.scalePct,
      activeRotation: topItem.rotation,
    });
  },

  onDollScale(e) {
    const slotKey = this.data.activeDollSlot;
    const g = this._selectedSlots[slotKey];
    if (!g) return;
    const pct = Number(e.detail.value);
    const key = this._getTuneKey(g.id);
    this._tunes[key] = { ...(this._tunes[key] || {}), scalePct: pct };
    const idx = (this.data.dollLayerList || []).findIndex((it) => it.slotKey === slotKey);
    if (idx >= 0) {
      this.setData({
        activeScalePct: pct,
        [`dollLayerList[${idx}].scalePct`]: pct,
        [`dollLayerList[${idx}].scale`]: (pct / 100).toFixed(3),
      });
    }
  },

  onDollRotate(e) {
    const slotKey = this.data.activeDollSlot;
    const g = this._selectedSlots[slotKey];
    if (!g) return;
    const rot = Number(e.detail.value);
    const key = this._getTuneKey(g.id);
    this._tunes[key] = { ...(this._tunes[key] || {}), rotation: rot };
    const idx = (this.data.dollLayerList || []).findIndex((it) => it.slotKey === slotKey);
    if (idx >= 0) {
      this.setData({
        activeRotation: rot,
        [`dollLayerList[${idx}].rotation`]: rot,
      });
    }
  },

  bringDollLayerFront() {
    const slotKey = this.data.activeDollSlot;
    const g = this._selectedSlots[slotKey];
    if (!g) return;
    this._zCounter = this._zCounter >= 34 ? 12 : this._zCounter + 1;
    const key = this._getTuneKey(g.id);
    this._tunes[key] = { ...(this._tunes[key] || {}), zIndex: this._zCounter };
    const idx = (this.data.dollLayerList || []).findIndex((it) => it.slotKey === slotKey);
    if (idx >= 0) {
      this.setData({ [`dollLayerList[${idx}].zIndex`]: this._zCounter });
    }
  },

  resetDollTune() {
    const slotKey = this.data.activeDollSlot;
    const g = this._selectedSlots[slotKey];
    if (!g) return;
    const key = this._getTuneKey(g.id);
    delete this._tunes[key];
    this._refreshDollLayers();
    wx.showToast({ title: '已复位到默认位置', icon: 'none', duration: 1000 });
  },

  _syncSelectedViews(syncFlat = true) {
    const selectedList = [];
    const selectedIdMap = {};
    ['top', 'outer', 'bottom', 'dress', 'shoes', 'bag', 'accessory'].forEach((k) => {
      const g = this._selectedSlots[k];
      if (g) {
        selectedIdMap[g.id] = true;
        selectedList.push({
          slotKey: k,
          slotLabel: SLOT_LABELS[k] || '单品',
          garment: g,
        });
      }
    });
    this.setData({ selectedList, selectedIdMap });
    if (syncFlat) this._syncSlotsToFlatCanvas();
  },

  _wearGarmentInstant(g, forceWear = false) {
    if (!g) return;
    const slotKey = SLOT_LABELS[g.category] ? g.category : 'top';
    const existing = this._selectedSlots[slotKey];

    if (!forceWear && existing && existing.id === g.id) {
      delete this._selectedSlots[slotKey];
      this._fusedRelUrl = '';
      this.setData({
        fusedUrl: '',
        activeDollSlot: this.data.activeDollSlot === slotKey ? '' : this.data.activeDollSlot,
      });
      this._syncSelectedViews(true);
      this._refreshDollLayers();
      if (wx.vibrateShort) wx.vibrateShort({ type: 'light' });
      return;
    }

    if (slotKey === 'dress') {
      delete this._selectedSlots.top;
      delete this._selectedSlots.bottom;
    } else if (slotKey === 'top' || slotKey === 'bottom') {
      delete this._selectedSlots.dress;
    }

    this._selectedSlots[slotKey] = g;
    this._fusedRelUrl = '';
    this.setData({ fusedUrl: '' });
    this._syncSelectedViews(true);
    this._refreshDollLayers();
    if (wx.vibrateShort) wx.vibrateShort({ type: 'light' });
  },

  removeSelectedSlot(e) {
    const slotKey = e.currentTarget.dataset.slot;
    if (!slotKey || !this._selectedSlots[slotKey]) return;
    delete this._selectedSlots[slotKey];
    this._fusedRelUrl = '';
    this.setData({ fusedUrl: '' });
    this._syncSelectedViews(true);
    this._refreshDollLayers();
  },

  // ==================== AI 融合：按当前选中的无脸姿势模特整套上身 ====================
  async runAiFusion() {
    if (this.data.tryonBusy) return;
    const list = this.data.selectedList || [];
    if (!list.length) {
      wx.showToast({ title: '请先在下方选好衣服或鞋包', icon: 'none' });
      return;
    }

    const seq = ++this._seq;
    const garmentIds = list.map((it) => it.garment.id);
    this.setData({
      tryonBusy: true,
      activeDollSlot: '',
      tryonProgress: 14,
      tryonStatusMsg: '正在生成穿搭效果...',
    });
    try {
      const startRes = await api.startTryOn({
        modelType: this.data.modelType,
        pose: this.data.pose || 'apose',
        garmentIds,
        personTempPath: this.data.modelType === 'custom' ? this.data.customModelPath : '',
        bgScene: this.data.bgScene || 'studio',
        bgTempPath: this.data.bgScene === 'custom_bg' ? this.data.customBgPath : '',
        steps: 24,
      });
      if (this._disposed || seq !== this._seq) return;
      if (startRes.status === 'done' && startRes.tryon_full_url) {
        this._finishFusion(startRes);
        return;
      }
      const jobId = startRes.job_id;
      const poll = async (attempt) => {
        if (this._disposed || seq !== this._seq) return;
        if (attempt > 95) {
          this.setData({ tryonBusy: false });
          wx.showToast({ title: '融合耗时较长，请稍后重试', icon: 'none' });
          return;
        }
        try {
          const st = await api.getTryOnStatus(jobId);
          if (this._disposed || seq !== this._seq) return;
          if (st.status === 'done' && st.tryon_full_url) {
            this._finishFusion(st);
            return;
          }
          if (st.status === 'error') {
            this.setData({ tryonBusy: false });
            wx.showToast({ title: st.message || '融合失败', icon: 'none', duration: 2800 });
            return;
          }
          this.setData({
            tryonProgress: Math.min(94, Math.max(st.progress || 22, this.data.tryonProgress + 4)),
            tryonStatusMsg: st.message || '正在融合布料褶皱与光影...',
          });
        } catch (e) {}
        this._pollTimer = setTimeout(() => poll(attempt + 1), 1100);
      };
      this._pollTimer = setTimeout(() => poll(1), 900);
    } catch (err) {
      if (this._disposed || seq !== this._seq) return;
      this.setData({ tryonBusy: false });
      wx.showToast({ title: (err && err.message) || '融合失败', icon: 'none' });
    }
  },

  _finishFusion(res) {
    this._fusedRelUrl = res.tryon_url || '';
    this.setData({
      tryonBusy: false,
      tryonProgress: 100,
      fusedUrl: res.tryon_full_url,
      fusedEngineLabel: '点图看大图',
    });
    if (res.engine_note) {
      wx.showToast({ title: res.engine_note, icon: 'none', duration: 2600 });
    } else {
      wx.showToast({ title: '生成完成', icon: 'success' });
    }
  },

  // ==================== 单品筛选与点击 ====================
  selectPickerCat(e) {
    const cat = e.currentTarget.dataset.cat;
    this.setData({ activePickerCat: cat }, () => this._applyPickerFilter());
  },

  _applyPickerFilter() {
    const cat = this.data.activePickerCat;
    const list = cat === 'all' ? this.data.garments : this.data.garments.filter((g) => g.category === cat);
    this.setData({ filteredGarments: list });
  },

  onPickGarment(e) {
    const id = Number(e.currentTarget.dataset.id);
    const g = this.data.garments.find((item) => item.id === id);
    if (!g) return;
    if (this.data.studioMode === 'doll') {
      this._wearGarmentInstant(g, false);
    } else {
      this._pushGarment(g);
    }
  },

  // ==================== 平面拼贴画布方法 ====================
  _syncSlotsToFlatCanvas() {
    const defaults = {
      top: [44, 28],
      outer: [64, 34],
      bottom: [48, 66],
      dress: [48, 48],
      shoes: [68, 82],
      bag: [24, 56],
      accessory: [26, 20],
    };
    const list = Object.keys(this._selectedSlots).map((k, idx) => {
      const g = this._selectedSlots[k];
      const [x, y] = defaults[k] || [50, 50];
      return this._toCanvasItem(
        {
          garment_id: g.id,
          garment: g,
          x,
          y,
          scale: k === 'shoes' || k === 'bag' ? 0.8 : 1.0,
          rotation: 0,
          z_index: idx + 1,
        },
        idx
      );
    });
    this.setData({ canvasItems: list, selectedIdx: list.length ? 0 : -1 });
  },

  _toCanvasItem(it, idx) {
    const { canvasW, canvasPx } = this.data;
    const xPct = it.x != null ? it.x : 50;
    const yPct = it.y != null ? it.y : 50;
    const scale = it.scale != null ? it.scale : 1;
    return {
      uid: `${Date.now()}_${idx}_${Math.random()}`,
      garment_id: it.garment_id || it.garment.id,
      garment: it.garment,
      x: xPct,
      y: yPct,
      pxX: Math.max(0, (xPct / 100) * canvasW - ITEM_SIZE / 2),
      pxY: Math.max(0, (yPct / 100) * canvasPx - ITEM_SIZE / 2),
      scale,
      scalePct: Math.round(scale * 100),
      rotation: it.rotation || 0,
      z_index: it.z_index || idx + 1,
    };
  },

  _pushGarment(g) {
    const defaults = {
      top: [42, 28],
      outer: [64, 34],
      bottom: [46, 66],
      dress: [48, 48],
      shoes: [68, 82],
      bag: [24, 56],
      accessory: [26, 22],
    };
    const [x, y] = defaults[g.category] || [50, 50];
    const items = this.data.canvasItems.slice();
    items.push(
      this._toCanvasItem(
        {
          garment_id: g.id,
          garment: g,
          x,
          y,
          scale: g.category === 'shoes' || g.category === 'bag' ? 0.8 : 1.0,
          rotation: 0,
          z_index: items.length + 1,
        },
        items.length
      )
    );
    this.setData({ canvasItems: items, selectedIdx: items.length - 1 });
  },

  setBg(e) {
    this.setData({ bgStyle: e.currentTarget.dataset.bg });
  },

  selectItem(e) {
    this.setData({ selectedIdx: Number(e.currentTarget.dataset.idx) });
  },

  onDragChange(e) {
    if (e.detail.source !== 'touch') return;
    const idx = Number(e.currentTarget.dataset.idx);
    const { canvasW, canvasPx } = this.data;
    const xPct = ((e.detail.x + ITEM_SIZE / 2) / canvasW) * 100;
    const yPct = ((e.detail.y + ITEM_SIZE / 2) / canvasPx) * 100;
    this.data.canvasItems[idx].x = Math.max(5, Math.min(95, xPct));
    this.data.canvasItems[idx].y = Math.max(5, Math.min(95, yPct));
  },

  onScaleChange(e) {
    const idx = this.data.selectedIdx;
    if (idx < 0) return;
    const pct = Number(e.detail.value);
    this.setData({
      [`canvasItems[${idx}].scalePct`]: pct,
      [`canvasItems[${idx}].scale`]: pct / 100,
    });
  },

  onRotChange(e) {
    const idx = this.data.selectedIdx;
    if (idx < 0) return;
    this.setData({ [`canvasItems[${idx}].rotation`]: Number(e.detail.value) });
  },

  bringFront() {
    const idx = this.data.selectedIdx;
    if (idx < 0) return;
    const maxZ = Math.max(...this.data.canvasItems.map((i) => i.z_index || 1));
    this.setData({ [`canvasItems[${idx}].z_index`]: maxZ + 1 });
  },

  removeSelected() {
    const idx = this.data.selectedIdx;
    if (idx < 0) return;
    const items = this.data.canvasItems.slice();
    items.splice(idx, 1);
    this.setData({ canvasItems: items, selectedIdx: -1 });
  },

  clearAll() {
    this._seq += 1;
    if (this._pollTimer) clearTimeout(this._pollTimer);
    this._selectedSlots = {};
    this._fusedRelUrl = '';
    this._syncSelectedViews(false);
    this._refreshDollLayers();
    this.setData({
      canvasItems: [],
      selectedIdx: -1,
      fusedUrl: '',
      tryonBusy: false,
      activeDollSlot: '',
      comparingOrig: false,
    });
  },

  async randomMix() {
    if (this.data.mixing || this.data.tryonBusy) return;
    this.setData({ mixing: true });
    try {
      const res = await api.randomOutfit();
      const items = (res.items || []).map((it, i) => this._toCanvasItem(it, i));
      this._selectedSlots = {};
      (res.items || []).forEach((it) => {
        if (it.garment) {
          const k = SLOT_LABELS[it.garment.category] ? it.garment.category : 'top';
          this._selectedSlots[k] = it.garment;
        }
      });
      this._syncSelectedViews(false);
      this._refreshDollLayers();
      this._fusedRelUrl = '';
      this.setData({
        canvasItems: items,
        selectedIdx: items.length ? 0 : -1,
        outfitName: res.suggested_name,
        fusedUrl: '',
        activeDollSlot: '',
        mixing: false,
      });
      wx.showToast({ title: '已 0 秒换上灵感套装', icon: 'none', duration: 1200 });
    } catch (e) {
      this.setData({ mixing: false });
      wx.showToast({ title: e.message || '生成失败', icon: 'none' });
    }
  },

  onNameInput(e) {
    this.setData({ outfitName: e.detail.value });
  },

  onOccasionChange(e) {
    this.setData({ occasionIdx: Number(e.detail.value) });
  },

  async saveOutfit() {
    if (this.data.saving) return;
    if (!this.data.canvasItems.length) {
      wx.showToast({ title: '请先给模特穿上衣服', icon: 'none' });
      return;
    }
    this.setData({ saving: true });
    const hasAiCover = !!(this._fusedRelUrl && this.data.fusedUrl);
    const payload = {
      name: this.data.outfitName.trim() || '我的姿态穿搭方案',
      occasion: this.data.occasions[this.data.occasionIdx],
      season: '四季',
      bg_style: this.data.bgStyle,
      cover_url: hasAiCover ? this._fusedRelUrl : '',
      items: this.data.canvasItems.map((i) => ({
        garment_id: i.garment_id,
        x: i.x,
        y: i.y,
        scale: i.scale,
        rotation: i.rotation,
        z_index: i.z_index,
      })),
    };
    try {
      await api.createOutfit(payload);
      wx.showToast({
        title: hasAiCover ? '穿搭与 AI 大片已存入穿搭集' : '穿搭已保存到穿搭集',
        icon: 'success',
      });
      this.setData({ outfitName: '' });
      setTimeout(() => wx.switchTab({ url: '/pages/outfits/index' }), 550);
    } catch (e) {
      wx.showToast({ title: e.message || '保存失败', icon: 'none' });
    } finally {
      this.setData({ saving: false });
    }
  },
});
