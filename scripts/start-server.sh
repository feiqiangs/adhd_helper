#!/usr/bin/env bash
# 启动（或重启）云端 ADHD 后端。优先 systemd；否则按端口杀旧进程后后台拉起。
# 用法（仓库根目录）：
#   ./scripts/start-server.sh
#   ./scripts/start-server.sh --foreground
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

FOREGROUND=0
SOFT_ONLY=0
if [[ "${1:-}" == "--foreground" || "${1:-}" == "-f" ]]; then
  FOREGROUND=1
elif [[ "${1:-}" == "--soft" || "${ADHD_SOFT_RESTART:-}" == "1" ]]; then
  SOFT_ONLY=1
fi

if [[ ! -x "$ROOT/.venv/bin/python" || ! -f "$ROOT/.env" ]]; then
  echo "还没装好。请先在仓库根目录执行：sudo ./scripts/install-server.sh" >&2
  exit 1
fi

chmod +x "$ROOT/scripts/run-server.sh" "$ROOT/scripts/start-server.sh" "$ROOT/scripts/account" 2>/dev/null || true

read_env() {
  local key="$1" fallback="$2" line
  line="$(grep -E "^${key}=" "$ROOT/.env" | tail -1 || true)"
  line="${line#*=}"
  line="${line//$'\r'/}"
  line="${line#\"}"; line="${line%\"}"
  line="${line#\'}"; line="${line%\'}"
  [[ -n "$line" ]] && printf '%s' "$line" || printf '%s' "$fallback"
}

PORT="$(read_env API_PORT 8443)"
BASE="$(read_env PUBLIC_BASE_URL "http://127.0.0.1:${PORT}")"
LOG="${ADHD_HELPER_LOG:-/tmp/adhd-helper.log}"

health() {
  curl -fsS --max-time 3 "http://127.0.0.1:${PORT}/health" >/dev/null 2>&1
}

soft_restart() {
  echo "→ 按端口 ${PORT} 结束旧进程（如有）"
  if command -v fuser >/dev/null 2>&1; then
    fuser -k "${PORT}/tcp" >/dev/null 2>&1 || true
  else
    # 兜底：只杀本仓库的 uvicorn，避免误伤别的服务
    pkill -f "$ROOT/.venv/bin/python -m uvicorn server.main:app" >/dev/null 2>&1 || true
  fi
  sleep 1
  echo "→ 后台启动，日志: ${LOG}"
  nohup "$ROOT/scripts/run-server.sh" >"$LOG" 2>&1 &
  local i
  for i in 1 2 3 4 5 6 7 8 9 10; do
    if health; then
      echo "✓ 已启动  http://127.0.0.1:${PORT}/health"
      echo "  对外 ${BASE}/app"
      return 0
    fi
    sleep 0.5
  done
  echo "启动超时。看日志: tail -n 40 ${LOG}" >&2
  return 1
}

if [[ "$FOREGROUND" -eq 1 ]]; then
  echo "前台启动（Ctrl+C 结束）：$BASE"
  exec "$ROOT/scripts/run-server.sh"
fi

if [[ "$SOFT_ONLY" -eq 1 ]]; then
  soft_restart
  exit $?
fi

if [[ -d /run/systemd/system ]] && command -v systemctl >/dev/null 2>&1 \
  && systemctl cat adhd-helper.service >/dev/null 2>&1; then
  echo "→ systemd 重启 adhd-helper（最多等 20 秒）"
  if [[ "$(id -u)" -eq 0 ]]; then
    timeout 20 systemctl restart adhd-helper.service
  elif sudo -n true >/dev/null 2>&1; then
    timeout 20 sudo -n systemctl restart adhd-helper.service
  else
    echo "需要 sudo 密码才能重启 systemd。" >&2
    echo "请手动执行（很快）：" >&2
    echo "  sudo systemctl restart adhd-helper" >&2
    echo "或免 sudo 软重启：" >&2
    echo "  ADHD_SOFT_RESTART=1 ./scripts/start-server.sh" >&2
    exit 1
  fi
  sleep 1
  if health; then
    echo "✓ 已重启  http://127.0.0.1:${PORT}/health"
    echo "  对外 ${BASE}/app"
    exit 0
  fi
  echo "systemd 重启后健康检查未通过，改软重启…" >&2
  soft_restart
  exit $?
fi

# 无 systemd，或显式要求软重启
soft_restart
