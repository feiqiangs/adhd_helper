#!/usr/bin/env bash
# 云端无 git：从 GitHub raw（或国内镜像）覆盖文件，可选重启。
# 用法：
#   ./scripts/curl-update.sh <branch> [--restart] file1 [file2...]
# 环境变量：
#   ADHD_CURL_MIRROR=jsdelivr|ghproxy|gitmirror|raw   默认自动按序尝试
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
    app/index.html app/js/app.js server/services/nudge_service.py
EOF
  exit 1
fi

url_for() {
  local mirror="$1" rel="$2"
  case "$mirror" in
    jsdelivr) echo "https://cdn.jsdelivr.net/gh/${REPO}@${BRANCH}/${rel}" ;;
    gitmirror) echo "https://raw.gitmirror.com/${REPO}/${BRANCH}/${rel}" ;;
    ghproxy) echo "https://mirror.ghproxy.com/https://raw.githubusercontent.com/${REPO}/${BRANCH}/${rel}" ;;
    raw|*) echo "https://raw.githubusercontent.com/${REPO}/${BRANCH}/${rel}" ;;
  esac
}

# 国内机房 raw.githubusercontent.com 常 SSL 超时：先镜像再官方
if [[ -n "${ADHD_CURL_MIRROR:-}" ]]; then
  MIRRORS=("$ADHD_CURL_MIRROR")
else
  MIRRORS=(jsdelivr gitmirror ghproxy raw)
fi

fetch_one() {
  local rel="$1" mirror url tmp
  tmp="$(mktemp)"
  for mirror in "${MIRRORS[@]}"; do
    url="$(url_for "$mirror" "$rel")"
    if curl -fsSL --connect-timeout 8 --max-time 45 -o "$tmp" "$url"; then
      mkdir -p "$(dirname "$rel")"
      mv "$tmp" "$rel"
      echo "ok ($mirror)"
      return 0
    fi
  done
  rm -f "$tmp"
  return 1
}

echo "分支 ${BRANCH}"
echo "共 ${#FILES[@]} 个文件"
ok=0
for rel in "${FILES[@]}"; do
  rel="${rel#./}"
  printf '↓ %s ... ' "$rel"
  if fetch_one "$rel"; then
    ok=$((ok + 1))
  else
    echo FAIL >&2
    echo "全部源都超时。可重试单文件，或设 ADHD_CURL_MIRROR=jsdelivr 再跑。" >&2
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
