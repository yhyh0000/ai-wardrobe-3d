# 3D 智能电子衣柜（微信小程序 + Python FastAPI）

<p>
  <a href="https://yhyh0000.github.io/ai-wardrobe-3d/"><img src="https://img.shields.io/badge/Live%20Demo-GitHub%20Pages-111318?style=flat-square" alt="Live Demo" /></a>
  <img src="https://img.shields.io/badge/Backend-FastAPI%20%2B%20SQLite-009688?style=flat-square" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Frontend-WeChat%20MiniProgram-07c160?style=flat-square" alt="WeChat Mini Program" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue?style=flat-square" alt="MIT License" /></a>
</p>

一套开箱即用的轻量级 **3D 智能电子衣柜**：内置 SQLite 零外部数据库依赖，支持 **拍照自动抠图 → 1 秒生成真 3D `.glb` 模型 → 360° 拖拽预览 → 自由穿搭工作台 → AI 虚拟试衣 → OOTD 穿衣日历**。

> 首次注册/登录的第一个用户自动成为衣柜主人，可在小程序「我的 → AI 接口管理」中配置自己的生图/试衣接口；其余配置均可零代码开箱体验。
>
> **在线 3D 体验（GitHub Pages 纯静态免部署）**：[https://yhyh0000.github.io/ai-wardrobe-3d/](https://yhyh0000.github.io/ai-wardrobe-3d/)

| 版本形态 | 适用场景 | 包含能力 |
| :--- | :--- | :--- |
| **在线演示版（GitHub Pages）** | 免部署直接体验界面与 3D 效果 | 3D 双开门动画、换肤衣柜、360° `.glb` 模型拖拽、穿搭台/穿搭集体验（内置示例数据） |
| **完整开源版（本地 / Docker）** | 个人长期使用或二次开发 | 拍照自动去背、AI 熨平、1 秒生成 `.glb` 3D 模型、AI 虚拟试衣、数据持久化 |

### 效果演示

<p align="center">
  <img src="docs/demo.gif" alt="小程序完整功能演示动图" width="320" />
</p>

![产品效果全景](docs/showcase.png)

---

## 一、核心功能

- **真 3D 衣物展示**：微信小程序原生 `xr-frame` 渲染 `.glb` 模型，支持 360° 拖拽旋转与裸眼视差切换。
- **拍照入库 & 自动去背**：上传衣物照片自动抠图、提取主色与季节标签；可选安装 `rembg` 升级深度学习级精细抠图。
- **自由穿搭工作台 & AI 试衣**：画布自由拖拽/缩放/旋转搭配，支持接入 OpenAI 兼容多图生图接口或本地 GPU 算力节点实现整套 AI 试衣。
- **穿搭合集 & OOTD 日历**：保存每日穿搭、记录穿着频次，自动清理未保存的临时试衣缓存。
- **开箱自带示例数据**：首次启动自动生成示例单品与穿搭，无需手动导库即可体验完整流程。

---

## 二、项目结构

```text
├── start_backend.bat              # Windows 双击一键启动后端（自动建环境+装依赖）
├── start.sh                       # macOS / Linux 一键启动脚本
├── deploy.sh                      # Linux 服务器 Docker 一键部署脚本
├── Dockerfile & docker-compose.yml# 容器化一键部署配置
├── .env.example                   # 后端环境变量模板
├── backend/                       # FastAPI + SQLite + 抠图 & 3D 模型生成引擎
│   ├── requirements.txt
│   └── app/
│       ├── main.py                # RESTful API 与定时存储垃圾回收
│       ├── config.py              # 路径、品类规范与可选 AI/3D 引擎配置
│       ├── database.py            # SQLite WAL 初始化
│       └── services/              # 抠图、GLB 构建、试衣、示例数据初始化
├── miniprogram/                   # 原生微信小程序（使用端）
│   ├── utils/config.example.js    # 小程序连接配置模板（复制为 config.js 使用）
│   ├── components/xr-garment/     # xr-frame 原生 3D 查看组件
│   ├── pages/                     # 衣柜/入库/穿搭台/穿搭集/详情/我的/AI配置
│   └── cloudfunctions/wardrobeProxy/ # （可选）微信云开发免备案代理云函数
├── demo-web/                      # GitHub Pages 纯静态 1:1 在线体验版
└── gpu_worker/                    # （可选）本地 N 卡 GPU 算力节点服务脚本
    └── server.py
```

---

## 三、3 分钟本地一键启动

### 1. 启动后端

- **Windows**：直接双击根目录的 [`start_backend.bat`](start_backend.bat)
- **macOS / Linux**：
  ```bash
  chmod +x start.sh && ./start.sh
  ```

脚本会自动完成：`复制 .env.example → .env` → `创建 Python 虚拟环境` → `安装依赖` → `启动服务`。  
启动后浏览器访问 `http://127.0.0.1:8000` 即可直接预览，接口文档位于 `http://127.0.0.1:8000/docs`。

### 2. 启动微信小程序端

1. 安装 [微信开发者工具](https://developers.weixin.qq.com/miniprogram/dev/devtools/download.html)，导入 `miniprogram/` 目录（测试可先选「测试号」）。
2. 复制 [`miniprogram/utils/config.example.js`](miniprogram/utils/config.example.js) 为 `miniprogram/utils/config.js`：
   ```js
   module.exports = {
     USE_CLOUD_PROXY: false,
     CLOUD_ENV_ID: '',
     BASE_URL: 'http://127.0.0.1:8000', // 手机真机调试请改为电脑局域网 IP
   };
   ```
3. 在微信开发者工具右上角 **「详情 → 本地设置」** 中勾选 **「不校验合法域名…」**，基础库版本选择 `>= 3.0.0`，即可在模拟器或扫码真机体验。

---

## 四、服务器一键部署（Docker）

在已安装 Docker 的 Linux 服务器上执行：

```bash
git clone https://github.com/yhyh0000/ai-wardrobe-3d.git
cd ai-wardrobe-3d
chmod +x deploy.sh && ./deploy.sh
```

或直接使用 Docker Compose：

```bash
cp .env.example .env
docker compose up -d --build
```

- 数据（SQLite 数据库与上传图片）自动持久化在 `./backend/data/` 目录，容器重建不丢失。
- 对外上线建议前置 Nginx / Caddy 配置 HTTPS 域名。

---

## 五、可选进阶配置

### 1. 开启 AI 试衣 / 云端高精度 3D 模型
编辑根目录 `.env` 后重启后端即可（也可由首位登录用户在小程序「我的 → AI 接口管理」在线配置生图接口）：
- **AI 多图试衣**：填写 `AI_TRYON_API_BASE`、`AI_TRYON_API_KEY`、`AI_TRYON_MODEL`（OpenAI 兼容接口）。
- **云端真 3D 建模**：填写 `TRIPO_API_KEY` 或腾讯云混元 `TENCENT_SECRET_ID` / `TENCENT_SECRET_KEY`。

### 2. 深度学习级高精度抠图
默认内置轻量抠图算法（纯色/简单背景秒抠）。如需应对复杂杂乱背景，安装 `rembg` 后重启即可自动切换：
```bash
pip install rembg onnxruntime
```

### 3. 微信云开发免备案代理（可选）
若正式上线需要通过微信云托管/云函数转发请求，可部署 `miniprogram/cloudfunctions/wardrobeProxy/`，并在云函数控制台设置环境变量：
- `UPSTREAM_HOST`：你的后端域名
- `UPSTREAM_IP`：源站 IP（可与域名相同）
- `UPSTREAM_PREFIX`：路径前缀（默认 `/wardrobe`，直接反代根路径可设 `/`）
- `WARDROBE_PROXY_SECRET`：与后端 `.env` 中一致的代理校验密钥

### 4. 本地 GPU 算力节点（可选）
无独立显卡可跳过此步。若有 NVIDIA 显卡，可在 `gpu_worker/` 独立配置 CatVTON / TripoSR / BiRefNet 环境并运行 `gpu_worker/server.py`，再在后端 `.env` 填入 `LOCAL_GPU_WORKER_URL` 即可自动优先调度本地算力。

---

## 六、硬件与运行配置要求

- **标准版（绝大多数用户）**：**2 核 CPU / 1~2 GB 内存即可流畅运行，无需独立显卡**（如需启用 `rembg` 深度学习抠图建议 4 GB 内存）。
- **本地 GPU 算力版（可选）**：仅在使用 `gpu_worker/` 本地跑 CatVTON / TripoSR 时需要 NVIDIA 独显（建议 8~16 GB 显存、16 GB+ 内存）。

---

## 七、常见问题（FAQ）

- **Q：真机扫码调试时提示请求失败 / 连不上本地后端？**  
  请确保手机与电脑在同一局域网，将 `miniprogram/utils/config.js` 中的 `BASE_URL` 改为电脑局域网 IP（如 `http://192.168.x.x:8000`），并在微信开发者工具勾选「不校验合法域名」。
- **Q：首次启动需要自己导入衣服吗？**  
  不需要，后端首次初始化会自动写入一套完整示范单品、`.glb` 3D 模型和 OOTD 穿搭，打开即可直接体验。
- **Q：没有 GPU 显卡能跑吗？**  
  可以。标准版自带轻量抠图和本地 3D 塑形引擎，纯 CPU 1~2 GB 内存即可流畅运行；AI 试衣接口也可直接填入外部兼容 API Key 使用。

---

## 八、参与贡献与社区维护

本项目会持续积极维护，非常欢迎大家一起把它打磨得更好：

- **遇到问题或有新点子**：欢迎直接提交 [Issue](https://github.com/yhyh0000/ai-wardrobe-3d/issues) 反馈 Bug 或提出功能建议。
- **参与代码贡献**：欢迎 **Fork 本仓库并提交 Pull Request（PR）**，包括但不限于：
  - 新增 DIY 衣柜皮肤、柜门/衣架/贴纸素材
  - 适配更多 AI 试衣、去背抠图或云端 3D 生成引擎
  - 优化小程序端或 Web 端交互体验、性能与文档
- 提交 PR 前请确认未包含个人密钥、`config.js` 或 `backend/data/` 等隐私文件。

---

## 九、开源协议

本项目基于 [MIT License](LICENSE) 开源。
