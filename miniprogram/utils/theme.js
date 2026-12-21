const THEME_KEY = 'wardrobe_theme_v2';
const PREFS_KEY = 'wardrobe_prefs_v1';
const DIY_COMBO_KEY = 'wardrobe_diy_combo_v1';

const WHITE_DIY_ZONES = {
  top: { top: 2.2, height: 16.5, left: 3.5, right: 3.5 },
  hang: { top: 25.6, height: 24.5, left: 3.5, right: 3.5 },
  pants: { top: 50.6, height: 18.2, left: 4.5, right: 4.5, showRod: true },
  shoes: { top: 82.0, height: 16.0, left: 3.5, right: 3.5 },
};

// 16 款实景 / 纯色 / 卡通衣柜柜体（支持与任意柜门、任意衣架自由 DIY 混搭）
const CLOSET_BODIES = {
  white_diy: {
    id: 'white_diy',
    name: '暖白原木',
    tag: '简约白',
    group: 'real',
    isLightInterior: true,
    hangerTheme: 'morandi',
    interior: '/assets/closets/white_diy_interior.jpg',
    zones: WHITE_DIY_ZONES,
  },
  french_cream: {
    id: 'french_cream',
    name: '法式奶油',
    tag: '温柔',
    group: 'real',
    isLightInterior: true,
    hangerTheme: 'morandi',
    interior: '/assets/closets/french_cream_interior.jpg',
    zones: {
      top: { top: 2.6, height: 15.1, left: 4.0, right: 4.0 },
      hang: { top: 24.3, height: 32.5, left: 4.0, right: 4.0 },
      pants: { top: 61.6, height: 16.0, left: 4.0, right: 4.0 },
      shoes: { top: 79.5, height: 14.9, left: 4.0, right: 4.0 },
    },
  },
  blush_atelier: {
    id: 'blush_atelier',
    name: '巴黎裸粉',
    tag: '莫兰迪',
    group: 'real',
    isLightInterior: true,
    hangerTheme: 'morandi',
    interior: '/assets/closets/blush_atelier_interior.jpg',
    zones: {
      top: { top: 3.7, height: 14.7, left: 4.5, right: 4.5 },
      hang: { top: 24.9, height: 32.5, left: 4.5, right: 4.5 },
      pants: { top: 62.3, height: 16.1, left: 4.5, right: 4.5 },
      shoes: { top: 80.3, height: 14.7, left: 4.5, right: 4.5 },
    },
  },
  walnut_vip: {
    id: 'walnut_vip',
    name: '黑金胡桃',
    tag: '轻奢',
    group: 'real',
    isLightInterior: false,
    hangerTheme: 'dark',
    interior: '/assets/closets/walnut_vip_interior.jpg',
    zones: {
      top: { top: 12.2, height: 11.0, left: 4.5, right: 4.5 },
      hang: { top: 28.3, height: 30.9, left: 4.5, right: 4.5 },
      pants: { top: 62.8, height: 16.8, left: 4.5, right: 4.5 },
      shoes: { top: 81.3, height: 11.7, left: 4.5, right: 4.5 },
    },
  },
  obsidian_loft: {
    id: 'obsidian_loft',
    name: '潮酷展厅',
    tag: '微水泥',
    group: 'real',
    isLightInterior: false,
    hangerTheme: 'gallery',
    interior: '/assets/closets/obsidian_loft_interior.jpg',
    zones: {
      top: { top: 4.6, height: 16.6, left: 4.5, right: 4.5 },
      hang: { top: 27.9, height: 29.6, left: 4.5, right: 4.5 },
      pants: { top: 63.5, height: 13.1, left: 4.5, right: 4.5 },
      shoes: { top: 77.7, height: 13.5, left: 4.5, right: 4.5 },
    },
  },
  // 纯色极简系（6 款）
  pure_white: {
    id: 'pure_white',
    name: '纯白哑光',
    tag: '纯色',
    group: 'solid',
    isLightInterior: true,
    hangerTheme: 'acrylic',
    interior: '/assets/closets/pure_white_interior.jpg',
    zones: WHITE_DIY_ZONES,
  },
  haze_blue: {
    id: 'haze_blue',
    name: '雾霾蓝',
    tag: '纯色',
    group: 'solid',
    isLightInterior: true,
    hangerTheme: 'sky_blue',
    interior: '/assets/closets/haze_blue_interior.jpg',
    zones: WHITE_DIY_ZONES,
  },
  sage_green: {
    id: 'sage_green',
    name: '鼠尾草绿',
    tag: '纯色',
    group: 'solid',
    isLightInterior: true,
    hangerTheme: 'sage',
    interior: '/assets/closets/sage_green_interior.jpg',
    zones: WHITE_DIY_ZONES,
  },
  butter_yellow: {
    id: 'butter_yellow',
    name: '奶油鹅黄',
    tag: '纯色',
    group: 'solid',
    isLightInterior: true,
    hangerTheme: 'wood',
    interior: '/assets/closets/butter_yellow_interior.jpg',
    zones: WHITE_DIY_ZONES,
  },
  sakura_pink: {
    id: 'sakura_pink',
    name: '樱花粉',
    tag: '纯色',
    group: 'solid',
    isLightInterior: true,
    hangerTheme: 'sakura',
    interior: '/assets/closets/sakura_pink_interior.jpg',
    zones: WHITE_DIY_ZONES,
  },
  matte_black: {
    id: 'matte_black',
    name: '高级哑光黑',
    tag: '纯色',
    group: 'solid',
    isLightInterior: false,
    hangerTheme: 'gold',
    interior: '/assets/closets/matte_black_interior.jpg',
    zones: WHITE_DIY_ZONES,
  },
  // ins 卡通 / 图案系（5 款）
  cartoon_bear: {
    id: 'cartoon_bear',
    name: '奶呼呼小熊',
    tag: '卡通',
    group: 'cartoon',
    isLightInterior: true,
    hangerTheme: 'bear',
    interior: '/assets/closets/cartoon_bear_interior.jpg',
    zones: WHITE_DIY_ZONES,
  },
  cartoon_cat: {
    id: 'cartoon_cat',
    name: '软萌猫咪',
    tag: '卡通',
    group: 'cartoon',
    isLightInterior: true,
    hangerTheme: 'cat',
    interior: '/assets/closets/cartoon_cat_interior.jpg',
    zones: WHITE_DIY_ZONES,
  },
  cartoon_clouds: {
    id: 'cartoon_clouds',
    name: '蓝天白云',
    tag: '卡通',
    group: 'cartoon',
    isLightInterior: true,
    hangerTheme: 'cloud',
    interior: '/assets/closets/cartoon_clouds_interior.jpg',
    zones: WHITE_DIY_ZONES,
  },
  cartoon_gingham: {
    id: 'cartoon_gingham',
    name: '奶油格子',
    tag: '图案',
    group: 'cartoon',
    isLightInterior: true,
    hangerTheme: 'bow',
    interior: '/assets/closets/cartoon_gingham_interior.jpg',
    zones: WHITE_DIY_ZONES,
  },
  cartoon_daisy: {
    id: 'cartoon_daisy',
    name: '小雏菊花园',
    tag: '图案',
    group: 'cartoon',
    isLightInterior: true,
    hangerTheme: 'sage',
    interior: '/assets/closets/cartoon_daisy_interior.jpg',
    zones: WHITE_DIY_ZONES,
  },
};

// 18 款实景 / 纯色 / 卡通双开柜门（支持与任意柜体自由 DIY 混搭）
const CLOSET_DOORS = {
  white_glass: {
    id: 'white_glass',
    name: '白框磨砂玻璃',
    tag: '玻璃门',
    group: 'real',
    isLight: true,
    doorL: '/assets/closets/white_diy_door_l.jpg',
    doorR: '/assets/closets/white_diy_door_r.jpg',
  },
  white_arch: {
    id: 'white_arch',
    name: '纯白拱形玻璃',
    tag: '拱形门',
    group: 'real',
    isLight: true,
    doorL: '/assets/closets/white_arch_door_l.jpg',
    doorR: '/assets/closets/white_arch_door_r.jpg',
  },
  nordic_louver: {
    id: 'nordic_louver',
    name: '日系原木百叶',
    tag: '百叶门',
    group: 'real',
    isLight: true,
    doorL: '/assets/closets/nordic_louver_door_l.jpg',
    doorR: '/assets/closets/nordic_louver_door_r.jpg',
  },
  white_flat: {
    id: 'white_flat',
    name: '纯白极简平板',
    tag: '纯色门',
    group: 'solid',
    isLight: true,
    doorL: '/assets/closets/white_flat_door_l.jpg',
    doorR: '/assets/closets/white_flat_door_r.jpg',
  },
  solid_blue: {
    id: 'solid_blue',
    name: '雾霾蓝平板',
    tag: '纯色门',
    group: 'solid',
    isLight: true,
    doorL: '/assets/closets/solid_blue_door_l.jpg',
    doorR: '/assets/closets/solid_blue_door_r.jpg',
  },
  solid_sage: {
    id: 'solid_sage',
    name: '鼠尾草绿平板',
    tag: '纯色门',
    group: 'solid',
    isLight: true,
    doorL: '/assets/closets/solid_sage_door_l.jpg',
    doorR: '/assets/closets/solid_sage_door_r.jpg',
  },
  solid_butter: {
    id: 'solid_butter',
    name: '奶油鹅黄平板',
    tag: '纯色门',
    group: 'solid',
    isLight: true,
    doorL: '/assets/closets/solid_butter_door_l.jpg',
    doorR: '/assets/closets/solid_butter_door_r.jpg',
  },
  solid_pink: {
    id: 'solid_pink',
    name: '樱花粉平板',
    tag: '纯色门',
    group: 'solid',
    isLight: true,
    doorL: '/assets/closets/solid_pink_door_l.jpg',
    doorR: '/assets/closets/solid_pink_door_r.jpg',
  },
  solid_black: {
    id: 'solid_black',
    name: '哑光黑极简',
    tag: '纯色门',
    group: 'solid',
    isLight: false,
    doorL: '/assets/closets/solid_black_door_l.jpg',
    doorR: '/assets/closets/solid_black_door_r.jpg',
  },
  cartoon_bear: {
    id: 'cartoon_bear',
    name: '奶萌小熊门',
    tag: '卡通',
    group: 'cartoon',
    isLight: true,
    doorL: '/assets/closets/cartoon_bear_door_l.jpg',
    doorR: '/assets/closets/cartoon_bear_door_r.jpg',
  },
  cartoon_cat: {
    id: 'cartoon_cat',
    name: '软萌猫咪门',
    tag: '卡通',
    group: 'cartoon',
    isLight: true,
    doorL: '/assets/closets/cartoon_cat_door_l.jpg',
    doorR: '/assets/closets/cartoon_cat_door_r.jpg',
  },
  cartoon_clouds: {
    id: 'cartoon_clouds',
    name: '蓝天白云门',
    tag: '卡通',
    group: 'cartoon',
    isLight: true,
    doorL: '/assets/closets/cartoon_clouds_door_l.jpg',
    doorR: '/assets/closets/cartoon_clouds_door_r.jpg',
  },
  cartoon_gingham: {
    id: 'cartoon_gingham',
    name: '奶油格子门',
    tag: '图案',
    group: 'cartoon',
    isLight: true,
    doorL: '/assets/closets/cartoon_gingham_door_l.jpg',
    doorR: '/assets/closets/cartoon_gingham_door_r.jpg',
  },
  cartoon_daisy: {
    id: 'cartoon_daisy',
    name: '小雏菊门',
    tag: '图案',
    group: 'cartoon',
    isLight: true,
    doorL: '/assets/closets/cartoon_daisy_door_l.jpg',
    doorR: '/assets/closets/cartoon_daisy_door_r.jpg',
  },
  walnut_vip: {
    id: 'walnut_vip',
    name: '黑金长虹玻璃',
    tag: '长虹门',
    group: 'real',
    isLight: false,
    doorL: '/assets/closets/walnut_vip_door_l.jpg',
    doorR: '/assets/closets/walnut_vip_door_r.jpg',
  },
  obsidian_loft: {
    id: 'obsidian_loft',
    name: '暗黑铝框玻璃',
    tag: '玻璃门',
    group: 'real',
    isLight: false,
    doorL: '/assets/closets/obsidian_loft_door_l.jpg',
    doorR: '/assets/closets/obsidian_loft_door_r.jpg',
  },
  french_cream: {
    id: 'french_cream',
    name: '法式奶油雕花',
    tag: '雕花门',
    group: 'real',
    isLight: true,
    doorL: '/assets/closets/french_cream_door_l.jpg',
    doorR: '/assets/closets/french_cream_door_r.jpg',
  },
  blush_atelier: {
    id: 'blush_atelier',
    name: '巴黎裸粉雕花',
    tag: '雕花门',
    group: 'real',
    isLight: true,
    doorL: '/assets/closets/blush_atelier_door_l.jpg',
    doorR: '/assets/closets/blush_atelier_door_r.jpg',
  },
};

// 12 款 DIY 定制衣架（支持与任意柜体 / 柜门自由混搭，挂衣区与开门动画同步生效）
const CLOSET_HANGERS = {
  morandi: { id: 'morandi', name: '极简奶白', group: 'minimal', src: '/assets/icons/hanger-morandi.svg' },
  wood: { id: 'wood', name: '原木实木', group: 'minimal', src: '/assets/icons/hanger-wood.svg' },
  gold: { id: 'gold', name: '香槟金线', group: 'minimal', src: '/assets/icons/hanger-gold.svg' },
  acrylic: { id: 'acrylic', name: '冰透亚克力', group: 'minimal', src: '/assets/icons/hanger-acrylic.svg' },
  dark: { id: 'dark', name: '高定丝绒黑', group: 'minimal', src: '/assets/icons/hanger-dark.svg' },
  sakura: { id: 'sakura', name: '樱花粉', group: 'solid', src: '/assets/icons/hanger-sakura.svg' },
  sky_blue: { id: 'sky_blue', name: '雾霾蓝', group: 'solid', src: '/assets/icons/hanger-sky_blue.svg' },
  sage: { id: 'sage', name: '鼠尾草绿', group: 'solid', src: '/assets/icons/hanger-sage.svg' },
  bear: { id: 'bear', name: '奶萌小熊', group: 'cartoon', src: '/assets/icons/hanger-bear.svg' },
  cat: { id: 'cat', name: '软萌猫咪', group: 'cartoon', src: '/assets/icons/hanger-cat.svg' },
  cloud: { id: 'cloud', name: '蓬蓬云朵', group: 'cartoon', src: '/assets/icons/hanger-cloud.svg' },
  bow: { id: 'bow', name: '甜心蝴蝶结', group: 'cartoon', src: '/assets/icons/hanger-bow.svg' },
};

const CLOSET_BODY_LIST = [
  CLOSET_BODIES.white_diy,
  CLOSET_BODIES.pure_white,
  CLOSET_BODIES.haze_blue,
  CLOSET_BODIES.sage_green,
  CLOSET_BODIES.butter_yellow,
  CLOSET_BODIES.sakura_pink,
  CLOSET_BODIES.matte_black,
  CLOSET_BODIES.cartoon_bear,
  CLOSET_BODIES.cartoon_cat,
  CLOSET_BODIES.cartoon_clouds,
  CLOSET_BODIES.cartoon_gingham,
  CLOSET_BODIES.cartoon_daisy,
  CLOSET_BODIES.french_cream,
  CLOSET_BODIES.blush_atelier,
  CLOSET_BODIES.walnut_vip,
  CLOSET_BODIES.obsidian_loft,
];

const CLOSET_DOOR_LIST = [
  CLOSET_DOORS.white_glass,
  CLOSET_DOORS.white_arch,
  CLOSET_DOORS.nordic_louver,
  CLOSET_DOORS.white_flat,
  CLOSET_DOORS.solid_blue,
  CLOSET_DOORS.solid_sage,
  CLOSET_DOORS.solid_butter,
  CLOSET_DOORS.solid_pink,
  CLOSET_DOORS.solid_black,
  CLOSET_DOORS.cartoon_bear,
  CLOSET_DOORS.cartoon_cat,
  CLOSET_DOORS.cartoon_clouds,
  CLOSET_DOORS.cartoon_gingham,
  CLOSET_DOORS.cartoon_daisy,
  CLOSET_DOORS.french_cream,
  CLOSET_DOORS.blush_atelier,
  CLOSET_DOORS.walnut_vip,
  CLOSET_DOORS.obsidian_loft,
];

const CLOSET_HANGER_LIST = [
  CLOSET_HANGERS.morandi,
  CLOSET_HANGERS.wood,
  CLOSET_HANGERS.gold,
  CLOSET_HANGERS.acrylic,
  CLOSET_HANGERS.dark,
  CLOSET_HANGERS.sakura,
  CLOSET_HANGERS.sky_blue,
  CLOSET_HANGERS.sage,
  CLOSET_HANGERS.bear,
  CLOSET_HANGERS.cat,
  CLOSET_HANGERS.cloud,
  CLOSET_HANGERS.bow,
];

const THEMES = {
  white: {
    id: 'white',
    name: '纯白 DIY',
    enName: 'PURE WHITE DIY',
    badge: '玻璃门 · 简约白',
    tag: '简约 · 白',
    desc: '极简白框磨砂玻璃双开门 + 暖白原木衣帽间，支持自由混搭柜体/柜门与相册贴纸。',
    swatch: 'linear-gradient(135deg, #ffffff, #e5dfd5)',
    isDark: false,
    iconSuffix: '',
    primaryIconSuffix: '-white',
    tabIconSuffix: 'active',
    accentColor: '#181B20',
    placeholderColor: '#98A1AE',
    defaultLight: 'natural',
    defaultStudioBg: 'studio-white',
    navBg: '#f6f7f9',
    navFront: '#000000',
    pageBg: '#f6f7f9',
    tabBar: {
      color: '#98a1ae',
      selectedColor: '#15181e',
      backgroundColor: '#ffffff',
      borderStyle: 'white',
    },
    preview: {
      bg: '#f6f7f9',
      card: '#ffffff',
      stage: '#eef0f4',
      hero: '#1c2026',
      accent: '#181b20',
      text: '#15181e',
    },
    defaultBodyId: 'white_diy',
    defaultDoorId: 'white_glass',
    closet: { ...CLOSET_BODIES.white_diy, ...CLOSET_DOORS.white_glass, id: 'white_diy' },
  },
  cream: {
    id: 'cream',
    name: '法式名媛',
    enName: 'PARISIAN IVORY',
    badge: '女 · 简约奶油',
    tag: '女 · 奶油',
    desc: '简约奶油象牙白画布 + 淡金微光线条，清爽耐看、全页面与法式衣帽间浑然一体。',
    swatch: 'linear-gradient(135deg, #f6efe4, #d1b27a)',
    isDark: false,
    iconSuffix: '',
    primaryIconSuffix: '-white',
    tabIconSuffix: 'active',
    accentColor: '#A9874E',
    placeholderColor: '#9E9386',
    defaultLight: 'natural',
    defaultStudioBg: 'studio-warm',
    navBg: '#f6f2eb',
    navFront: '#000000',
    pageBg: '#f6f2eb',
    tabBar: {
      color: '#9c9184',
      selectedColor: '#2a241d',
      backgroundColor: '#fcfaf6',
      borderStyle: 'white',
    },
    preview: {
      bg: '#f6f2eb',
      card: '#ffffff',
      stage: '#ece5da',
      hero: '#2c251e',
      accent: '#b49257',
      text: '#26201a',
    },
    defaultBodyId: 'french_cream',
    defaultDoorId: 'french_cream',
    closet: { ...CLOSET_BODIES.french_cream, ...CLOSET_DOORS.french_cream, id: 'french_cream' },
  },
  walnut: {
    id: 'walnut',
    name: '黑金顶奢',
    enName: 'WALNUT NOIR',
    badge: '男 · 简约黑金',
    tag: '男 · 黑金',
    desc: '深胡桃炭黑空间 + 拉丝香槟金点缀，整页与黑金大理石衣帽间无缝衔接。',
    swatch: 'linear-gradient(135deg, #2b1f17, #cfa863)',
    isDark: true,
    iconSuffix: '-white',
    primaryIconSuffix: '',
    tabIconSuffix: 'walnut-active',
    accentColor: '#D4AF6A',
    placeholderColor: '#7a7066',
    defaultLight: 'warm',
    defaultStudioBg: 'studio-dark',
    navBg: '#12100e',
    navFront: '#ffffff',
    pageBg: '#12100e',
    tabBar: {
      color: '#7a7066',
      selectedColor: '#e0be7c',
      backgroundColor: '#181411',
      borderStyle: 'black',
    },
    preview: {
      bg: '#12100e',
      card: '#1b1714',
      stage: '#27201b',
      hero: '#241c16',
      accent: '#d4af6a',
      text: '#f5efe6',
    },
    defaultBodyId: 'walnut_vip',
    defaultDoorId: 'walnut_vip',
    closet: { ...CLOSET_BODIES.walnut_vip, ...CLOSET_DOORS.walnut_vip, id: 'walnut_vip' },
  },
  loft: {
    id: 'loft',
    name: '潮酷展厅',
    enName: 'OBSIDIAN LOFT',
    badge: '男 · 极简冷灰',
    tag: '男 · 潮酷',
    desc: '哑光暗灰微水泥 + 钛黑冷银，克制高级的买手店展厅，球鞋与深色单品极有质感。',
    swatch: 'linear-gradient(135deg, #22262c, #7b8696)',
    isDark: true,
    iconSuffix: '-white',
    primaryIconSuffix: '',
    tabIconSuffix: 'loft-active',
    accentColor: '#CBD5E1',
    placeholderColor: '#6d7582',
    defaultLight: 'dark',
    defaultStudioBg: 'studio-dark',
    navBg: '#111316',
    navFront: '#ffffff',
    pageBg: '#111316',
    tabBar: {
      color: '#6e7683',
      selectedColor: '#f1f5f9',
      backgroundColor: '#16191e',
      borderStyle: 'black',
    },
    preview: {
      bg: '#111316',
      card: '#191c22',
      stage: '#242932',
      hero: '#1f232b',
      accent: '#cbd5e1',
      text: '#f1f5f9',
    },
    defaultBodyId: 'obsidian_loft',
    defaultDoorId: 'obsidian_loft',
    closet: { ...CLOSET_BODIES.obsidian_loft, ...CLOSET_DOORS.obsidian_loft, id: 'obsidian_loft' },
  },
  blush: {
    id: 'blush',
    name: '巴黎裸粉',
    enName: 'BLUSH ATELIER',
    badge: '女 · 简约裸粉',
    tag: '女 · 裸粉',
    desc: '低饱和莫兰迪奶杏裸粉 + 玫瑰金细线，温柔克制不甜腻，与裸粉衣帽间一气呵成。',
    swatch: 'linear-gradient(135deg, #e5ccc1, #c38c7c)',
    isDark: false,
    iconSuffix: '',
    primaryIconSuffix: '-white',
    tabIconSuffix: 'blush-active',
    accentColor: '#B57F71',
    placeholderColor: '#A6938D',
    defaultLight: 'natural',
    defaultStudioBg: 'studio-warm',
    navBg: '#f6efec',
    navFront: '#000000',
    pageBg: '#f6efec',
    tabBar: {
      color: '#a3918b',
      selectedColor: '#5c3f38',
      backgroundColor: '#fdfaf8',
      borderStyle: 'white',
    },
    preview: {
      bg: '#f6efec',
      card: '#ffffff',
      stage: '#ecdfd9',
      hero: '#523b35',
      accent: '#bd8779',
      text: '#322522',
    },
    defaultBodyId: 'blush_atelier',
    defaultDoorId: 'blush_atelier',
    closet: { ...CLOSET_BODIES.blush_atelier, ...CLOSET_DOORS.blush_atelier, id: 'blush_atelier' },
  },
};

const THEME_LIST = [THEMES.white, THEMES.walnut, THEMES.loft, THEMES.cream, THEMES.blush];

const LEGACY_MAP = {
  gallery: 'white',
  dark: 'walnut',
  morandi: 'blush',
};

const DEFAULT_PREFS = {
  gridCols: 2,
  wearCountMode: 'smart',
  default3dLight: 'auto',
};

function getThemeId() {
  try {
    const saved = wx.getStorageSync(THEME_KEY);
    if (saved && THEMES[saved]) return saved;
    const old = wx.getStorageSync('wardrobe_theme_v1');
    if (old && LEGACY_MAP[old]) return LEGACY_MAP[old];
  } catch (e) {}
  return 'white';
}

function getTheme() {
  return THEMES[getThemeId()] || THEMES.white;
}

function getDiyCombo() {
  const t = getTheme();
  let bodyId = t.defaultBodyId;
  let doorId = t.defaultDoorId;
  let hangerId = '';
  try {
    const saved = wx.getStorageSync(DIY_COMBO_KEY);
    if (saved && typeof saved === 'object') {
      if (saved.bodyId && CLOSET_BODIES[saved.bodyId]) bodyId = saved.bodyId;
      if (saved.doorId && CLOSET_DOORS[saved.doorId]) doorId = saved.doorId;
      if (saved.hangerId && CLOSET_HANGERS[saved.hangerId]) hangerId = saved.hangerId;
    }
  } catch (e) {}
  return { bodyId, doorId, hangerId };
}

function setDiyCombo(patch) {
  const cur = getDiyCombo();
  const next = {
    bodyId: patch && patch.bodyId && CLOSET_BODIES[patch.bodyId] ? patch.bodyId : cur.bodyId,
    doorId: patch && patch.doorId && CLOSET_DOORS[patch.doorId] ? patch.doorId : cur.doorId,
    hangerId:
      patch && Object.prototype.hasOwnProperty.call(patch, 'hangerId')
        ? (patch.hangerId && CLOSET_HANGERS[patch.hangerId] ? patch.hangerId : '')
        : cur.hangerId,
  };
  try {
    wx.setStorageSync(DIY_COMBO_KEY, next);
  } catch (e) {}
  return next;
}

function getResolvedCloset() {
  const combo = getDiyCombo();
  const body = CLOSET_BODIES[combo.bodyId] || CLOSET_BODIES.white_diy;
  const door = CLOSET_DOORS[combo.doorId] || CLOSET_DOORS.white_glass;
  const fallbackHangerId = CLOSET_HANGERS[body.hangerTheme] ? body.hangerTheme : 'morandi';
  const hanger = (combo.hangerId && CLOSET_HANGERS[combo.hangerId]) || CLOSET_HANGERS[fallbackHangerId] || CLOSET_HANGERS.morandi;
  return {
    ...body,
    bodyId: body.id,
    bodyName: body.name,
    doorId: door.id,
    doorName: door.name,
    doorL: door.doorL,
    doorR: door.doorR,
    isLightDoor: door.isLight,
    hangerId: hanger.id,
    hangerName: hanger.name,
    hangerTheme: hanger.id,
    hangerSrc: hanger.src,
  };
}

function setThemeId(id, options = {}) {
  const mapped = LEGACY_MAP[id] || id;
  const safeId = THEMES[mapped] ? mapped : 'white';
  const cfg = THEMES[safeId];
  try {
    wx.setStorageSync(THEME_KEY, safeId);
  } catch (e) {}
  // 默认保留用户 DIY 的衣柜柜体/柜门/衣架不被覆盖；仅当显式勾选同步重置时才切为该主题默认衣柜
  if (options && options.syncCloset) {
    setDiyCombo({ bodyId: cfg.defaultBodyId, doorId: cfg.defaultDoorId, hangerId: '' });
  }
  return cfg;
}

function getPrefs() {
  try {
    const saved = wx.getStorageSync(PREFS_KEY);
    if (saved && typeof saved === 'object') {
      return { ...DEFAULT_PREFS, ...saved };
    }
  } catch (e) {}
  return { ...DEFAULT_PREFS };
}

function setPrefs(patch) {
  const next = { ...getPrefs(), ...patch };
  try {
    wx.setStorageSync(PREFS_KEY, next);
  } catch (e) {}
  return next;
}

function resolve3dLightPreset() {
  const prefs = getPrefs();
  if (prefs.default3dLight && prefs.default3dLight !== 'auto') {
    return prefs.default3dLight;
  }
  return getTheme().defaultLight;
}

const TAB_NAMES = ['wardrobe', 'add', 'studio', 'outfits', 'profile'];

function applyTheme(page, options = {}) {
  const cfg = getTheme();
  const prefs = getPrefs();
  const closetCfg = getResolvedCloset();

  try {
    wx.setNavigationBarColor({
      frontColor: cfg.navFront,
      backgroundColor: cfg.navBg,
      animation: { duration: 180, timingFunc: 'easeInOut' },
    });
  } catch (e) {}

  try {
    wx.setBackgroundColor({
      backgroundColor: cfg.pageBg,
      backgroundColorTop: cfg.pageBg,
      backgroundColorBottom: cfg.pageBg,
    });
  } catch (e) {}

  if (options.isTabPage) {
    try {
      wx.setTabBarStyle(cfg.tabBar);
      const suffix = cfg.tabIconSuffix || 'active';
      TAB_NAMES.forEach((name, index) => {
        wx.setTabBarItem({
          index,
          iconPath: `assets/tabbar/${name}.png`,
          selectedIconPath: `assets/tabbar/${name}-${suffix}.png`,
        });
      });
    } catch (e) {}
  }

  if (page && typeof page.setData === 'function') {
    page.setData({
      theme: cfg.id,
      themeName: cfg.name,
      isDark: cfg.isDark,
      iconSuffix: cfg.iconSuffix,
      primaryIconSuffix: cfg.primaryIconSuffix,
      themeAccent: cfg.accentColor,
      placeholderColor: cfg.placeholderColor,
      closetCfg,
      prefs,
    });
  }

  return { cfg, prefs, closetCfg };
}

module.exports = {
  THEMES,
  THEME_LIST,
  CLOSET_BODIES,
  CLOSET_DOORS,
  CLOSET_HANGERS,
  CLOSET_BODY_LIST,
  CLOSET_DOOR_LIST,
  CLOSET_HANGER_LIST,
  DEFAULT_PREFS,
  getThemeId,
  setThemeId,
  getTheme,
  getDiyCombo,
  setDiyCombo,
  getResolvedCloset,
  getPrefs,
  setPrefs,
  resolve3dLightPreset,
  applyTheme,
};
