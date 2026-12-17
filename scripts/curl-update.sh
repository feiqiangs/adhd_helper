#!/usr/bin/env bash
# 云端无 git 时：从 GitHub raw 覆盖指定文件，不 clone/fetch/pull。
# 用法（仓库根目录）：
#   ./scripts/curl-update.sh <branch> <相对路径> [更多相对路径...]
#   ./scripts/curl-update.sh cursor/rest-external-reminders-f8c4 \
#     app/index.html app/js/app.js server/services/nudge_service.py
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

REPO="${ADHD_GITHUB_REPO:-feiqiangs/adhd_helper}"
BRANCH="${1:-}"
shift || true

if [[ -z "$BRANCH" || $# -lt 1 ]]; then
  echo "用法: $0 <branch> <相对路径> [更多相对路径...]" >&2
  exit 1
fi

BASE="https://raw.githubusercontent.com/${REPO}/${BRANCH}"
say() { printf '\n== %s\n' "$*"; }

say "从 ${BASE} 拉取 $# 个文件"
for rel in "$@"; do
  rel="${rel#./}"
  dir="$(dirname "$rel")"
  [[ "$dir" == "." ]] || mkdir -p "$dir"
  echo "  $rel"
  curl -fsSL -o "$rel" "${BASE}/${rel}"
done

say "完成。若改了 server/，请执行: ./scripts/start-server.sh"
