#!/usr/bin/env bash
# 用项目根目录的 .env 启动服务。工作目录必须是仓库根，数据库路径才对。
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

if [[ ! -x "$ROOT/.venv/bin/python" ]]; then
  echo "还没有虚拟环境。请先运行 ./scripts/install-server.sh" >&2
  exit 1
fi
if [[ ! -f "$ROOT/.env" ]]; then
  echo "还没有 .env。请先运行 ./scripts/install-server.sh" >&2
  exit 1
fi

read_env() {
  local key="$1"
  local fallback="$2"
  local line
  line="$(grep -E "^${key}=" "$ROOT/.env" | tail -1 || true)"
  line="${line#*=}"
  line="${line//$'\r'/}"
  line="${line#\"}"
  line="${line%\"}"
  line="${line#\'}"
  line="${line%\'}"
  if [[ -z "$line" ]]; then
    printf '%s' "$fallback"
  else
    printf '%s' "$line"
  fi
}

HOST="$(read_env API_HOST 0.0.0.0)"
PORT="$(read_env API_PORT 8000)"

exec "$ROOT/.venv/bin/python" -m uvicorn server.main:app --host "$HOST" --port "$PORT"
