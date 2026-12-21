// 后端连接配置示例：
// 1. 复制本文件为 config.js（同一目录下：miniprogram/utils/config.js）
// 2. 本地开发联调：保持 USE_CLOUD_PROXY: false，把 BASE_URL 改成你电脑的局域网 IP 或 http://127.0.0.1:8000
// 3. 正式上线（或启用微信云开发免备案代理）：将 USE_CLOUD_PROXY 设为 true，并填写你的 CLOUD_ENV_ID
module.exports = {
  USE_CLOUD_PROXY: false,
  CLOUD_ENV_ID: '',
  BASE_URL: 'http://127.0.0.1:8000',
};
