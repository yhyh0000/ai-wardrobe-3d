# AGENTS.md — AI Coding Agent 部署与运行指南

> 本文档面向 AI Coding Agent（如 Antigravity / Claude Code / Codex / Cursor 等），提供在本仓库中**零歧义部署、启动、联调与自检**的标准步骤与约束。

---

## 1. 项目概览与关键路径

| 目录 / 文件 | 用途 |
| :--- | :--- |
| `backend/` | FastAPI + SQLite 后端（抠图、`.glb` 3D 模型生成、AI 试衣接口、示例数据初始化） |
| `miniprogram/` | 原生微信小程序端（使用 `xr-frame` 渲染 `.glb`） |
| `demo-web/` | GitHub Pages 纯静态在线演示版（无后端） |
| `gpu_worker/` | 可选：本地 NVIDIA GPU 算力节点 |
| `.env.example` | 后端环境变量模板（启动前复制为 `.env`） |
| `miniprogram/utils/config.example.js` | 小程序连接配置模板（联调前复制为 `miniprogram/utils/config.js`） |
| `start_backend.bat` / `start.sh` | Windows / Linux & macOS 本地一键启动脚本 |
| `deploy.sh` / `docker-compose.yml` | Docker 一键部署配置 |

---

## 2. 安全与仓库约束（Agent 必读）

1. **禁止提交隐私文件**：`miniprogram/utils/config.js`、`.env`、`backend/data/` 已在 `.gitignore` 中排除，切勿强制 `git add -f`。
2. **首次用户即管理员**：后端首次启动会通过 `backend/app/services/demo_seeder.py` 自动创建 SQLite 库与示例单品/穿搭；首个注册/登录的用户自动成为管理员。
3. **默认无外部依赖**：不配置任何 AI Key / GPU Worker 也可正常启动、抠图并生成 `.glb` 3D 模型。

---

## 3. 部署与启动步骤（三选一）

### 方案 A：Linux / macOS 本地一键运行
```bash
cp -n .env.example .env || true
chmod +x start.sh
./start.sh
```

### 方案 B：Windows (PowerShell) 本地运行
```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
if (!(Test-Path .venv)) { python -m venv .venv }
& .venv\Scripts\python.exe -m pip install -r backend\requirements.txt
Push-Location backend
& ..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
Pop-Location
```
*(也可直接双击运行根目录 `start_backend.bat`。)*

### 方案 C：Docker 一键部署（推荐服务器使用）
```bash
cp -n .env.example .env || true
docker compose up -d --build
```
- 容器端口映射：`8000:8000`
- 持久化卷：`./backend/data` -> `/app/backend/data`

---

## 4. 部署后自检（Verification）

后端启动后，Agent 应执行以下检查确认服务可用（HTTP 200 且返回 JSON）：

```bash
curl -s http://127.0.0.1:8000/health
curl -s http://127.0.0.1:8000/api/meta
curl -s http://127.0.0.1:8000/api/garments
```

PowerShell 等价检查：
```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod http://127.0.0.1:8000/api/meta
Invoke-RestMethod http://127.0.0.1:8000/api/garments
```

预期结果：
- `/health` 返回 `{"status":"ok", ...}`
- `/api/garments` 返回包含内置示范单品与 `model_3d_url`（`.glb`）的列表

---

## 5. 小程序端联调配置

1. 复制模板生成配置文件：
   ```bash
   cp miniprogram/utils/config.example.js miniprogram/utils/config.js
   ```
2. 根据运行环境修改 `miniprogram/utils/config.js`：
   - 本机微信开发者工具模拟器：`BASE_URL: 'http://127.0.0.1:8000'`，`USE_CLOUD_PROXY: false`
   - 手机真机扫码调试：`BASE_URL: 'http://<电脑局域网IP>:8000'`
   - 线上 HTTPS 域名：`BASE_URL: 'https://<你的域名>'`
3. 提醒用户在微信开发者工具中：**「详情 → 本地设置」勾选「不校验合法域名」**，基础库版本 `>= 3.0.0`。

---

## 6. 可选进阶配置（按需引导用户）

- **高精度抠图**：`pip install rembg onnxruntime` 后重启后端自动生效。
- **AI 试衣生图**：在 `.env` 配置 `AI_TRYON_API_BASE`、`AI_TRYON_API_KEY`、`AI_TRYON_MODEL`（或由首位用户在小程序「我的 → AI 接口管理」配置）。
- **云端真 3D 建模**：在 `.env` 配置 `TRIPO_API_KEY` 或 `TENCENT_SECRET_ID` / `TENCENT_SECRET_KEY`。
- **本地 GPU 算力节点**：在 `gpu_worker/` 配置环境运行 `server.py`，并在 `.env` 设置 `LOCAL_GPU_WORKER_URL`。
