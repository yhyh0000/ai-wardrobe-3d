<div align="center">

<img src="app-icon.png" alt="SUHM Logo" width="82" />

# SUHM · 3D 智能电子衣柜

**微信小程序 + Python FastAPI 的轻量级 3D 数字衣帽间**

[![Live Demo](https://img.shields.io/badge/Live%20Demo-GitHub%20Pages-111318?style=flat-square)](https://yhyh0000.github.io/ai-wardrobe-3d/)
[![Backend](https://img.shields.io/badge/Backend-FastAPI%20%2B%20SQLite-009688?style=flat-square)](#-快速上手3-分钟运行)
[![MiniProgram](https://img.shields.io/badge/Frontend-WeChat%20MiniProgram-07c160?style=flat-square)](#2-启动微信小程序端)
[![License](https://img.shields.io/badge/License-PolyForm%20Noncommercial%201.0.0-orange?style=flat-square)](LICENSE)

[在线 3D 体验](https://yhyh0000.github.io/ai-wardrobe-3d/) · [效果演示](#-效果演示) · [核心功能](#-核心功能) · [快速上手](#-快速上手3-分钟运行) · [Agent 部署指南](AGENTS.md) · [设计思路与答疑](#-设计思路与常见答疑) · [项目结构](#-项目结构) · [参与贡献](#-参与贡献与社区维护)

</div>

---

> [!TIP]
> **免部署在线 3D 预览**：[https://yhyh0000.github.io/ai-wardrobe-3d/](https://yhyh0000.github.io/ai-wardrobe-3d/)  
> 网页版内置示范数据，仅展示大概功能与界面交互；部署开源后端后搭配**微信小程序端**，才能完整体验 **AI 试衣、拍照自动抠图、1 秒生成 3D `.glb` 模型** 等全部能力。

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

## 🧩 核心功能

| 模块 | 能力说明 |
| :--- | :--- |
| 🧊 **真 3D 衣物展示** | 小程序原生 `xr-frame` 渲染 `.glb` 模型，支持 360° 拖拽旋转与裸眼视差；鞋子内置 `local-shoe-pair` 成对贴地塑形 |
| ✂️ **拍照入库 & 自动去背** | 上传衣物自动抠图、提取主色与季节标签；可选安装 `rembg` 升级深度学习级精细抠图 |
| 👗 **自由穿搭台 & AI 试衣** | 画布自由拖拽搭配，支持接入 OpenAI 兼容多图生图接口或本地 GPU 节点实现 AI 试衣 |
| 📅 **穿搭合集 & OOTD 日历** | 保存每日穿搭、记录穿着频次，自动清理未保存的临时试衣缓存 |
| 🎁 **开箱自带示例数据** | 首次启动自动写入示范单品、`.glb` 模型与 OOTD 穿搭，无需手动导库即可上手 |

### 在线演示版 vs 完整开源版

| 版本形态 | 适用场景 | 包含能力 |
| :--- | :--- | :--- |
| **在线演示版（GitHub Pages）** | 免部署直接看界面与 3D 效果 | 3D 双开门动画、换肤衣柜、360° `.glb` 模型拖拽、穿搭台与 OOTD 预览 |
| **完整开源版（本地 / Docker）** | 个人长期使用或二次开发 | 拍照自动去背、AI 熨平、1 秒生成 `.glb` 3D 模型、AI 虚拟试衣、SQLite 持久化 |

> 首次注册/登录的第一个用户自动成为衣柜主人，可在小程序 **「我的 → AI 接口管理」** 中配置自己的生图/试衣接口；其余配置均可零代码开箱体验。

---

## 🚀 快速上手（3 分钟运行）

> **硬件要求**：标准版仅需 **2 核 CPU / 1~2 GB 内存**（无需独显，开启 `rembg` 建议 4 GB 内存）；仅使用 `gpu_worker/` 本地跑重型模型时才需 NVIDIA 独显（8~16 GB 显存）。

### 0. 让 AI Coding Agent 帮你自动安装（推荐）

如果你正在使用 **Antigravity / Cursor / Claude Code / Codex** 等 AI 编程工具，可以直接把下面这段话发给它（哪怕当前还没拉代码）：

```text
请帮我拉取仓库 https://github.com/yhyh0000/ai-wardrobe-3d.git ，读取根目录的 AGENTS.md，按里面的步骤自动安装依赖、启动后端服务、做完接口自检，并生成小程序配置文件。
```

Agent 会按 [`AGENTS.md`](AGENTS.md) 中的标准命令和自检清单自动完成部署与验证。

### 1. 手动启动后端（FastAPI + SQLite）

- **Windows**：直接双击根目录的 [`start_backend.bat`](start_backend.bat)
- **macOS / Linux**：
  ```bash
  chmod +x start.sh && ./start.sh
  ```

脚本会自动完成：`复制 .env.example → .env` → `创建 Python 虚拟环境` → `安装依赖` → `启动服务`。  
启动后访问 `http://127.0.0.1:8000` 即可预览，接口文档位于 `http://127.0.0.1:8000/docs`。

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
3. 在开发者工具右上角 **「详情 → 本地设置」** 勾选 **「不校验合法域名…」**，基础库版本选择 `>= 3.0.0`，即可在模拟器或扫码真机体验。

### 3. Docker 一键部署（服务器）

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

- 数据（SQLite 与上传图片）自动持久化在 `./backend/data/`，容器重建不丢失；对外上线建议前置 Nginx / Caddy 配置 HTTPS。

---

## 💡 设计思路与常见答疑

### 1. 为什么单品和鞋子用 3D，试穿却用 AI 生图？
- **为什么暂不用 3D 模特直接穿衣**：单件衣服做 `.glb` 旋转展示很轻很快；但不同衣服版型、宽松度、垂坠感差异很大，直接往 3D 人台上硬套很容易**穿模、僵硬、像纸片贴图**，而真实布料物理模拟又太吃手机和服务器算力。
- **鞋子是怎么做 3D 和上脚的**：本地标准版内置 **成对鞋履引擎（`local-shoe-pair`）**，拍一张鞋图就能自动左右镜像成一双贴地 3D `.glb` 模型（如需更精细的鞋底与全立体结构，可开启混元 3D / Tripo 等云端 3D 建模）；试穿时因不同姿势下脚踝角度与地面透视不同，硬套 3D 鞋容易浮空或穿模，因此同样由 AI 生图来自然贴合脚型与阴影。
- **为什么改用 AI 生图做试穿**：多图生图模型能把衣服、鞋子、模特姿势和场景自然融合，光影和褶皱真实得多，而且普通 **2 核 1~2G 低配服务器** 就能调接口跑起来，门槛低、效果好。
- **后期还会考虑做 3D 模特实时换装吗**：**会的。** 目前先把「单品真 3D + AI 生图试衣」打磨稳定；后续会持续跟进轻量化 3D 服装拟合与端侧渲染技术，条件成熟后考虑加入 **3D 模特实时换装**，欢迎社区朋友一起提交思路和 PR。

### 2. 为什么不直接开放现成的微信小程序让大家用，而选择开源？
- **微信认证与上架成本**：小程序正式上架需要域名 ICP 备案、微信认证年费以及合规审核（涉及用户传图与 AI 生图的内容，个人主体小程序很难直接过审）。
- **服务器与 AI 算力费用**：后端抠图、存储尤其是 **AI 虚拟试衣生图** 每次调用都在消耗带宽与 API Token / GPU 算力，个人作者难以长期免费承担所有人的试穿账单。
- **自己部署更划算也更隐私**：把完整前后端、一键脚本和纯静态预览全部开源出来，3 分钟就能跑在自己电脑或低配服务器上——**数据 100% 留在自己手里，AI 接口用自己的 Key 按需消耗，可控又安全。**

### 3. 其他常见问题
- **真机扫码连不上本地后端？** 确保手机与电脑在同一局域网，把 `miniprogram/utils/config.js` 的 `BASE_URL` 改为电脑局域网 IP（如 `http://192.168.x.x:8000`），并勾选「不校验合法域名」。
- **首次启动需要自己导入衣服吗？** 不需要，首次初始化会自动写入完整示范单品、`.glb` 模型和 OOTD 穿搭。
- **没有独立显卡能跑吗？** 可以。标准版纯 CPU 1~2 GB 内存即可运行；AI 试衣直接填外部兼容 API Key 即可。

---

## 📁 项目结构 & 进阶配置

```text
├── start_backend.bat                 # Windows 双击一键启动后端
├── start.sh                          # macOS / Linux 一键启动脚本
├── deploy.sh                         # Linux 服务器 Docker 一键部署脚本
├── Dockerfile & docker-compose.yml   # 容器化部署配置
├── .env.example                      # 后端环境变量模板
├── AGENTS.md                         # AI Coding Agent 自动部署与自检指南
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

<details>
<summary>⚙️ 可选进阶配置（AI 试衣 / 云端 3D / rembg 高精抠图 / 云开发代理 / 本地 GPU）</summary>

1. **开启 AI 试衣 / 云端高精度 3D 模型**：编辑根目录 `.env` 后重启后端（或由首位用户在小程序「我的 → AI 接口管理」配置）：
   - **AI 多图试衣**：填写 `AI_TRYON_API_BASE`、`AI_TRYON_API_KEY`、`AI_TRYON_MODEL`（OpenAI 兼容接口）
   - **云端真 3D 建模**：填写 `TRIPO_API_KEY` 或腾讯云混元 `TENCENT_SECRET_ID` / `TENCENT_SECRET_KEY`
2. **深度学习级高精度抠图（rembg）**：安装后重启后端即可自动切换：
   ```bash
   pip install rembg onnxruntime
   ```
3. **微信云开发免备案代理（wardrobeProxy）**：部署 `miniprogram/cloudfunctions/wardrobeProxy/`，在云函数控制台配置 `UPSTREAM_HOST`、`UPSTREAM_IP`、`UPSTREAM_PREFIX`、与 `.env` 一致的 `WARDROBE_PROXY_SECRET`。
4. **本地 NVIDIA GPU 算力节点（gpu_worker）**：在 `gpu_worker/` 配置 CatVTON / TripoSR / BiRefNet 并运行 `server.py`，在 `.env` 填入 `LOCAL_GPU_WORKER_URL` 即可优先调度。

</details>

---

## 🤝 参与贡献与社区维护

本项目会持续积极维护，非常欢迎大家一起把它打磨得更好：

- **遇到问题或有新点子**：欢迎直接提交 [Issue](https://github.com/yhyh0000/ai-wardrobe-3d/issues) 反馈 Bug 或提出功能建议。
- **参与代码贡献**：欢迎 **Fork 本仓库并提交 Pull Request（PR）**（如新增 DIY 衣柜皮肤素材、适配更多 AI 试衣/抠图/3D 引擎、优化前端交互等）。
- 提交 PR 前请确认未包含个人密钥、`config.js` 或 `backend/data/` 等隐私文件。

---

## 📄 开源协议与使用规范

本项目源码及原创视觉素材采用 **[PolyForm Noncommercial License 1.0.0](LICENSE)**（非商业用途协议）：

- ✅ **个人免费使用**：个人学习、研究、自己部署使用、二次开发与提交 PR **完全免费**。
- ❌ **严禁未经授权商用与倒卖**：未经作者书面授权，**禁止**将本项目（含前端、后端或美术/贴纸素材）用于任何商业盈利行为——包括但不限于**打包倒卖源码、捆绑付费教程售卖、运营付费/会员制小程序、接商业外包**等。
- 📩 **商业授权**：如有合法商业合作或定制授权需求，请通过 [GitHub Issues](https://github.com/yhyh0000/ai-wardrobe-3d/issues) 联系作者。
