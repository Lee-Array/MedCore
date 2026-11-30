#!/usr/bin/env bash
set -e

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT_DIR"

# Auto-detect medcore executable (current PATH -> conda medcore -> local .venv)
if command -v medcore >/dev/null 2>&1; then
  MEDCORE_BIN="$(command -v medcore)"
elif [ -x "/opt/miniconda3/envs/medcore/bin/medcore" ]; then
  MEDCORE_BIN="/opt/miniconda3/envs/medcore/bin/medcore"
elif [ -x "$HOME/miniconda3/envs/medcore/bin/medcore" ]; then
  MEDCORE_BIN="$HOME/miniconda3/envs/medcore/bin/medcore"
elif [ -x "$HOME/anaconda3/envs/medcore/bin/medcore" ]; then
  MEDCORE_BIN="$HOME/anaconda3/envs/medcore/bin/medcore"
elif [ -x "$ROOT_DIR/.venv/bin/medcore" ]; then
  MEDCORE_BIN="$ROOT_DIR/.venv/bin/medcore"
else
  echo "[MedCore] 未找到 medcore 命令，请先激活 Python 环境并执行: pip install -e '.[dev]'"
  exit 1
fi

# Auto-detect pnpm or npm
if command -v pnpm >/dev/null 2>&1; then
  PKG_RUN="pnpm dev"
elif command -v npm >/dev/null 2>&1; then
  PKG_RUN="npm run dev"
else
  echo "[MedCore] 未找到 pnpm 或 npm，请先安装 Node.js 20+。"
  exit 1
fi

echo "[MedCore] 启动后端 FastAPI (http://127.0.0.1:8000)..."
"$MEDCORE_BIN" serve --port 8000 &
BACKEND_PID=$!

echo "[MedCore] 启动前端工作台 (http://localhost:3000)..."
cd "$ROOT_DIR/frontend"
$PKG_RUN &
FRONTEND_PID=$!

trap "kill $BACKEND_PID $FRONTEND_PID 2>/dev/null || true" EXIT INT TERM
echo "[MedCore] 启动完成！访问地址："
echo "  - 临床工作台界面: http://localhost:3000"
echo "  - 后端 Swagger 文档: http://127.0.0.1:8000/docs"
wait
