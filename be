#!/usr/bin/env bash
# Backend — FastAPI API  (port 8000)
# 用法: ./be   或  bash be

set -e
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

PORT="${BE_PORT:-8000}"
HOST="${BE_HOST:-127.0.0.1}"

# 啟用 venv
if [ -f "$ROOT/.venv/bin/activate" ]; then
  # shellcheck disable=SC1091
  source "$ROOT/.venv/bin/activate"
else
  echo "⚠️  找不到 .venv，請先執行: python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt"
  exit 1
fi

# port 已被占用時提示
if lsof -iTCP:"$PORT" -sTCP:LISTEN -t >/dev/null 2>&1; then
  PID=$(lsof -iTCP:"$PORT" -sTCP:LISTEN -t | head -1)
  echo "❌  Port $PORT 已被占用 (PID $PID)"
  echo "   可執行: kill $PID"
  echo "   或:     ./stop-be"
  exit 1
fi

echo "☕  AI Coffee Backend 啟動中…"
echo "   API:  http://$HOST:$PORT"
echo "   健康檢查: http://$HOST:$PORT/api/health"
echo "   文件: http://$HOST:$PORT/docs"
echo "   停止: Ctrl+C  或  ./stop-be"
echo ""

# 載入 .env（若存在）
if [ -f "$ROOT/.env" ]; then
  set -a
  # shellcheck disable=SC1091
  source "$ROOT/.env"
  set +a
fi

export PYTHONPATH="$ROOT/backend${PYTHONPATH:+:$PYTHONPATH}"
exec uvicorn app.main:app --reload --host "$HOST" --port "$PORT" --app-dir "$ROOT/backend"
