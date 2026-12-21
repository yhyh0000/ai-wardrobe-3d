const api = require('../../utils/api');

const LOGIN_STORAGE_KEY = 'suhm_logged_in_v1';
const MODEL_PREF_KEY = 'studio_doll_model_v1';

Page({
  data: {
    loadingProfile: true,
    submitting: false,
    uidTag: '',
    nickname: '',
    gender: 'female',
    avatarPreview: '',
    avatarTempPath: '',
    existingStats: {
      garment_count: 0,
      outfit_count: 0,
      wear_log_count: 0,
    },
  },

  onLoad() {
    this._fetchCloudIdentity();
  },

  async _fetchCloudIdentity() {
    try {
      const me = await api.getMe();
      if (!me) return;
      const defaultNick =
        me.nickname && me.nickname !== '微信用户' && me.nickname !== '衣柜主人'
          ? me.nickname
          : '';
      let defaultGender = 'female';
      if (me.gender === 'male' || me.gender === 'female') {
        defaultGender = me.gender;
      } else {
        try {
          const savedModel = wx.getStorageSync(MODEL_PREF_KEY);
          if (savedModel === 'male' || savedModel === 'female') defaultGender = savedModel;
        } catch (e) {}
      }
      this.setData({
        uidTag: me.uid_tag || '',
        nickname: defaultNick,
        gender: defaultGender,
        avatarPreview: me.avatar_full_url || '',
        existingStats: me.stats || { garment_count: 0, outfit_count: 0, wear_log_count: 0 },
      });
    } catch (e) {
    } finally {
      this.setData({ loadingProfile: false });
    }
  },

  onChooseAvatar(e) {
    const tempPath = e && e.detail && e.detail.avatarUrl;
    if (!tempPath) return;
    this.setData({
      avatarPreview: tempPath,
      avatarTempPath: tempPath,
    });
    if (wx.vibrateShort) wx.vibrateShort({ type: 'light' });
  },

  onNicknameInput(e) {
    const val = (e && e.detail && e.detail.value != null ? String(e.detail.value) : '');
    this.setData({ nickname: val });
  },

  selectGender(e) {
    const g = e.currentTarget.dataset.g;
    if (g !== 'male' && g !== 'female') return;
    this.setData({ gender: g });
    if (wx.vibrateShort) wx.vibrateShort({ type: 'light' });
  },

  async handleWechatLogin() {
    if (this.data.submitting) return;
    await this._completeLogin({
      nickname: (this.data.nickname || '').trim() || '微信用户',
      gender: this.data.gender || 'female',
      avatarTempPath: this.data.avatarTempPath || '',
    });
  },

  async handleQuickEnter() {
    if (this.data.submitting) return;
    await this._completeLogin({
      nickname: (this.data.nickname || '').trim() || undefined,
      gender: this.data.gender || 'female',
      avatarTempPath: '',
    });
  },

  async _completeLogin({ nickname, gender, avatarTempPath }) {
    this.setData({ submitting: true });
    try {
      const payload = {
        is_registered: true,
        gender: gender === 'male' ? 'male' : 'female',
      };
      if (nickname) payload.nickname = nickname;

      const me = await api.updateMe(payload, avatarTempPath || '');

      try {
        wx.setStorageSync(LOGIN_STORAGE_KEY, {
          uid_tag: (me && me.uid_tag) || this.data.uidTag || 'WX',
          nickname: (me && me.nickname) || nickname || '微信用户',
          loggedAt: Date.now(),
        });
        wx.setStorageSync(MODEL_PREF_KEY, payload.gender);
      } catch (e) {}

      // 登录后进入衣柜时，完整播放一次「开门入场动画」增强仪式感
      const app = getApp();
      if (app && app.globalData) {
        app.globalData.closetIntroPlayed = false;
      }

      if (wx.vibrateShort) wx.vibrateShort({ type: 'medium' });
      wx.switchTab({ url: '/pages/wardrobe/index' });
    } catch (err) {
      wx.showToast({
        title: (err && err.message) || '登录失败，请检查网络重试',
        icon: 'none',
        duration: 2400,
      });
    } finally {
      this.setData({ submitting: false });
    }
  },
});
