<div align="center">

<img src="app-icon.png" alt="SUHM Logo" width="84" />

# SUHM · 3D 智能电子衣柜

**微信小程序 + Python FastAPI 的轻量级 3D 数字衣帽间**

[![Live Demo](https://img.shields.io/badge/Live%20Demo-GitHub%20Pages-111318?style=flat-square)](https://yhyh0000.github.io/ai-wardrobe-3d/)
[![Backend](https://img.shields.io/badge/Backend-FastAPI%20%2B%20SQLite-009688?style=flat-square)](#-快速启动3-分钟本地运行)
[![MiniProgram](https://img.shields.io/badge/Frontend-WeChat%20MiniProgram-07c160?style=flat-square)](#2-启动微信小程序端)
[![License](https://img.shields.io/badge/License-MIT-blue?style=flat-square)](LICENSE)

[在线 3D 体验](https://yhyh0000.github.io/ai-wardrobe-3d/) · [效果演示](#-效果演示) · [核心功能](#-核心功能) · [本地启动](#-快速启动3-分钟本地运行) · [Docker 部署](#-docker-一键部署) · [常见问题](#-常见问题faq) · [参与贡献](#-参与贡献与社区维护)

</div>

---

> [!TIP]
> **免部署在线 3D 预览**：[https://yhyh0000.github.io/ai-wardrobe-3d/](https://yhyh0000.github.io/ai-wardrobe-3d/)  
> 网页版内置示范数据，仅展示大概功能与界面交互；部署开源后端后搭配**微信小程序端**可获得完整的 **AI 试衣、拍照自动抠图、1 秒生成 3D `.glb` 模型** 等原生体验。

---

## 🎬 效果演示

<div align="center">
  <img src="docs/demo.gif" alt="SUHM 3D 智能电子衣柜完整功能演示" width="320" />
  <br />
  <sub>3D 双开门入柜动画 → 衣柜/货架浏览 → 360° 真 3D 旋转 → 穿搭台 → OOTD 穿搭集</sub>
</div>

<details>
<summary>🖼️ 点击展开完整产品功能全景图</summary>
<br />

![SUHM 产品效果全景](docs/showcase.png)

</details>

---

## ✨ 在线体验版 vs 完整开源版

| 版本形态 | 适用场景 | 核心能力 |
| :--- | :--- | :--- |
| **在线演示版（GitHub Pages）** | 零配置直接体验界面与 3D 效果 | 3D 双开门动画、换肤衣柜、360° `.glb` 模型拖拽、穿搭台与 OOTD 预览 |
| **完整开源版（本地 / Docker）** | 个人长期使用或二次开发 | 拍照自动去背、AI 熨平、1 秒生成 `.glb` 3D 模型、AI 虚拟试衣、SQLite 持久化 |

> 首次注册/登录的第一个用户自动成为衣柜主人，可在小程序 **「我的 → AI 接口管理」** 中配置自己的生图/试衣接口；其余配置均可零代码开箱体验。

---

## 🧩 核心功能

| 模块 | 能力说明 |
| :--- | :--- |
| 🧊 **真 3D 衣物展示** | 微信小程序原生 `xr-frame` 渲染 `.glb` 模型，支持 360° 拖拽旋转与裸眼视差切换 |
| ✂️ **拍照入库 & 自动去背** | 上传衣物自动抠图、提取主色与季节标签；可选安装 `rembg` 升级深度学习级精细抠图 |
| 👗 **自由穿搭台 & AI 试衣** | 画布自由拖拽搭配，支持接入 OpenAI 兼容多图生图接口或本地 GPU 节点实现 AI 试衣 |
| 📅 **穿搭合集 & OOTD 日历** | 保存每日穿搭、记录穿着频次，自动清理未保存的临时试衣缓存 |
| 🎁 **开箱自带示例数据** | 首次启动自动写入示范单品、`.glb` 模型与 OOTD 穿搭，无需手动导库 |

---

## 💡 为什么单品用 3D，试穿却用 AI 生图？

很多朋友会好奇：**既然单品已经能 360° 转 3D 模型了，为什么试穿台不直接把 3D 衣服套到 3D 模特身上，而是用生图模型？**

- **为什么暂不用 3D 模特直接穿衣**：单件衣服做 `.glb` 旋转展示很轻很快；但不同衣服的版型、宽松度、垂坠感差异很大，直接往 3D 人台上硬套很容易出现**穿模、僵硬、像纸片贴图**的问题，而真实的布料物理模拟又太吃手机端和服务器算力。
- **鞋子是怎么做 3D 和上脚的**：本地标准版内置了专门的 **成对鞋履引擎（`local-shoe-pair`）**，拍一张鞋图就能自动左右镜像成一双贴地 3D `.glb` 模型（如需更精细的鞋底与全立体结构，可开启混元 3D / Tripo 等云端 3D 建模）；而在穿搭台试穿时，因为站姿/蹲姿脚踝角度和地面透视不同，硬套 3D 鞋容易浮空或穿模，所以同样交由 AI 生图来自然贴合脚型与地面阴影。
- **为什么改用 AI 生图模型做试穿**：用多图生图模型把衣服、鞋子、模特姿势和场景融在一起，光影、褶皱和整体上身氛围自然得多，而且普通 **2 核 1~2G 的低配服务器** 就能直接调接口跑起来，门槛低、出图效果更好。
- **后期还会考虑做 3D 模特实时换装吗**：**会的。** 目前先把「单品真 3D 展示 + AI 生图试衣」这套轻量稳妥的方案打磨好；后续会持续跟进轻量化 3D 服装拟合、绑定与端侧渲染技术，等条件成熟后会考虑逐步加入 **3D 模特实时换装**，也欢迎社区朋友一起提交思路和 PR！

---

## 🙋 为什么不直接开放现成的微信小程序让大家用，而选择开源？

- **微信认证与上架合规成本**：微信小程序正式上架需要域名 ICP 备案、微信认证年费以及内容合规审核（涉及用户传图与 AI 生图的内容，个人主体小程序很难直接过审）。
- **服务器与 AI 算力费用**：后端抠图、文件存储尤其是 **AI 虚拟试衣生图**，每一次调用都会持续消耗服务器带宽和 API Token / GPU 算力，个人作者很难长期免费承担所有人的试穿账单。
- **自己部署更划算、更隐私**：把完整前后端、Docker 部署脚本和纯静态网页预览全部开源出来，你只需要 **3 分钟** 就能跑在自己电脑或低配云服务器上——**数据 100% 留在自己手里，AI 接口用自己的 Key 按需消耗，可控又安全。**

---

## 🚀 快速启动（3 分钟本地运行）

### 1. 启动后端（FastAPI + SQLite）

- **Windows**：直接双击根目录的 [`start_backend.bat`](start_backend.bat)
- **macOS / Linux**：
  ```bash
  chmod +x start.sh && ./start.sh
  ```

> 脚本会自动完成：`复制 .env.example → .env` → `创建 Python 虚拟环境` → `安装依赖` → `启动服务`。  
> 启动后浏览器访问 `http://127.0.0.1:8000` 即可预览，接口文档位于 `http://127.0.0.1:8000/docs`。

### 2. 启动微信小程序端

1. 安装 [微信开发者工具](https://developers.weixin.qq.com/miniprogram/dev/devtools/download.html)，导入 [`miniprogram/`](miniprogram/) 目录（测试可先选「测试号」）。
2. 复制 [`miniprogram/utils/config.example.js`](miniprogram/utils/config.example.js) 为 `miniprogram/utils/config.js`：
   ```js
   module.exports = {
     USE_CLOUD_PROXY: false,
     CLOUD_ENV_ID: '',
     BASE_URL: 'http://127.0.0.1:8000', // 手机真机调试请改为电脑局域网 IP
   };
   ```
3. 在微信开发者工具右上角 **「详情 → 本地设置」** 勾选 **「不校验合法域名…」**，基础库版本选择 `>= 3.0.0`，即可在模拟器或扫码真机体验。

---

## 🐳 Docker 一键部署

在已安装 Docker 的 Linux 服务器上执行：

```bash
git clone https://github.com/yhyh0000/ai-wardrobe-3d.git
cd ai-wardrobe-3d
chmod +x deploy.sh && ./deploy.sh
```

或使用 Docker Compose：

```bash
cp .env.example .env
docker compose up -d --build
```

- 数据（SQLite 数据库与上传图片）自动持久化在 `./backend/data/` 目录，容器重建不丢失。
- 对外上线建议前置 Nginx / Caddy 配置 HTTPS 域名。

---

## 📁 项目结构

```text
├── start_backend.bat                 # Windows 双击一键启动后端
├── start.sh                          # macOS / Linux 一键启动脚本
├── deploy.sh                         # Linux 服务器 Docker 一键部署脚本
├── Dockerfile & docker-compose.yml   # 容器化部署配置
├── .env.example                      # 后端环境变量模板
├── backend/                          # FastAPI + SQLite + 抠图 & 3D 模型生成引擎
│   ├── requirements.txt
│   └── app/
│       ├── main.py                   # RESTful API 与定时存储垃圾回收
│       ├── config.py                 # 路径、品类规范与 AI/3D 引擎配置
│       ├── database.py               # SQLite WAL 初始化
│       └── services/                 # 抠图、GLB 构建、试衣、示例数据初始化
├── miniprogram/                      # 原生微信小程序（使用端）
│   ├── utils/config.example.js       # 连接配置模板（复制为 config.js）
│   ├── components/xr-garment/        # xr-frame 原生 3D 查看组件
│   ├── pages/                        # 衣柜/入库/穿搭台/穿搭集/详情/我的/AI配置
│   └── cloudfunctions/wardrobeProxy/ # （可选）微信云开发免备案代理云函数
├── demo-web/                         # GitHub Pages 纯静态在线演示版
└── gpu_worker/                       # （可选）本地 N 卡 GPU 算力节点服务脚本
```

---

## ⚙️ 可选进阶配置

<details>
<summary>1. 开启 AI 试衣 / 云端高精度 3D 模型</summary>

编辑根目录 `.env` 后重启后端即可（也可由首位登录用户在小程序「我的 → AI 接口管理」在线配置）：
- **AI 多图试衣**：填写 `AI_TRYON_API_BASE`、`AI_TRYON_API_KEY`、`AI_TRYON_MODEL`（OpenAI 兼容接口）
- **云端真 3D 建模**：填写 `TRIPO_API_KEY` 或腾讯云混元 `TENCENT_SECRET_ID` / `TENCENT_SECRET_KEY`

</details>

<details>
<summary>2. 深度学习级高精度抠图（rembg）</summary>

默认内置轻量抠图算法（纯色/简单背景秒抠）。如需应对复杂杂乱背景，安装 `rembg` 后重启即可自动切换：
```bash
pip install rembg onnxruntime
```

</details>

<details>
<summary>3. 微信云开发免备案代理（wardrobeProxy）</summary>

若正式上线需要通过微信云托管/云函数转发请求，可部署 `miniprogram/cloudfunctions/wardrobeProxy/`，并在云函数控制台设置环境变量：
- `UPSTREAM_HOST`：你的后端域名
- `UPSTREAM_IP`：源站 IP（可与域名相同）
- `UPSTREAM_PREFIX`：路径前缀（默认 `/wardrobe`，直接反代根路径可设 `/`）
- `WARDROBE_PROXY_SECRET`：与后端 `.env` 中一致的代理校验密钥

</details>

<details>
<summary>4. 本地 NVIDIA GPU 算力节点（gpu_worker）</summary>

无独立显卡可跳过此步。若有 NVIDIA 显卡，可在 `gpu_worker/` 独立配置 CatVTON / TripoSR / BiRefNet 环境并运行 `gpu_worker/server.py`，再在后端 `.env` 填入 `LOCAL_GPU_WORKER_URL` 即可优先调度本地算力。

</details>

---

## 💻 硬件与运行要求

- **标准版（绝大多数用户）**：**2 核 CPU / 1~2 GB 内存即可流畅运行，无需独立显卡**（如需启用 `rembg` 深度学习抠图建议 4 GB 内存）。
- **本地 GPU 算力版（可选）**：仅在使用 `gpu_worker/` 本地跑 CatVTON / TripoSR 时需要 NVIDIA 独显（建议 8~16 GB 显存、16 GB+ 内存）。

---

## ❓ 常见问题（FAQ）

- **Q：真机扫码调试时提示请求失败 / 连不上本地后端？**  
  请确保手机与电脑在同一局域网，将 `miniprogram/utils/config.js` 中的 `BASE_URL` 改为电脑局域网 IP（如 `http://192.168.x.x:8000`），并在微信开发者工具勾选「不校验合法域名」。
- **Q：首次启动需要自己导入衣服吗？**  
  不需要，后端首次初始化会自动写入一套完整示范单品、`.glb` 3D 模型和 OOTD 穿搭，打开即可直接体验。
- **Q：没有 GPU 显卡能跑吗？**  
  可以。标准版自带轻量抠图和本地 3D 塑形引擎，纯 CPU 1~2 GB 内存即可流畅运行；AI 试衣接口也可直接填入外部兼容 API Key 使用。

---

## 🤝 参与贡献与社区维护

本项目会持续积极维护，非常欢迎大家一起把它打磨得更好：

- **遇到问题或有新点子**：欢迎直接提交 [Issue](https://github.com/yhyh0000/ai-wardrobe-3d/issues) 反馈 Bug 或提出功能建议。
- **参与代码贡献**：欢迎 **Fork 本仓库并提交 Pull Request（PR）**，包括但不限于：
  - 新增 DIY 衣柜皮肤、柜门/衣架/贴纸素材
  - 适配更多 AI 试衣、去背抠图或云端 3D 生成引擎
  - 优化小程序端或 Web 端交互体验、性能与文档
- 提交 PR 前请确认未包含个人密钥、`config.js` 或 `backend/data/` 等隐私文件。

---

## 📄 开源协议

本项目基于 [MIT License](LICENSE) 开源。
