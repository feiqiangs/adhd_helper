#!/usr/bin/env bash
# 启动（或重启）云端 ADHD 后端。优先走 systemd；没有则前台跑 run-server.sh。
# 用法（仓库根目录）：
#   ./scripts/start-server.sh
#   ./scripts/start-server.sh --foreground
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

FOREGROUND=0
if [[ "${1:-}" == "--foreground" || "${1:-}" == "-f" ]]; then
  FOREGROUND=1
fi

if [[ ! -x "$ROOT/.venv/bin/python" || ! -f "$ROOT/.env" ]]; then
  echo "还没装好。请先在仓库根目录执行：sudo ./scripts/install-server.sh" >&2
  exit 1
fi

chmod +x "$ROOT/scripts/run-server.sh" "$ROOT/scripts/start-server.sh" "$ROOT/scripts/account" 2>/dev/null || true

PORT="$(grep -E '^API_PORT=' "$ROOT/.env" | tail -1 | cut -d= -f2- | tr -d '"\r' || true)"
PORT="${PORT:-8443}"
BASE="$(grep -E '^PUBLIC_BASE_URL=' "$ROOT/.env" | tail -1 | cut -d= -f2- | tr -d '"\r' || true)"
BASE="${BASE:-http://127.0.0.1:${PORT}}"

if [[ "$FOREGROUND" -eq 1 ]]; then
  echo "前台启动（Ctrl+C 结束）：$BASE"
  exec "$ROOT/scripts/run-server.sh"
fi

if [[ -d /run/systemd/system ]] && command -v systemctl >/dev/null 2>&1; then
  if systemctl cat adhd-helper.service >/dev/null 2>&1; then
    if [[ "$(id -u)" -eq 0 ]]; then
      systemctl restart adhd-helper.service
    elif sudo -n true >/dev/null 2>&1; then
      sudo systemctl restart adhd-helper.service
    else
      echo "需要重启 systemd 服务，请执行：sudo systemctl restart adhd-helper" >&2
      exit 1
    fi
    sleep 1
    systemctl --no-pager --full status adhd-helper.service || true
    echo
    echo "已重启。健康检查：curl -fsS http://127.0.0.1:${PORT}/health"
    echo "对外：${BASE}/app"
    exit 0
  fi
fi

echo "没有登记 systemd 单元。改用前台启动："
echo "  ./scripts/start-server.sh --foreground"
echo "或先执行：sudo ./scripts/install-server.sh"
exit 1
