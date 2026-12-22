const https = require('https');
const cloud = require('wx-server-sdk');

cloud.init({ env: cloud.DYNAMIC_CURRENT_ENV });

const UPSTREAM_HOST = (process.env.UPSTREAM_HOST || '').trim();
const UPSTREAM_IP = (process.env.UPSTREAM_IP || UPSTREAM_HOST).trim();
const UPSTREAM_PREFIX = (process.env.UPSTREAM_PREFIX || '/wardrobe').replace(/\/+$/, '');
const PROXY_SECRET = (process.env.WARDROBE_PROXY_SECRET || '').trim();

const keepAliveAgent = new https.Agent({
  keepAlive: true,
  maxSockets: 8,
  servername: UPSTREAM_HOST,
});

function httpRequest(relPath, { method = 'GET', headers = {}, body = null, timeout = 2600 } = {}) {
  return new Promise((resolve, reject) => {
    const reqPath = `${UPSTREAM_PREFIX}${relPath.startsWith('/') ? '' : '/'}${relPath}`;
    const req = https.request(
      {
        host: UPSTREAM_IP,
        port: 443,
        servername: UPSTREAM_HOST,
        path: reqPath,
        method,
        headers: { Host: UPSTREAM_HOST, ...headers },
        agent: keepAliveAgent,
        timeout,
      },
      (res) => {
        const chunks = [];
        res.on('data', (c) => chunks.push(c));
        res.on('end', () => {
          resolve({ statusCode: res.statusCode || 500, headers: res.headers, buffer: Buffer.concat(chunks) });
        });
      }
    );
    req.on('timeout', () => req.destroy(new Error('Upstream timeout')));
    req.on('error', reject);
    if (body) req.write(body);
    req.end();
  });
}

function isSafePath(relPath, allowedPrefixes) {
  if (typeof relPath !== 'string' || !relPath) return false;
  if (relPath.includes('..') || relPath.includes('\\') || relPath.includes('://') || /[\r\n\0]/.test(relPath)) {
    return false;
  }
  return allowedPrefixes.some((p) => relPath.startsWith(p));
}

function buildMultipart(fields = {}, fileField = 'file', filename = 'upload.jpg', fileBuffer) {
  const boundary = '----WardrobeProxyBoundary' + Date.now().toString(16) + Math.random().toString(16).slice(2);
  const safeFilename = String(filename || 'upload.jpg').replace(/["\r\n\\/]/g, '_');
  const parts = [];
  for (const [k, v] of Object.entries(fields)) {
    if (v === undefined || v === null) continue;
    const safeKey = String(k).replace(/["\r\n]/g, '_');
    parts.push(
      Buffer.from(
        `--${boundary}\r\nContent-Disposition: form-data; name="${safeKey}"\r\n\r\n${String(v)}\r\n`,
        'utf8'
      )
    );
  }
  const ext = (safeFilename.split('.').pop() || 'jpg').toLowerCase();
  const mime = ext === 'png' ? 'image/png' : ext === 'webp' ? 'image/webp' : 'image/jpeg';
  parts.push(
    Buffer.from(
      `--${boundary}\r\nContent-Disposition: form-data; name="${fileField}"; filename="${safeFilename}"\r\nContent-Type: ${mime}\r\n\r\n`,
      'utf8'
    )
  );
  parts.push(fileBuffer);
  parts.push(Buffer.from(`\r\n--${boundary}--\r\n`, 'utf8'));
  return {
    contentType: `multipart/form-data; boundary=${boundary}`,
    body: Buffer.concat(parts),
  };
}

function getAuthHeaders() {
  const wxContext = cloud.getWXContext() || {};
  const openid = wxContext.OPENID || '';
  const headers = {
    'X-Wardrobe-Proxy-Secret': PROXY_SECRET,
  };
  if (openid) {
    headers['X-WeChat-OpenID'] = openid;
  }
  return headers;
}

exports.main = async (event) => {
  const action = event.action || 'request';
  const authHeaders = getAuthHeaders();

  try {
    // 1. 拉取静态文件（PNG 抠图 / GLB 3D 模型 / 头像），支持分片避开 1MB 返回体限制
    if (action === 'fetchFile') {
      const relPath = event.path || '';
      if (!isSafePath(relPath, ['/uploads/'])) {
        return { ok: false, statusCode: 400, detail: '非法资源路径' };
      }
      const offset = Number(event.offset || 0);
      const maxChunk = Math.min(Number(event.chunkSize || 620000), 650000);
      const resp = await httpRequest(relPath, { method: 'GET', timeout: 2600 });
      if (resp.statusCode < 200 || resp.statusCode >= 300) {
        return { ok: false, statusCode: resp.statusCode, detail: '资源获取失败' };
      }
      const total = resp.buffer.length;
      const slice = resp.buffer.subarray(offset, offset + maxChunk);
      return {
        ok: true,
        total,
        offset,
        nextOffset: offset + slice.length,
        done: offset + slice.length >= total,
        base64: slice.toString('base64'),
      };
    }

    // 2. 异步提交图片上传（自动携带微信 OPENID 隔离到当前用户）
    if (action === 'uploadAsync') {
      const targetPath = event.path || '/api/garments/upload-async';
      if (!isSafePath(targetPath, ['/api/'])) {
        return { ok: false, statusCode: 400, detail: '非法上传路径' };
      }
      const fileBase64 = event.fileBase64 || '';
      const formData = event.formData || {};
      const filename = event.filename || 'garment.jpg';
      if (!fileBase64) {
        return { ok: false, statusCode: 400, detail: '缺少图片数据' };
      }
      const fileBuffer = Buffer.from(fileBase64, 'base64');
      const mp = buildMultipart(formData, 'file', filename, fileBuffer);
      const resp = await httpRequest(targetPath, {
        method: 'POST',
        headers: {
          ...authHeaders,
          'Content-Type': mp.contentType,
          'Content-Length': mp.body.length,
        },
        body: mp.body,
        timeout: 2600,
      });
      let parsed = {};
      try {
        parsed = JSON.parse(resp.buffer.toString('utf8'));
      } catch (e) {
        parsed = { detail: resp.buffer.toString('utf8').slice(0, 200) };
      }
      if (resp.statusCode < 200 || resp.statusCode >= 300) {
        return { ok: false, statusCode: resp.statusCode, detail: parsed.detail || '提交上传失败' };
      }
      return { ok: true, statusCode: resp.statusCode, data: parsed };
    }

    // 3. 常规 JSON REST API 代理（自动携带微信 OPENID 实现多用户隔离）
    const reqPath = event.path || '/api/meta';
    if (!isSafePath(reqPath, ['/api/'])) {
      return { ok: false, statusCode: 400, detail: '非法接口路径' };
    }
    const method = (event.method || 'GET').toUpperCase();
    const payload = event.data;

    const headers = {
      Accept: 'application/json',
      ...authHeaders,
    };
    let body = null;
    if (method !== 'GET' && method !== 'HEAD' && payload !== undefined && payload !== null) {
      const str = JSON.stringify(payload);
      body = Buffer.from(str, 'utf8');
      headers['Content-Type'] = 'application/json';
      headers['Content-Length'] = body.length;
    }

    const resp = await httpRequest(reqPath, { method, headers, body, timeout: 2600 });
    let parsed = {};
    try {
      parsed = JSON.parse(resp.buffer.toString('utf8'));
    } catch (e) {
      parsed = { raw: resp.buffer.toString('utf8').slice(0, 300) };
    }

    if (resp.statusCode < 200 || resp.statusCode >= 300) {
      return { ok: false, statusCode: resp.statusCode, detail: parsed.detail || `请求失败(${resp.statusCode})` };
    }
    return { ok: true, statusCode: resp.statusCode, data: parsed };
  } catch (err) {
    console.error('wardrobeProxy error:', err);
    return { ok: false, statusCode: 500, detail: err.message || '云函数代理异常' };
  }
};
