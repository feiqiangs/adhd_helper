# ADHD 任务分解与注意力管理系统

服务端 + HTML5 客户端的最小可运行实现（第一版核心范围）。核心任务拆解/仲裁由 AI agent 通过 MCP 完成，本系统负责记录、交互、反馈与统计。

> **客户端范围**：APP 只适配 **Xiaomi HyperOS / MIUI**（国内、大陆），**个人自用、不上架应用商店**。提醒靠自建 WebSocket + ntfy 自托管兜底 + 手动开满系统权限；小米推送 MiPush 仅作送达不可靠时的可选升级。详见 `docs/hyperos-adaptation.md`（个人自用版）。

## 目录结构

```
adhd/
├── server/                      # FastAPI 服务端（三层架构）
│   ├── main.py                  # 应用装配入口
│   ├── config.py                # 集中配置 + 启动校验
│   ├── db.py                    # SQLite 连接 + 可回滚迁移
│   ├── errors.py                # 类型化错误 + 全局处理
│   ├── security.py              # 令牌/密码/认证
│   ├── schemas.py               # Pydantic 边界校验
│   ├── state_machine.py         # 任务状态机（唯一权威）
│   ├── realtime.py              # WebSocket 连接管理 + 事件总线
│   ├── deps.py / services/      # 依赖注入 + 服务层
│   ├── repositories/            # 仓储层（SQL 封装）
│   ├── api/                     # 控制器（REST + WS + 接入页）
│   └── mcp_server.py            # MCP stdio 服务（15 个工具）
├── app/                         # HTML5 客户端（五导航页）
│   ├── index.html
│   ├── css/style.css
│   └── js/{api,store,ws,timer,app,native}.js
├── android/                     # Android 原生薄壳原型（灵动球悬浮窗 + 强提醒）
│   ├── app/src/main/java/com/adhd/shell/   # Kotlin：overlay/reminder/sync/bridge/permission
│   └── README.md                # 编译与小米权限说明
├── docs/                        # 数据模型/状态机、MCP 工具、设计理念、HyperOS 适配方案
├── tests/test_smoke.py          # 端到端冒烟测试
├── requirements.txt
├── .env.example
└── data/                        # SQLite 数据库（运行生成，已 gitignore）
```

## 快速开始

```bash
cd adhd
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 启动服务
APP_ENV=dev uvicorn server.main:app --host 127.0.0.1 --port 8000
```

- 健康检查：`/health`、`/ready`
- **介绍页**：`http://127.0.0.1:8000/`
- **H5 客户端**：`http://127.0.0.1:8000/app`
- **接入页**（生成密钥 / MCP 配置 / 示例）：`http://127.0.0.1:8000/portal`（需登录）
- API 文档：`http://127.0.0.1:8000/docs`

首次使用：在服务器上用 `./scripts/account add-user` 开通账号 → 在手机登录 → 在接入页复制 API Key 与 MCP 配置 → 配置到 AI agent 平台，让 agent 创建任务。

## 运行测试

```bash
# 服务需先启动
pytest tests/test_smoke.py -v       # 端到端冒烟测试
```

## 关键设计

- **完成判定权在 AI**：用户点「完成」只进入 `reviewing` 审核阶段；AI 核验通过→`done`，不通过→`rejected`（附一句温和安慰话）。
- **一天只推一件事**：推荐任务（`recommended`）高亮显示，但列表全量可见，用户保有掌控感。
- **同步**：WebSocket 长连接为主 + 待办版本号（`version`）+ 手动刷新；APP 本地缓存 + 离线操作队列不丢操作。
- **读宽写窄**：MCP 读接口充分开放供 AI 画像，写接口带账号身份隔离、软删除兜底误删。

详细见 `docs/`。

## Android 原生壳（仅适配 Xiaomi HyperOS）

`android/` 是原生薄壳。真机安装包：

```bash
cd android
./build-phone-apk.sh
```

产出 `dist/adhd-helper.apk`。拷到小米手机上点开安装。这个包装的时候不写服务器地址，第一次打开会让你填，例如 `http://公网IP:8000`。模拟器调试仍用 `./gradlew assembleDebug`，默认连 `10.0.2.2:8000`。详见 `android/README.md`。

**重要**：小米对"后台弹页面 / 后台发本地通知"默认拒绝；自用可在自己手机上手动开这些权限，若仍被拦则锁屏提醒改走通知全屏意图。无需开发者认证、无需上架——完整调研与自用改造清单见 `docs/hyperos-adaptation.md`。

## 部署到云服务器

### 第一次安装

把仓库放到服务器上之后，在仓库根目录执行：

```bash
sudo ./scripts/install-server.sh
```

脚本会安装 Python 3.10+、创建虚拟环境、下载依赖、生成带随机密钥的 `.env`（监听 `0.0.0.0:8443`），并登记 systemd 开机自启。已有 `.env` 时不会覆盖。

### 日常更新 / 启停

云端机器若不能用 git，用 raw 覆盖文件（推荐）：

```bash
cd ~/adhd_helper
B=cursor/rest-external-reminders-f8c4
U=https://raw.githubusercontent.com/feiqiangs/adhd_helper/$B
curl -fsSL -o scripts/curl-update.sh "$U/scripts/curl-update.sh"
curl -fsSL -o scripts/start-server.sh "$U/scripts/start-server.sh"
chmod +x scripts/curl-update.sh scripts/start-server.sh
./scripts/curl-update.sh "$B" --restart \
  app/index.html app/js/app.js \
  server/services/nudge_service.py \
  server/api/nudges.py \
  server/mcp_server.py
```

每行会打印 `↓ 路径 ... ok`；重启有超时，不会一直无输出干等。若卡在 sudo，用 `ADHD_SOFT_RESTART=1 ./scripts/start-server.sh`，或手动 `sudo systemctl restart adhd-helper`。

本机已有完整 git 仓库时，仍可用：

```bash
./scripts/deploy-update.sh origin main
```

```bash
# 只重启
./scripts/start-server.sh

# 没有 systemd 时前台跑
./scripts/start-server.sh --foreground
```

对外地址写在 `.env` 的 `PUBLIC_BASE_URL`（例如 `http://你的域名:8443` 或 `http://<公网IP>:8443`）。手机、审计页和 MCP 都用这个地址。云厂商安全组要放行 TCP 8443。

审计页是 `${PUBLIC_BASE_URL}/audit`。安装脚本会用 `.env` 里的管理员账号创建第一位管理员，并打印一次密码。

不开放自行注册。APP 账号和管理员都只能在后端这台机器上添加或删除：

```bash
./scripts/account add-user 用户名
./scripts/account delete-user 用户名
./scripts/account add-admin 管理员
./scripts/account delete-admin 管理员
./scripts/account list
```

脚本只访问 `127.0.0.1:8444`。这个端口不要放进安全组。

还没配域名证书时直接用 HTTP 即可。以后若上 HTTPS，把 `.env` 的 `PUBLIC_BASE_URL` 和手机里填的地址改成 `https://…`。

每天备份数据库：`sqlite3 data/adhd.db ".backup data/adhd.bak"`。
