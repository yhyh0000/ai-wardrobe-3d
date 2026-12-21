const LIGHT_PRESETS = {
  natural: {
    clearColor: '0.95 0.96 0.97 1',
    ambientColor: '1 1 1',
    ambientIntensity: 1.55,
    keyColor: '1 0.99 0.97',
    keyIntensity: 2.25,
    rimColor: '0.90 0.94 1',
    rimIntensity: 1.25,
  },
  warm: {
    clearColor: '0.96 0.93 0.89 1',
    ambientColor: '1 0.97 0.92',
    ambientIntensity: 1.5,
    keyColor: '1 0.92 0.82',
    keyIntensity: 2.4,
    rimColor: '1 0.95 0.88',
    rimIntensity: 1.1,
  },
  dark: {
    clearColor: '0.10 0.11 0.13 1',
    ambientColor: '0.88 0.90 0.95',
    ambientIntensity: 1.15,
    keyColor: '1 0.96 0.90',
    keyIntensity: 2.7,
    rimColor: '0.78 0.86 1',
    rimIntensity: 1.85,
  },
};

const ANGLE_MAP = {
  front: 0,
  iso: 28,
  side: 90,
  back: 180,
};

Component({
  properties: {
    mannequinUrl: { type: String, value: '' },
    mannequinAssetId: { type: String, value: 'mannequin-unisex' },
    slotTop: { type: Object, value: null },
    slotOuter: { type: Object, value: null },
    slotBottom: { type: Object, value: null },
    slotDress: { type: Object, value: null },
    slotShoes: { type: Object, value: null },
    slotBag: { type: Object, value: null },
    slotAccessory: { type: Object, value: null },
    autoSpin: { type: Boolean, value: false },
    lightPreset: { type: String, value: 'natural' },
    viewAngle: { type: String, value: 'front' },
    angleTick: { type: Number, value: 0 },
  },
  data: {
    yaw: 0,
    ...LIGHT_PRESETS.natural,
  },
  observers: {
    lightPreset(preset) {
      const cfg = LIGHT_PRESETS[preset] || LIGHT_PRESETS.natural;
      this.setData(cfg);
    },
    angleTick() {
      const deg = ANGLE_MAP[this.data.viewAngle];
      if (deg !== undefined) {
        this.setData({ yaw: deg });
      }
    },
  },
  lifetimes: {
    detached() {
      if (this._timer) clearInterval(this._timer);
    },
  },
  methods: {
    handleReady({ detail }) {
      this.scene = detail.value;
      this.triggerEvent('ready');
      this._startSpinLoop();
    },
    handleAssetsLoaded() {
      this.triggerEvent('loaded');
    },
    _startSpinLoop() {
      if (this._timer) clearInterval(this._timer);
      this._timer = setInterval(() => {
        if (this.data.autoSpin) {
          this.setData({ yaw: (this.data.yaw + 1.5) % 360 });
        }
      }, 45);
    },
  },
});
