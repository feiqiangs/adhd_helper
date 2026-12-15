#!/usr/bin/env bash
# 在云服务器上安装 ADHD 服务端：准备 Python、下载依赖、生成配置，并登记开机自启。
# 用法（在仓库根目录，或任意目录）：
#   ./scripts/install-server.sh
# 需要能写当前仓库。登记 systemd 和放行防火墙时，若不是 root，会用免密 sudo。
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

if [[ "$(id -u)" -eq 0 && -n "${SUDO_USER:-}" && "$SUDO_USER" != "root" ]]; then
  RUN_USER="$SUDO_USER"
else
  RUN_USER="$(id -un)"
fi

say() { printf '\n== %s\n' "$*"; }

run_as_owner() {
  if [[ "$(id -un)" == "$RUN_USER" ]]; then
    "$@"
  else
    sudo -u "$RUN_USER" -- "$@"
  fi
}

as_root() {
  if [[ "$(id -u)" -eq 0 ]]; then
    "$@"
  elif command -v sudo >/dev/null 2>&1 && sudo -n true >/dev/null 2>&1; then
    sudo "$@"
  else
    return 1
  fi
}

python_ok() {
  command -v python3 >/dev/null 2>&1 \
    && python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)'
}

install_python() {
  say "安装 Python 3.10+"
  if ! as_root true; then
    return 1
  fi
  if command -v apt-get >/dev/null 2>&1; then
    as_root apt-get update
    as_root apt-get install -y python3 python3-venv python3-pip ca-certificates
  elif command -v dnf >/dev/null 2>&1; then
    as_root dnf install -y python3 python3-pip ca-certificates
  elif command -v yum >/dev/null 2>&1; then
    as_root yum install -y python3 python3-pip ca-certificates
  else
    echo "没找到 apt-get / dnf / yum。请先自行安装 Python 3.10 或更新版本，再重新运行本脚本。" >&2
    return 1
  fi
}

say "检查 Python"
if ! python_ok; then
  if ! install_python; then
    echo "安装 Python 需要 root。请执行：sudo ./scripts/install-server.sh" >&2
    exit 1
  fi
fi
if ! python_ok; then
  echo "当前 python3 低于 3.10。请换一台带 Python 3.10+ 的系统后再安装。" >&2
  python3 --version >&2 || true
  exit 1
fi
python3 --version

say "创建虚拟环境并下载依赖"
run_as_owner mkdir -p "$ROOT/data"
if [[ ! -x "$ROOT/.venv/bin/python" ]]; then
  if ! run_as_owner python3 -m venv "$ROOT/.venv"; then
    say "补装 python3-venv 后重试"
    if ! as_root true; then
      echo "创建虚拟环境失败，而且没有 root 来安装 python3-venv。请执行：sudo ./scripts/install-server.sh" >&2
      exit 1
    fi
    if command -v apt-get >/dev/null 2>&1; then
      as_root apt-get install -y python3-venv
    elif command -v dnf >/dev/null 2>&1; then
      as_root dnf install -y python3
    fi
    run_as_owner python3 -m venv "$ROOT/.venv"
  fi
fi

export PIP_DISABLE_PIP_VERSION_CHECK=1
pip_install() {
  run_as_owner "$ROOT/.venv/bin/pip" install --timeout 60 --retries 3 "$@"
}
if ! pip_install -r "$ROOT/requirements.txt"; then
  say "官方源失败，改用清华镜像再试一次"
  pip_install -r "$ROOT/requirements.txt" -i https://pypi.tuna.tsinghua.edu.cn/simple
fi

if [[ ! -f "$ROOT/.env" ]]; then
  say "生成 .env"
  secret="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
  audit_pass="$(python3 -c 'import secrets; print(secrets.token_urlsafe(12))')"
  local_token="$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')"
  tmp="$(mktemp)"
  cat > "$tmp" <<EOF
# 由 scripts/install-server.sh 生成。
# PUBLIC_BASE_URL 请改成你的公网域名或 IP，例如 http://your.example:8443
APP_ENV=production
SECRET_KEY=${secret}
DATABASE_PATH=./data/adhd.db
API_HOST=0.0.0.0
API_PORT=8443
PUBLIC_BASE_URL=http://127.0.0.1:8443
AUDIT_USERNAME=admin
AUDIT_PASSWORD=${audit_pass}
LOCAL_ADMIN_TOKEN=${local_token}
TOKEN_TTL_DAYS=7
LOG_LEVEL=INFO
CORS_ORIGINS=[]
EOF
  if [[ "$(id -un)" == "$RUN_USER" ]]; then
    mv "$tmp" "$ROOT/.env"
    chmod 600 "$ROOT/.env"
  else
    install -o "$RUN_USER" -m 600 "$tmp" "$ROOT/.env"
    rm -f "$tmp"
  fi
  echo "已写入 $ROOT/.env（含随机 SECRET_KEY，没有打印出来）"
  echo "审计页账号 admin，密码：${audit_pass}"
  echo "密码也写在 .env 的 AUDIT_PASSWORD。审计页：\${PUBLIC_BASE_URL}/audit（先在 .env 里改好公网地址）"
  echo "添加账号只在这台机器上执行 ./scripts/account ，它访问 127.0.0.1:8444，不要把 8444 暴露到公网。"
else
  echo "已有 .env，不覆盖。"
  if ! grep -E '^LOCAL_ADMIN_TOKEN=.+' "$ROOT/.env" >/dev/null 2>&1; then
    local_token="$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')"
    printf '\nLOCAL_ADMIN_TOKEN=%s\n' "$local_token" >> "$ROOT/.env"
    chmod 600 "$ROOT/.env" 2>/dev/null || true
    echo "已补上本机账号管理口令。脚本会自己读取，不用手抄。"
  fi
  if grep -E '^API_HOST=127\.0\.0\.1' "$ROOT/.env" >/dev/null 2>&1; then
    echo "注意：API_HOST 仍是 127.0.0.1，手机连不上。请改成 0.0.0.0 后重启服务。"
  fi
fi

chmod +x "$ROOT/scripts/run-server.sh" "$ROOT/scripts/install-server.sh" "$ROOT/scripts/account"

PORT="$(grep -E '^API_PORT=' "$ROOT/.env" | tail -1 | cut -d= -f2- | tr -d '"\r' || true)"
PORT="${PORT:-8000}"

if [[ -d /run/systemd/system ]]; then
  say "登记开机自启"
  unit_tmp="$(mktemp)"
  cat > "$unit_tmp" <<EOF
[Unit]
Description=ADHD helper server
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=${RUN_USER}
WorkingDirectory=${ROOT}
ExecStart=${ROOT}/scripts/run-server.sh
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF
  if as_root cp "$unit_tmp" /etc/systemd/system/adhd-helper.service; then
    rm -f "$unit_tmp"
    as_root systemctl daemon-reload
    as_root systemctl enable --now adhd-helper.service
    echo "服务已启动：systemctl status adhd-helper"
  else
    rm -f "$unit_tmp"
    echo "没有 root，跳过开机自启。需要时执行：sudo ./scripts/install-server.sh"
    echo "现在可以手动启动：./scripts/run-server.sh"
  fi
else
  echo "这台机器没有 systemd。依赖已装好，手动启动：./scripts/run-server.sh"
fi

if command -v ufw >/dev/null 2>&1 && as_root ufw status 2>/dev/null | grep -q 'Status: active'; then
  say "放行本机防火墙 TCP ${PORT}"
  as_root ufw allow "${PORT}/tcp" || true
fi
if command -v firewall-cmd >/dev/null 2>&1 && as_root firewall-cmd --state >/dev/null 2>&1; then
  say "放行 firewalld TCP ${PORT}"
  as_root firewall-cmd --add-port="${PORT}/tcp" --permanent || true
  as_root firewall-cmd --reload || true
fi

say "检查本机健康接口"
sleep 1
if curl -fsS "http://127.0.0.1:${PORT}/health"; then
  echo
  echo "服务已在监听 0.0.0.0:${PORT}"
else
  echo
  echo "本机还访问不到 /health。若服务刚启动，可再执行：curl http://127.0.0.1:${PORT}/health"
fi

cat <<EOF

请把 .env 里的 PUBLIC_BASE_URL 改成对外地址，例如：
  http://你的域名:${PORT}
  或 http://<公网IP>:${PORT}
审计页：\${PUBLIC_BASE_URL}/audit

云厂商安全组要放行 TCP ${PORT}。只放行系统防火墙不够，控制台里的安全组才是公网入口。
EOF
