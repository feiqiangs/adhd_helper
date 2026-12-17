#!/usr/bin/env bash
# 云端无 git：从 GitHub raw 覆盖文件，可选重启。
# 用法：
#   ./scripts/curl-update.sh <branch> file1 [file2...]
#   ./scripts/curl-update.sh <branch> --restart file1 [file2...]
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

REPO="${ADHD_GITHUB_REPO:-feiqiangs/adhd_helper}"
BRANCH="${1:-}"
shift || true

RESTART=0
FILES=()
for arg in "$@"; do
  if [[ "$arg" == "--restart" || "$arg" == "-r" ]]; then
    RESTART=1
  else
    FILES+=("$arg")
  fi
done

if [[ -z "$BRANCH" || ${#FILES[@]} -lt 1 ]]; then
  cat >&2 <<'EOF'
用法:
  ./scripts/curl-update.sh <branch> [--restart] <相对路径>...

例:
  ./scripts/curl-update.sh cursor/rest-external-reminders-f8c4 --restart \
    app/index.html app/js/app.js \
    server/services/nudge_service.py server/api/nudges.py server/mcp_server.py
EOF
  exit 1
fi

BASE="https://raw.githubusercontent.com/${REPO}/${BRANCH}"
echo "分支 ${BRANCH}"
echo "共 ${#FILES[@]} 个文件"
ok=0
for rel in "${FILES[@]}"; do
  rel="${rel#./}"
  dir="$(dirname "$rel")"
  [[ "$dir" == "." ]] || mkdir -p "$dir"
  printf '↓ %s ... ' "$rel"
  if curl -fsSL --connect-timeout 10 --max-time 60 -o "$rel" "${BASE}/${rel}"; then
    echo ok
    ok=$((ok + 1))
  else
    echo FAIL >&2
    exit 1
  fi
done
echo "✓ 已更新 ${ok}/${#FILES[@]}"

if [[ "$RESTART" -eq 1 ]]; then
  echo
  exec "$ROOT/scripts/start-server.sh"
fi
echo
echo "若改了 server/，请再执行: ./scripts/start-server.sh"
