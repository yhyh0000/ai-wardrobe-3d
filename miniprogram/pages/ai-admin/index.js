const api = require('../../utils/api');
const themeUtil = require('../../utils/theme');

Page({
  data: {
    theme: 'white',
    isDark: false,
    iconSuffix: '',
    primaryIconSuffix: '-white',
    themeAccent: '#181B20',
    placeholderColor: '#98A1AE',

    loading: true,
    providers: [],
    activeProvider: null,

    formOpen: false,
    editingId: null,
    editingKeyMasked: '',
    formName: '',
    formBase: '',
    formKey: '',
    formModel: 'gpt-image-1.5',
    formSetActive: true,

    probing: false,
    probeInfo: '',
    probedModels: [],
    filteredModels: [],
    imageModelMap: {},
    modelFilter: '',
    saving: false,
  },

  onShow() {
    themeUtil.applyTheme(this);
    this.loadProviders();
  },

  noop() {},

  async loadProviders() {
    this.setData({ loading: true });
    try {
      const res = await api.listAiProviders();
      this.setData({
        providers: (res && res.items) || [],
        activeProvider: (res && res.active) || null,
      });
    } catch (err) {
      wx.showToast({ title: (err && err.message) || '无权访问或加载失败', icon: 'none', duration: 2400 });
    } finally {
      this.setData({ loading: false });
    }
  },

  openCreateForm() {
    this.setData({
      formOpen: true,
      editingId: null,
      editingKeyMasked: '',
      formName: '',
      formBase: '',
      formKey: '',
      formModel: 'gpt-image-1.5',
      formSetActive: true,
      probeInfo: '',
      probedModels: [],
      filteredModels: [],
      imageModelMap: {},
      modelFilter: '',
    });
  },

  openEditForm(e) {
    const idx = Number(e.currentTarget.dataset.idx);
    const p = this.data.providers[idx];
    if (!p) return;
    this.setData({
      formOpen: true,
      editingId: p.id,
      editingKeyMasked: p.api_key_masked || '••••••••',
      formName: p.name || '',
      formBase: p.api_base || '',
      formKey: '',
      formModel: p.model || 'gpt-image-1.5',
      formSetActive: !!p.is_active,
      probeInfo: '',
      probedModels: [],
      filteredModels: [],
      imageModelMap: {},
      modelFilter: '',
    });
  },

  closeForm() {
    this.setData({ formOpen: false });
  },

  onFormInput(e) {
    const key = e.currentTarget.dataset.key;
    this.setData({ [key]: e.detail.value });
  },

  onToggleSetActive(e) {
    this.setData({ formSetActive: Boolean(e.detail.value) });
  },

  async probeModels() {
    if (this.data.probing) return;
    const base = (this.data.formBase || '').trim();
    const key = (this.data.formKey || '').trim();
    if (!base || (!key && !this.data.editingId)) {
      wx.showToast({ title: '请先填写接口地址和 Key', icon: 'none' });
      return;
    }
    this.setData({ probing: true, probeInfo: '正在探测模型...' });
    try {
      const res = await api.probeAiModels(base, key, this.data.editingId);
      const models = (res && res.models) || [];
      const imgList = (res && res.image_models) || [];
      const imgMap = {};
      imgList.forEach((m) => {
        imgMap[m] = true;
      });
      this.setData({
        probedModels: models,
        filteredModels: models.slice(0, 48),
        imageModelMap: imgMap,
        modelFilter: '',
        probeInfo: `共 ${res.total || models.length} 个模型（${imgList.length} 个生图模型 · ${res.elapsed_ms || 0}ms）`,
      });
      if (!this.data.formModel && imgList.length) {
        this.setData({ formModel: imgList[0] });
      }
      wx.showToast({ title: `已获取 ${imgList.length} 个生图模型`, icon: 'success' });
    } catch (err) {
      this.setData({ probeInfo: (err && err.message) || '探测失败' });
      wx.showToast({ title: (err && err.message) || '探测失败', icon: 'none', duration: 2600 });
    } finally {
      this.setData({ probing: false });
    }
  },

  onModelFilterInput(e) {
    const kw = (e.detail.value || '').trim().toLowerCase();
    const all = this.data.probedModels || [];
    const list = kw ? all.filter((m) => m.toLowerCase().indexOf(kw) !== -1) : all;
    this.setData({ modelFilter: e.detail.value, filteredModels: list.slice(0, 48) });
  },

  pickProbedModel(e) {
    const m = e.currentTarget.dataset.model;
    if (!m) return;
    this.setData({ formModel: m });
    if (wx.vibrateShort) wx.vibrateShort({ type: 'light' });
  },

  async saveProvider() {
    if (this.data.saving) return;
    const name = (this.data.formName || '').trim();
    const api_base = (this.data.formBase || '').trim();
    const api_key = (this.data.formKey || '').trim();
    const model = (this.data.formModel || '').trim();
    if (!name || !api_base || !model || (!this.data.editingId && !api_key)) {
      wx.showToast({ title: '请填写完整的名称、地址、Key 与模型', icon: 'none' });
      return;
    }
    this.setData({ saving: true });
    try {
      const payload = {
        name,
        api_base,
        model,
        set_active: this.data.formSetActive,
      };
      if (api_key) payload.api_key = api_key;
      if (this.data.editingId) {
        await api.updateAiProvider(this.data.editingId, payload);
      } else {
        await api.createAiProvider(payload);
      }
      this.setData({ formOpen: false });
      wx.showToast({ title: '已保存', icon: 'success' });
      await this.loadProviders();
    } catch (err) {
      wx.showToast({ title: (err && err.message) || '保存失败', icon: 'none', duration: 2400 });
    } finally {
      this.setData({ saving: false });
    }
  },

  async activateProvider(e) {
    const id = Number(e.currentTarget.dataset.id);
    if (!id) return;
    wx.showLoading({ title: '切换中...' });
    try {
      await api.activateAiProvider(id);
      wx.hideLoading();
      wx.showToast({ title: '已切换生效', icon: 'success' });
      await this.loadProviders();
    } catch (err) {
      wx.hideLoading();
      wx.showToast({ title: (err && err.message) || '切换失败', icon: 'none' });
    }
  },

  deleteProvider(e) {
    const id = Number(e.currentTarget.dataset.id);
    const name = e.currentTarget.dataset.name || '该供应商';
    wx.showModal({
      title: '删除供应商配置？',
      content: `确定删除「${name}」吗？`,
      confirmColor: '#D64545',
      success: async (res) => {
        if (!res.confirm) return;
        try {
          await api.deleteAiProvider(id);
          wx.showToast({ title: '已删除', icon: 'success' });
          await this.loadProviders();
        } catch (err) {
          wx.showToast({ title: (err && err.message) || '删除失败', icon: 'none' });
        }
      },
    });
  },
});
