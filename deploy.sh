#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

echo "===================================================="
echo "  3D 智能电子衣柜 · Docker 一键部署"
echo "===================================================="

if ! command -v docker >/dev/null 2>&1; then
  echo "[错误] 未检测到 Docker，请先安装 Docker: https://docs.docker.com/engine/install/"
  exit 1
fi

if docker compose version >/dev/null 2>&1; then
  COMPOSE_CMD="docker compose"
elif command -v docker-compose >/dev/null 2>&1; then
  COMPOSE_CMD="docker-compose"
else
  echo "[错误] 未检测到 Docker Compose，请先安装 docker-compose-plugin"
  exit 1
fi

if [ ! -f ".env" ] && [ -f ".env.example" ]; then
  cp .env.example .env
  echo "[初始化] 已自动生成 .env（如需配置 AI 试衣/3D 接口，可稍后编辑 .env 后重启）"
fi

mkdir -p backend/data

echo "[构建并启动] 正在拉取基础镜像并启动容器..."
$COMPOSE_CMD up -d --build

PORT_VAL="$(grep -E '^PORT=' .env 2>/dev/null | head -n1 | cut -d'=' -f2 || true)"
PORT_VAL="${PORT_VAL:-8000}"

echo ""
echo "[部署完成] 服务已在后台运行！"
echo "  - 浏览器预览 / 健康检查: http://127.0.0.1:${PORT_VAL}"
echo "  - 接口文档 (Swagger):   http://127.0.0.1:${PORT_VAL}/docs"
echo "  - 查看运行日志:         $COMPOSE_CMD logs -f"
echo "  - 停止服务:             $COMPOSE_CMD down"
