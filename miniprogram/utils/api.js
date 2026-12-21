const { BASE_URL, USE_CLOUD_PROXY, CLOUD_ENV_ID } = require('./config');

const fs = wx.getFileSystemManager ? wx.getFileSystemManager() : null;
const CACHE_DIR = wx.env && wx.env.USER_DATA_PATH ? `${wx.env.USER_DATA_PATH}/wcache` : '';
const inflightFiles = new Map();
const localFileMap = new Map(); // relPath -> local file path
let _lastCachePruneAt = 0;

function formatBytes(bytes) {
  if (!bytes || bytes <= 0) return '0 B';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function getLocalCacheStats() {
  if (!fs || !CACHE_DIR) return { files: 0, bytes: 0, sizeText: '0 B' };
  let files = 0;
  let bytes = 0;
  try {
    const names = fs.readdirSync(CACHE_DIR) || [];
    for (let i = 0; i < names.length; i++) {
      const full = `${CACHE_DIR}/${names[i]}`;
      try {
        const st = fs.statSync(full);
        if (st && st.isFile && st.isFile()) {
          files += 1;
          bytes += Number(st.size) || 0;
        }
      } catch (e) {}
    }
  } catch (e) {}
  return { files, bytes, sizeText: formatBytes(bytes) };
}

function pruneLocalCache({
  maxBytes = 60 * 1024 * 1024,
  maxFiles = 140,
  maxAgeMs = 14 * 24 * 3600 * 1000,
  tryonAgeMs = 24 * 3600 * 1000,
} = {}) {
  if (!fs || !CACHE_DIR) return { removed: 0, freedBytes: 0 };
  const nowMs = Date.now();
  const entries = [];
  let totalBytes = 0;
  try {
    const names = fs.readdirSync(CACHE_DIR) || [];
    for (let i = 0; i < names.length; i++) {
      const name = names[i];
      const full = `${CACHE_DIR}/${name}`;
      try {
        const st = fs.statSync(full);
        if (st && st.isFile && st.isFile()) {
          const mtimeMs = Number(st.lastModifiedTime || 0) * 1000;
          const size = Number(st.size) || 0;
          entries.push({ name, full, size, mtimeMs });
          totalBytes += size;
        }
      } catch (e) {}
    }
  } catch (e) {
    return { removed: 0, freedBytes: 0 };
  }

  let removed = 0;
  let freedBytes = 0;
  const kept = [];

  const unlinkOne = (it) => {
    try {
      fs.unlinkSync(it.full);
      removed += 1;
      freedBytes += it.size;
      totalBytes -= it.size;
      localFileMap.forEach((v, k) => {
        if (v === it.full) localFileMap.delete(k);
      });
    } catch (e) {}
  };

  // 1) 优先清理超过 24 小时的未保存试穿临时缓存，以及超过 14 天的老缓存
  for (let i = 0; i < entries.length; i++) {
    const it = entries[i];
    const age = it.mtimeMs > 0 ? nowMs - it.mtimeMs : 0;
    const isTmpTryon = it.name.startsWith('uploads_tryon_');
    if ((isTmpTryon && age > tryonAgeMs) || age > maxAgeMs) {
      unlinkOne(it);
    } else {
      kept.push(it);
    }
  }

  // 2) 超出容量或数量上限时，按时间从旧到新淘汰（保留最新缓存）
  if (totalBytes > maxBytes || kept.length > maxFiles) {
    kept.sort((a, b) => a.mtimeMs - b.mtimeMs);
    const targetBytes = Math.round(maxBytes * 0.75);
    const targetFiles = Math.round(maxFiles * 0.8);
    let remain = kept.length;
    for (let i = 0; i < kept.length; i++) {
      if (totalBytes <= targetBytes && remain <= targetFiles) break;
      unlinkOne(kept[i]);
      remain -= 1;
    }
  }

  _lastCachePruneAt = nowMs;
  return { removed, freedBytes };
}

function clearLocalCache() {
  if (!fs || !CACHE_DIR) return { removed: 0, freedBytes: 0, sizeText: '0 B' };
  let removed = 0;
  let freedBytes = 0;
  try {
    const names = fs.readdirSync(CACHE_DIR) || [];
    for (let i = 0; i < names.length; i++) {
      const full = `${CACHE_DIR}/${names[i]}`;
      try {
        const st = fs.statSync(full);
        const sz = (st && Number(st.size)) || 0;
        fs.unlinkSync(full);
        removed += 1;
        freedBytes += sz;
      } catch (e) {}
    }
  } catch (e) {}
  localFileMap.clear();
  return { removed, freedBytes, sizeText: formatBytes(freedBytes) };
}

function isCloudMode() {
  return Boolean(USE_CLOUD_PROXY && CLOUD_ENV_ID && wx.cloud);
}

function ensureCacheDir() {
  if (!fs || !CACHE_DIR) return;
  try {
    fs.accessSync(CACHE_DIR);
  } catch (e) {
    try {
      fs.mkdirSync(CACHE_DIR, true);
    } catch (e2) {}
  }
}

function relToLocalPath(relPath) {
  const clean = (relPath || '').split('?')[0].replace(/^\/+/, '').replace(/[^a-zA-Z0-9._-]/g, '_');
  return `${CACHE_DIR}/${clean}`;
}

function getCachedLocal(relPath) {
  if (!relPath || !fs || !CACHE_DIR) return '';
  const clean = relPath.split('?')[0];
  if (localFileMap.has(clean)) return localFileMap.get(clean);
  const target = relToLocalPath(clean);
  try {
    fs.accessSync(target);
    localFileMap.set(clean, target);
    return target;
  } catch (e) {
    return '';
  }
}

async function callProxyWithRetry(data, retries = 2) {
  let lastErr = null;
  for (let attempt = 0; attempt <= retries; attempt++) {
    try {
      const res = await wx.cloud.callFunction({
        name: 'wardrobeProxy',
        data,
      });
      const ret = res && res.result;
      if (ret && ret.ok) return ret;
      const detail = (ret && ret.detail) || '云函数代理请求失败';
      // 仅对超时/网络抖动自动重试，业务 4xx 错误直接抛出
      if (ret && ret.statusCode && ret.statusCode >= 400 && ret.statusCode < 500) {
        throw new Error(detail);
      }
      lastErr = new Error(detail);
    } catch (err) {
      lastErr = err;
      const msg = (err && (err.message || err.errMsg)) || '';
      if (msg && !/timeout|TIME_LIMIT|504003|network|ECONNRESET|socket/i.test(msg) && attempt >= 1) {
        throw err;
      }
    }
    if (attempt < retries) {
      await new Promise((r) => setTimeout(r, 350));
    }
  }
  throw lastErr || new Error('云开发通道连接失败');
}

async function fetchToLocalCache(relPath, forceRefresh = false) {
  if (!relPath || !relPath.startsWith('/uploads/') || !fs || !CACHE_DIR) return '';
  const clean = relPath.split('?')[0];
  if (!forceRefresh) {
    const hit = getCachedLocal(clean);
    if (hit) return hit;
  }
  if (inflightFiles.has(clean)) return inflightFiles.get(clean);

  const p = (async () => {
    ensureCacheDir();
    const chunks = [];
    let offset = 0;
    for (let step = 0; step < 8; step++) {
      const ret = await callProxyWithRetry(
        { action: 'fetchFile', path: clean, offset, chunkSize: 600000 },
        1
      );
      if (!ret || !ret.ok || !ret.base64) {
        throw new Error((ret && ret.detail) || '拉取资源失败');
      }
      chunks.push(wx.base64ToArrayBuffer(ret.base64));
      if (ret.done) break;
      offset = ret.nextOffset;
    }

    // 合并分片并写入手机本地缓存目录（永久免重复拉取）
    const totalLen = chunks.reduce((acc, ab) => acc + ab.byteLength, 0);
    const merged = new Uint8Array(totalLen);
    let pos = 0;
    chunks.forEach((ab) => {
      merged.set(new Uint8Array(ab), pos);
      pos += ab.byteLength;
    });

    const target = relToLocalPath(clean);
    fs.writeFileSync(target, merged.buffer);
    localFileMap.set(clean, target);
    if (Date.now() - _lastCachePruneAt > 5 * 60 * 1000) {
      setTimeout(() => pruneLocalCache(), 800);
    }
    return target;
  })()
    .catch((err) => {
      console.warn('fetchToLocalCache failed:', clean, err);
      return '';
    })
    .finally(() => {
      inflightFiles.delete(clean);
    });

  inflightFiles.set(clean, p);
  return p;
}

function collectRelPaths(obj, out, include3D = false) {
  if (!obj || typeof obj !== 'object') return;
  if (Array.isArray(obj)) {
    obj.forEach((it) => collectRelPaths(it, out, include3D));
    return;
  }
  ['cutout_url', 'back_cutout_url', 'avatar_url', 'tryon_url', 'cover_url', 'wear_layer_male_url', 'wear_layer_female_url', 'wear_layer_url'].forEach((k) => {
    if (obj[k] && typeof obj[k] === 'string' && obj[k].startsWith('/uploads/')) out.add(obj[k].split('?')[0]);
  });
  if (include3D && obj.model_3d_url && obj.model_3d_url.startsWith('/uploads/')) {
    out.add(obj.model_3d_url.split('?')[0]);
  }
  if (obj.garment) collectRelPaths(obj.garment, out, include3D);
  if (obj.outfit) collectRelPaths(obj.outfit, out, include3D);
  if (Array.isArray(obj.items)) collectRelPaths(obj.items, out, include3D);
}

async function ensureAssetsCached(payload, { include3D = false, forceRefresh = false } = {}) {
  const paths = new Set();
  collectRelPaths(payload, paths, include3D);
  const missing = Array.from(paths).filter((p) => forceRefresh || !getCachedLocal(p));
  if (!missing.length) return;
  // 4 并发拉取到手机本地缓存，首次拉完后续 0ms 秒开
  const concurrency = 4;
  for (let i = 0; i < missing.length; i += concurrency) {
    const group = missing.slice(i, i + concurrency);
    await Promise.all(group.map((p) => fetchToLocalCache(p, forceRefresh)));
  }
}

function fullUrl(path) {
  if (!path) return '';
  if (path.startsWith('http://') || path.startsWith('https://') || path.startsWith('wxfile://')) return path;
  if (isCloudMode() && path.startsWith('/uploads/')) {
    const cached = getCachedLocal(path);
    if (cached) return cached;
  }
  return `${BASE_URL}${path.startsWith('/') ? '' : '/'}${path}`;
}

function hydrateGarment(g) {
  if (!g) return g;
  return {
    ...g,
    original_full_url: fullUrl(g.original_url),
    cutout_full_url: fullUrl(g.cutout_url),
    back_original_full_url: fullUrl(g.back_original_url),
    back_cutout_full_url: fullUrl(g.back_cutout_url),
    model_3d_full_url: fullUrl(g.model_3d_url),
    wear_layer_male_full_url: fullUrl(g.wear_layer_male_url),
    wear_layer_female_full_url: fullUrl(g.wear_layer_female_url),
  };
}

function hydrateOutfit(o) {
  if (!o) return o;
  return {
    ...o,
    cover_full_url: fullUrl(o.cover_url),
    items: (o.items || []).map((it) => ({
      ...it,
      garment: hydrateGarment(it.garment),
    })),
  };
}

async function request(url, method = 'GET', data = {}, opts = {}) {
  if (isCloudMode()) {
    try {
      const ret = await callProxyWithRetry(
        {
          action: 'request',
          path: url,
          method,
          data: method === 'GET' ? undefined : data,
        },
        method === 'GET' ? 2 : 1
      );
      await ensureAssetsCached(ret.data, {
        include3D: Boolean(opts.include3D),
        forceRefresh: Boolean(opts.forceRefresh),
      });
      return ret.data;
    } catch (err) {
      throw new Error((err && (err.message || err.errMsg)) || '云开发通道连接失败');
    }
  }

  return new Promise((resolve, reject) => {
    wx.request({
      url: `${BASE_URL}${url}`,
      method,
      data,
      header: { 'Content-Type': 'application/json' },
      success(res) {
        if (res.statusCode >= 200 && res.statusCode < 300) {
          resolve(res.data);
        } else {
          const msg = (res.data && res.data.detail) || `请求失败(${res.statusCode})`;
          reject(new Error(msg));
        }
      },
      fail(err) {
        reject(new Error(err.errMsg || '网络连接失败，请确认云端服务已启动'));
      },
    });
  });
}

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

async function pollUploadJob(jobId) {
  for (let i = 0; i < 75; i++) {
    await sleep(1200);
    const job = await request(`/api/upload-jobs/${jobId}`, 'GET', {}, { include3D: true, forceRefresh: true });
    if (job.status === 'done') return job;
    if (job.status === 'error') throw new Error(job.message || '云端 AI 处理失败');
  }
  throw new Error('AI 建模处理超时，请稍后刷新衣柜查看');
}

function compressForCloud(filePath, quality = 72, compressedWidth = 960) {
  return new Promise((resolve) => {
    if (!wx.compressImage) {
      resolve(filePath);
      return;
    }
    wx.compressImage({
      src: filePath,
      quality,
      compressedWidth,
      success: (res) => resolve((res && res.tempFilePath) || filePath),
      fail: () => resolve(filePath),
    });
  });
}

async function readSafeBase64ForCloud(filePath, maxB64Len = 580000) {
  if (!filePath || !fs) return '';
  const stages = [
    [72, 920],
    [54, 740],
    [38, 580],
    [28, 460],
  ];
  let curPath = filePath;
  let b64 = '';
  for (let i = 0; i < stages.length; i++) {
    const [q, w] = stages[i];
    curPath = await compressForCloud(curPath, q, w);
    try {
      b64 = fs.readFileSync(curPath, 'base64');
    } catch (e) {
      b64 = '';
    }
    if (b64 && b64.length <= maxB64Len) {
      return b64;
    }
  }
  if (!b64) {
    throw new Error('读取照片失败，请重新选择图片');
  }
  if (b64.length > 860000) {
    throw new Error('自拍照片体积过大，请换一张普通分辨率的照片或截屏后上传');
  }
  return b64;
}

async function _uploadSingle(url, filePath, formData = {}, onStage = null) {
  if (isCloudMode()) {
    if (onStage) onStage('正在压缩并上传原图');
    const compressedPath = await compressForCloud(filePath);
    const fileBase64 = fs.readFileSync(compressedPath, 'base64');
    if (fileBase64.length > 900000) {
      // 二次强压缩保证不超过 1MB 云函数入参限制
      const smaller = await new Promise((resolve) => {
        wx.compressImage({
          src: compressedPath,
          quality: 55,
          compressedWidth: 800,
          success: (r) => resolve(r.tempFilePath || compressedPath),
          fail: () => resolve(compressedPath),
        });
      });
      const b64Small = fs.readFileSync(smaller, 'base64');
      return _submitCloudUpload(url, b64Small, 'garment.jpg', formData, onStage);
    }
    return _submitCloudUpload(url, fileBase64, 'garment.jpg', formData, onStage);
  }

  if (onStage) onStage('正在上传并 AI 处理中');
  return new Promise((resolve, reject) => {
    wx.uploadFile({
      url: `${BASE_URL}${url}`,
      filePath,
      name: 'file',
      formData,
      timeout: 120000,
      success(res) {
        try {
          const parsed = JSON.parse(res.data);
          if (res.statusCode >= 200 && res.statusCode < 300) {
            resolve(parsed);
          } else {
            reject(new Error(parsed.detail || '上传处理失败'));
          }
        } catch (e) {
          reject(new Error('后端返回解析失败'));
        }
      },
      fail(err) {
        reject(new Error(err.errMsg || '上传失败'));
      },
    });
  });
}

async function _submitCloudUpload(url, fileBase64, filename, formData, onStage = null) {
  const asyncUrl = url.endsWith('/upload')
    ? '/api/garments/upload-async'
    : url.replace('/back-photo', '/back-photo-async');
  const ret = await callProxyWithRetry(
    {
      action: 'uploadAsync',
      path: asyncUrl,
      fileBase64,
      filename,
      formData,
    },
    1
  );
  if (!ret || !ret.ok || !ret.data || !ret.data.job_id) {
    throw new Error((ret && ret.detail) || '提交上传失败');
  }
  if (onStage) {
    const cm = (formData && formData.clean_mode) || 'smart';
    if (url.indexOf('/back-photo') !== -1) {
      onStage('正在融合背面双面 3D 贴图');
    } else if (cm === 'smart_iron' || cm === 'selfie_flatlay' || cm === 'iron') {
      onStage('AI 自动熨平拉直与 3D 建模中');
    } else if (cm === 'selfie') {
      onStage('自拍单品精抠与 3D 建模中');
    } else {
      onStage('AI 精抠去杂物与 3D 建模中');
    }
  }
  const done = await pollUploadJob(ret.data.job_id);
  return url.endsWith('/upload') ? done.garment : { garment: done.garment };
}

async function uploadGarment(frontPath, formData, backPath = '', onStage = null) {
  const created = await _uploadSingle('/api/garments/upload', frontPath, formData, onStage);
  if (backPath) {
    const dual = await _uploadSingle(`/api/garments/${created.id}/back-photo`, backPath, {}, onStage);
    return hydrateGarment(dual.garment);
  }
  return hydrateGarment(created);
}

function uploadBackPhoto(garmentId, backPath) {
  return _uploadSingle(`/api/garments/${garmentId}/back-photo`, backPath, {}).then((res) => ({
    ...res,
    garment: hydrateGarment(res.garment),
  }));
}

async function resolveAsset(relPath, forceRefresh = false) {
  if (!relPath) return '';
  if (relPath.startsWith('http://') || relPath.startsWith('https://') || relPath.startsWith('wxfile://')) {
    return relPath;
  }
  if (isCloudMode() && relPath.startsWith('/uploads/')) {
    const local = await fetchToLocalCache(relPath, forceRefresh);
    if (local) return local;
  }
  return fullUrl(relPath);
}

module.exports = {
  BASE_URL,
  isCloudMode,
  fullUrl,
  resolveAsset,
  getLocalCacheStats,
  pruneLocalCache,
  clearLocalCache,
  hydrateGarment,
  hydrateOutfit,
  getMeta: () => request('/api/meta'),
  getMe: () =>
    request('/api/me').then((u) => ({
      ...u,
      avatar_full_url: fullUrl(u.avatar_url),
    })),
  updateMe: async (payload = {}, avatarTempPath = '') => {
    const body = { ...payload };
    if (avatarTempPath && fs) {
      body.avatar_base64 = await readSafeBase64ForCloud(avatarTempPath, 420000);
    }
    const u = await request('/api/me', 'PUT', body, { forceRefresh: true });
    return { ...u, avatar_full_url: fullUrl(u.avatar_url) };
  },
  seedDemo: () => request('/api/me/seed-demo', 'POST'),
  listGarments: (params = {}) => {
    const qs = Object.keys(params)
      .filter((k) => params[k] !== undefined && params[k] !== null && params[k] !== '')
      .map((k) => `${encodeURIComponent(k)}=${encodeURIComponent(params[k])}`)
      .join('&');
    return request(`/api/garments${qs ? '?' + qs : ''}`).then((r) => ({
      items: (r.items || []).map(hydrateGarment),
    }));
  },
  getGarment: (id) => request(`/api/garments/${id}`, 'GET', {}, { include3D: true }).then(hydrateGarment),
  uploadGarment,
  uploadBackPhoto,
  wearGarment: (id) => request(`/api/garments/${id}/wear`, 'POST', {}, { include3D: true }).then(hydrateGarment),
  startUpgrade3D: (id, engine = 'auto') =>
    request(`/api/garments/${id}/upgrade-3d?engine=${encodeURIComponent(engine)}&async_mode=true`, 'POST'),
  get3DStatus: (id) =>
    request(`/api/garments/${id}/3d-status`, 'GET', {}, { include3D: true, forceRefresh: true }).then((r) => ({
      ...r,
      garment: hydrateGarment(r.garment),
    })),
  toggleFavorite: (id, is_favorite) =>
    request(`/api/garments/${id}`, 'PUT', { is_favorite }, { include3D: true }).then(hydrateGarment),
  updateGarment: (id, payload) =>
    request(`/api/garments/${id}`, 'PUT', payload, { include3D: true }).then(hydrateGarment),
  deleteGarment: (id) => request(`/api/garments/${id}`, 'DELETE'),
  listOutfits: () =>
    request('/api/outfits').then((r) => ({
      items: (r.items || []).map(hydrateOutfit),
    })),
  createOutfit: (payload) => request('/api/outfits', 'POST', payload).then(hydrateOutfit),
  deleteOutfit: (id) => request(`/api/outfits/${id}`, 'DELETE'),
  randomOutfit: () =>
    request('/api/outfits/random', 'POST').then((r) => ({
      ...r,
      items: (r.items || []).map((it) => ({
        ...it,
        garment: hydrateGarment(it.garment),
      })),
    })),
  listWearLogs: () =>
    request('/api/wear-logs').then((r) => ({
      items: (r.items || []).map((l) => ({
        ...l,
        outfit: l.outfit ? hydrateOutfit(l.outfit) : null,
      })),
    })),
  saveWearLog: (payload) => request('/api/wear-logs', 'POST', payload),
  startTryOn: async ({
    modelType = 'male',
    pose = 'apose',
    garmentIds = [],
    personTempPath = '',
    bgScene = 'studio',
    bgTempPath = '',
    steps = 24,
  } = {}) => {
    const body = { model_type: modelType, pose, garment_ids: garmentIds, bg_scene: bgScene || 'studio', steps };
    const hasBothImgs = modelType === 'custom' && personTempPath && bgScene === 'custom_bg' && bgTempPath;
    if (modelType === 'custom') {
      if (!personTempPath) {
        throw new Error('请先点击「+自传照」选择一张全身或半身自拍');
      }
      if (fs) {
        body.person_base64 = await readSafeBase64ForCloud(personTempPath, hasBothImgs ? 360000 : 560000);
      }
    }
    if (bgScene === 'custom_bg' && bgTempPath && fs) {
      body.bg_base64 = await readSafeBase64ForCloud(bgTempPath, hasBothImgs ? 360000 : 520000);
    }
    const r = await request('/api/try-on', 'POST', body);
    return {
      ...r,
      tryon_full_url: r && r.tryon_url ? fullUrl(r.tryon_url) : '',
    };
  },
  getTryOnStatus: (jobId) =>
    request(`/api/try-on/${encodeURIComponent(jobId)}`).then((r) => ({
      ...r,
      tryon_full_url: r && r.tryon_url ? fullUrl(r.tryon_url) : '',
    })),
  startBakeWear: (garmentId, modelType = 'male', force = false) =>
    request(`/api/garments/${garmentId}/bake-wear?model_type=${encodeURIComponent(modelType)}&force=${force ? 'true' : 'false'}`, 'POST').then((r) => ({
      ...r,
      wear_layer_full_url: r && r.wear_layer_url ? fullUrl(r.wear_layer_url) : '',
    })),
  getBakeWearStatus: (jobId) =>
    request(`/api/bake-wear/${encodeURIComponent(jobId)}`).then((r) => ({
      ...r,
      wear_layer_full_url: r && r.wear_layer_url ? fullUrl(r.wear_layer_url) : '',
    })),
  startIronGarment: (id) => request(`/api/garments/${id}/iron`, 'POST'),
  getIronStatus: (jobId) =>
    request(`/api/iron/${encodeURIComponent(jobId)}`, 'GET', {}, { include3D: true, forceRefresh: true }).then((r) => ({
      ...r,
      garment: r && r.garment ? hydrateGarment(r.garment) : null,
    })),
  listAiProviders: () => request('/api/admin/ai-providers', 'GET'),
  createAiProvider: (payload) => request('/api/admin/ai-providers', 'POST', payload),
  updateAiProvider: (id, payload) => request(`/api/admin/ai-providers/${id}`, 'PUT', payload),
  activateAiProvider: (id) => request(`/api/admin/ai-providers/${id}/activate`, 'POST'),
  deleteAiProvider: (id) => request(`/api/admin/ai-providers/${id}`, 'DELETE'),
  probeAiModels: (api_base, api_key, provider_id = null) =>
    request('/api/admin/ai-providers/probe', 'POST', {
      api_base,
      api_key: api_key || '',
      provider_id: provider_id || null,
    }),
};
