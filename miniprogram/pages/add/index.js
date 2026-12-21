const themeUtil = require('../../utils/theme');
const uploadQueue = require('../../utils/uploadQueue');

const CATEGORIES = [
  { id: 'top', label: '上衣' },
  { id: 'outer', label: '外套' },
  { id: 'bottom', label: '下装' },
  { id: 'dress', label: '连衣裙' },
  { id: 'shoes', label: '鞋子' },
  { id: 'bag', label: '包包' },
  { id: 'accessory', label: '配饰' },
];

const FLATLAY_CATS = ['top', 'outer', 'bottom', 'dress'];

const GUIDES = {
  top: {
    tip: '平铺或正挂拍摄，领口居中朝上、双袖自然展开。也支持直接传对镜自拍，开启「AI 熨平拉直」即可自动摆正平铺。',
    frontLabel: '正面主图',
    frontSub: '对齐虚影正拍或传自拍',
    backLabel: '背面选填',
    backSub: '补拍后背面 3D 更真实',
  },
  outer: {
    tip: '外套支持平铺/挂拍或上身自拍。生成后按「上身外套插槽」加厚立体体积，方便后期叠穿在 3D 模特上。',
    frontLabel: '正面主图',
    frontSub: '正挂/平铺或上身自拍',
    backLabel: '背面选填',
    backSub: '还原真实后背剪裁',
  },
  bottom: {
    tip: '裤腿/裙摆自然拉直正拍，或直接传自拍由 AI 补齐展平。生成后自动记录「腰线锚点」对齐 3D 模特。',
    frontLabel: '正面主图',
    frontSub: '平铺正拍或全身/半身自拍',
    backLabel: '背面选填',
    backSub: '还原后袋与臀部细节',
  },
  dress: {
    tip: '垂直悬挂、平铺或上身自拍均可，系统自动按全身裙装比例归一化。',
    frontLabel: '正面主图',
    frontSub: '肩部到裙摆完整入镜',
    backLabel: '背面选填',
    backSub: '还原后背拉链/剪裁',
  },
  shoes: {
    tip: '推荐拍「单只鞋 45° 斜前方微俯拍」（同时露鞋头、鞋带、鞋口与鞋侧），1 张图即可生成 360° 无中缝真立体双鞋；纯侧面拍摄也支持，并已修复双侧接缝问题。',
    frontLabel: '单鞋主图',
    frontSub: '推荐 45° 斜前方微俯拍',
    backLabel: '内侧选填',
    backSub: '45° 拍法可跳过不拍',
  },
  bag: {
    tip: '正面平视拍包身与提手，系统自动按包袋真实厚度立体建模并标记侧身挂点。',
    frontLabel: '正面主图',
    frontSub: '包身与提手完整入镜',
    backLabel: '背面选填',
    backSub: '补拍背面质感',
  },
  accessory: {
    tip: '正视角清晰拍摄帽子/围巾/配饰主体，自动按头颈挂点标准化。',
    frontLabel: '正面主图',
    frontSub: '主体居中不裁边',
    backLabel: '背面选填',
    backSub: '可选补拍背面',
  },
};

Page({
  data: {
    theme: 'gallery',
    isDark: false,
    iconSuffix: '',
    primaryIconSuffix: '-white',
    themeAccent: '#2563EB',
    placeholderColor: '#94A0B2',
    frontImage: '',
    backImage: '',
    name: '',
    brand: '',
    tags: '',
    cleanMode: 'smart',
    selfieFlatlay: true,
    supportsFlatlay: true,
    autoCrop: true,
    enhanceLight: true,
    categories: CATEGORIES,
    categoryIdx: 0,
    currentCatId: 'top',
    isShoes: false,
    currentGuide: GUIDES.top,
    seasons: ['春', '夏', '秋', '冬', '四季'],
    seasonIdx: 4,
    queue: uploadQueue.getSnapshot(),
    queueExpanded: true,
    aiOpen: false,
    metaOpen: false,
    aiSummary: '自动去背 · 熨平',
    metaSummary: '自动命名 · 四季',
  },

  onLoad() {
    this._unsubQueue = uploadQueue.subscribe((snap) => {
      this.setData({ queue: snap });
    });
  },

  onUnload() {
    if (this._unsubQueue) this._unsubQueue();
  },

  onShow() {
    themeUtil.applyTheme(this, { isTabPage: true });
    this.setData({ queue: uploadQueue.getSnapshot() });
    this._syncSummaries();
    const app = getApp();
    const pendingCat = app && app.globalData && app.globalData.pendingAddCategory;
    if (pendingCat) {
      app.globalData.pendingAddCategory = '';
      const idx = CATEGORIES.findIndex((c) => c.id === pendingCat);
      if (idx !== -1) {
        this.setData(
          {
            categoryIdx: idx,
            currentCatId: pendingCat,
            isShoes: pendingCat === 'shoes',
            supportsFlatlay: FLATLAY_CATS.indexOf(pendingCat) !== -1,
            currentGuide: GUIDES[pendingCat] || GUIDES.top,
          },
          () => this._syncSummaries()
        );
      }
    }
  },

  _syncSummaries() {
    const modeNames = { smart: '自动去背', selfie: '自拍提取', keep_all: '保留原图' };
    const modeTxt = modeNames[this.data.cleanMode] || '自动去背';
    const ironTxt = this.data.supportsFlatlay ? (this.data.selfieFlatlay ? '熨平' : '不熨平') : '去背';
    const seasonTxt = this.data.seasons[this.data.seasonIdx] || '四季';
    const nameTxt = (this.data.name || '').trim() || '自动命名';
    this.setData({
      aiSummary: `${modeTxt} · ${ironTxt}`,
      metaSummary: `${nameTxt} · ${seasonTxt}`,
    });
  },

  toggleAiOpen() {
    this.setData({ aiOpen: !this.data.aiOpen });
  },

  toggleMetaOpen() {
    this.setData({ metaOpen: !this.data.metaOpen });
  },

  selectCategory(e) {
    const idx = Number(e.currentTarget.dataset.idx);
    const id = CATEGORIES[idx].id;
    this.setData(
      {
        categoryIdx: idx,
        currentCatId: id,
        isShoes: id === 'shoes',
        supportsFlatlay: FLATLAY_CATS.indexOf(id) !== -1,
        currentGuide: GUIDES[id] || GUIDES.top,
      },
      () => this._syncSummaries()
    );
  },

  selectSeason(e) {
    this.setData({ seasonIdx: Number(e.currentTarget.dataset.idx) }, () => this._syncSummaries());
  },

  setCleanMode(e) {
    this.setData({ cleanMode: e.currentTarget.dataset.mode }, () => this._syncSummaries());
  },

  onToggleSelfieFlatlay(e) {
    this.setData({ selfieFlatlay: Boolean(e.detail.value) }, () => this._syncSummaries());
  },

  onToggleAutoCrop(e) {
    this.setData({ autoCrop: Boolean(e.detail.value) });
  },

  onToggleEnhanceLight(e) {
    this.setData({ enhanceLight: Boolean(e.detail.value) });
  },

  _effectiveCleanMode() {
    if (this.data.cleanMode === 'selfie') {
      return this.data.selfieFlatlay && this.data.supportsFlatlay ? 'selfie_flatlay' : 'selfie';
    }
    if (this.data.cleanMode === 'smart' && this.data.selfieFlatlay && this.data.supportsFlatlay) {
      return 'smart_iron';
    }
    return this.data.cleanMode;
  },

  _openNativeCrop(srcPath, targetKey) {
    if (!srcPath) return;
    if (!wx.cropImage) {
      this.setData({ [targetKey]: srcPath });
      return;
    }
    const cropScale = this.data.isShoes ? '4:3' : '3:4';
    wx.cropImage({
      src: srcPath,
      cropScale,
      success: (res) => {
        this.setData({ [targetKey]: (res && res.tempFilePath) || srcPath });
      },
      fail: () => {
        this.setData({ [targetKey]: srcPath });
      },
    });
  },

  chooseFront() {
    wx.chooseMedia({
      count: 1,
      mediaType: ['image'],
      sourceType: ['camera', 'album'],
      success: (res) => {
        if (res.tempFiles && res.tempFiles.length) {
          const path = res.tempFiles[0].tempFilePath;
          if (this.data.autoCrop) {
            this._openNativeCrop(path, 'frontImage');
          } else {
            this.setData({ frontImage: path });
          }
        }
      },
    });
  },

  cropFront() {
    this._openNativeCrop(this.data.frontImage, 'frontImage');
  },

  chooseBack() {
    wx.chooseMedia({
      count: 1,
      mediaType: ['image'],
      sourceType: ['camera', 'album'],
      success: (res) => {
        if (res.tempFiles && res.tempFiles.length) {
          const path = res.tempFiles[0].tempFilePath;
          if (this.data.autoCrop) {
            this._openNativeCrop(path, 'backImage');
          } else {
            this.setData({ backImage: path });
          }
        }
      },
    });
  },

  cropBack() {
    this._openNativeCrop(this.data.backImage, 'backImage');
  },

  clearBack() {
    this.setData({ backImage: '' });
  },

  onInput(e) {
    const key = e.currentTarget.dataset.key;
    this.setData({ [key]: e.detail.value }, () => {
      if (key === 'name') this._syncSummaries();
    });
  },

  submitUpload() {
    if (!this.data.frontImage) {
      wx.showToast({ title: this.data.isShoes ? '请先拍单只鞋外侧图' : '请先拍一张正面图', icon: 'none' });
      return;
    }

    const effMode = this._effectiveCleanMode();
    uploadQueue.enqueue({
      frontImage: this.data.frontImage,
      backImage: this.data.backImage,
      formData: {
        name: this.data.name,
        category: this.data.currentCatId,
        season: this.data.seasons[this.data.seasonIdx],
        brand: this.data.brand,
        tags: this.data.tags,
        clean_mode: effMode,
        enhance_light: this.data.enhanceLight ? 'true' : 'false',
      },
    });

    // 立刻清空当前表单，不阻塞用户连续拍/导入下一件
    this.setData(
      {
        frontImage: '',
        backImage: '',
        name: '',
        brand: '',
        tags: '',
        metaOpen: false,
        queueExpanded: true,
      },
      () => this._syncSummaries()
    );
    wx.showToast({ title: '已加入排队，可拍下一件', icon: 'success', duration: 1400 });
  },

  chooseBatchUpload() {
    wx.chooseMedia({
      count: 9,
      mediaType: ['image'],
      sourceType: ['album', 'camera'],
      success: (res) => {
        const files = (res && res.tempFiles) || [];
        if (!files.length) return;
        const effMode = this._effectiveCleanMode();
        const season = this.data.seasons[this.data.seasonIdx];
        const items = files.map((f) => ({
          frontImage: f.tempFilePath,
          backImage: '',
          formData: {
            name: '',
            category: this.data.currentCatId,
            season,
            brand: this.data.brand,
            tags: this.data.tags,
            clean_mode: effMode,
            enhance_light: this.data.enhanceLight ? 'true' : 'false',
          },
        }));
        uploadQueue.enqueueBatch(items);
        this.setData({ queueExpanded: true });
        wx.showToast({
          title: `已将 ${files.length} 件加入后台排队`,
          icon: 'success',
          duration: 1600,
        });
      },
    });
  },

  toggleQueueExpand() {
    this.setData({ queueExpanded: !this.data.queueExpanded });
  },

  clearFinishedQueue() {
    uploadQueue.clearFinished();
  },

  retryQueueItem(e) {
    const uid = e.currentTarget.dataset.uid;
    if (uid) uploadQueue.retryTask(uid);
  },

  openQueuedGarment(e) {
    const id = e.currentTarget.dataset.id;
    if (!id) return;
    wx.navigateTo({ url: `/pages/detail/index?id=${id}` });
  },
});
