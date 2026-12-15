#!/usr/bin/env bash
# 云服务器上更新代码并重启服务。
# 用法（仓库根目录）：
#   ./scripts/deploy-update.sh
#   ./scripts/deploy-update.sh origin main
# 步骤：git fetch/checkout/pull → 装依赖 → 重启 systemd（或提示前台启动）。
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

REMOTE="${1:-origin}"
BRANCH="${2:-}"

say() { printf '\n== %s\n' "$*"; }

if [[ ! -d "$ROOT/.git" ]]; then
  echo "这里不是 git 仓库。请先 clone 后再更新。" >&2
  exit 1
fi

say "拉取代码"
git fetch --prune "$REMOTE"
if [[ -z "$BRANCH" ]]; then
  BRANCH="$(git rev-parse --abbrev-ref HEAD)"
fi
# 允许切到指定分支（例如刚推上去的功能分支）
if [[ "$(git rev-parse --abbrev-ref HEAD)" != "$BRANCH" ]]; then
  git checkout "$BRANCH"
fi
git pull --ff-only "$REMOTE" "$BRANCH"

say "确认虚拟环境与依赖"
if [[ ! -x "$ROOT/.venv/bin/python" ]]; then
  echo "缺少 .venv。请先执行：sudo ./scripts/install-server.sh" >&2
  exit 1
fi
export PIP_DISABLE_PIP_VERSION_CHECK=1
if ! "$ROOT/.venv/bin/pip" install --timeout 60 --retries 3 -r "$ROOT/requirements.txt"; then
  "$ROOT/.venv/bin/pip" install --timeout 60 --retries 3 -r "$ROOT/requirements.txt" \
    -i https://pypi.tuna.tsinghua.edu.cn/simple
fi

chmod +x "$ROOT/scripts/"*.sh "$ROOT/scripts/account" 2>/dev/null || true

say "重启服务"
if [[ -x "$ROOT/scripts/start-server.sh" ]]; then
  "$ROOT/scripts/start-server.sh"
else
  "$ROOT/scripts/run-server.sh" &
  sleep 1
fi

PORT="$(grep -E '^API_PORT=' "$ROOT/.env" 2>/dev/null | tail -1 | cut -d= -f2- | tr -d '"\r' || true)"
PORT="${PORT:-8443}"
BASE="$(grep -E '^PUBLIC_BASE_URL=' "$ROOT/.env" 2>/dev/null | tail -1 | cut -d= -f2- | tr -d '"\r' || true)"
BASE="${BASE:-http://127.0.0.1:${PORT}}"

say "健康检查"
if curl -fsS "http://127.0.0.1:${PORT}/health"; then
  echo
  echo "本机 OK。对外请访问：${BASE}/health  与  ${BASE}/app"
else
  echo
  echo "本机 /health 还不通。看日志：journalctl -u adhd-helper -n 80 --no-pager" >&2
  exit 1
fi
