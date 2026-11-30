#!/usr/bin/env bash
set -e

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT_DIR"

echo "[MedCore] 启动后端 FastAPI (http://127.0.0.1:8000)..."
/opt/miniconda3/envs/medcore/bin/medcore serve --port 8000 &
BACKEND_PID=$!

echo "[MedCore] 启动前端工作台 (http://127.0.0.1:3000)..."
cd "$ROOT_DIR/frontend"
pnpm dev &
FRONTEND_PID=$!

trap "kill $BACKEND_PID $FRONTEND_PID 2>/dev/null || true" EXIT INT TERM
echo "[MedCore] 启动完成！请访问 http://127.0.0.1:3000 (API 文档: http://127.0.0.1:8000/docs)"
wait
