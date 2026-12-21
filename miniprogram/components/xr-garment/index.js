const LIGHT_PRESETS = {
  natural: {
    clearColor: '0.95 0.94 0.91 1',
    ambientColor: '1 1 1',
    ambientIntensity: 1.65,
    keyColor: '1 0.99 0.97',
    keyIntensity: 2.35,
    rimColor: '0.92 0.96 1',
    rimIntensity: 1.15,
  },
  warm: {
    clearColor: '0.96 0.92 0.86 1',
    ambientColor: '1 0.96 0.90',
    ambientIntensity: 1.55,
    keyColor: '1 0.91 0.78',
    keyIntensity: 2.55,
    rimColor: '1 0.95 0.88',
    rimIntensity: 1.05,
  },
  dark: {
    clearColor: '0.13 0.12 0.11 1',
    ambientColor: '0.88 0.90 0.95',
    ambientIntensity: 1.15,
    keyColor: '1 0.96 0.90',
    keyIntensity: 2.8,
    rimColor: '0.78 0.86 1',
    rimIntensity: 1.75,
  },
};

const ANGLE_MAP = {
  front: 0,
  iso: 32,
  side: 90,
  back: 180,
};

Component({
  properties: {
    modelUrl: { type: String, value: '' },
    autoSpin: { type: Boolean, value: true },
    lightPreset: { type: String, value: 'natural' },
    viewAngle: { type: String, value: 'iso' },
    angleTick: { type: Number, value: 0 },
  },
  data: {
    yaw: 24,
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
          this.setData({ yaw: (this.data.yaw + 2) % 360 });
        }
      }, 45);
    },
  },
});
