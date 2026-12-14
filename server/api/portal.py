"""接入页：生成密钥、一键复制 MCP 配置、使用示例。登录后可访问。"""
from __future__ import annotations

import html
import json

from fastapi import APIRouter, Depends, Request

from ..config import Settings, get_settings
from ..deps import current_user_id, get_user_repo

router = APIRouter(prefix="/portal", tags=["portal"])


def _mcp_config(api_key: str, host: str, port: int, token: str) -> dict:
    """MCP 以 stdio 方式运行本地脚本，脚本通过 API Key 调用服务端 HTTP 接口。"""
    return {
        "mcpServers": {
            "adhd": {
                "command": "python",
                "args": ["-m", "server.mcp_server"],
                "env": {
                    "ADHD_API_BASE": f"http://{host}:{port}/api/v1",
                    "ADHD_API_KEY": api_key,
                },
            }
        }
    }


@router.get("")
def portal(
    request: Request,
    uid: int = Depends(current_user_id),
    users=Depends(get_user_repo),
    settings: Settings = Depends(get_settings),
):
    user = users.get_by_id(uid)
    api_key = user["api_key"]
    base = f"http://{settings.api_host}:{settings.api_port}/api/v1"
    # 页面自身也用 API Key 演示即可；MCP 配置里塞的是 api_key
    mcp_cfg = _mcp_config(api_key, settings.api_host, settings.api_port, "")

    # 从 Cookie 取 token 供 curl 示例展示
    token = request.cookies.get("adhd_token", "<ACCESS_TOKEN>")

    cfg_json = json.dumps(mcp_cfg, ensure_ascii=False, indent=2)
    curl_example = f'''# 1) 查看待办（API Key 直连，供 agent/脚本使用）
curl -H "Authorization: Bearer {api_key}" {base}/agent/tasks

# 2) 更新任务状态（AI 核验通过）
curl -X PATCH -H "Authorization: Bearer {api_key}" \\
  -H "Content-Type: application/json" \\
  -d '{{"status":"done","reason":"完成质量不错"}}' \\
  {base}/agent/tasks/1/status'''

    page = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>接入 ADHD 服务 · Agent 设置</title>
<style>
 body{{font-family:-apple-system,Segoe UI,Roboto,sans-serif;max-width:820px;margin:40px auto;padding:0 20px;color:#1f2937;line-height:1.6}}
 h1{{font-size:24px}} h2{{font-size:18px;margin-top:32px;border-bottom:1px solid #eee;padding-bottom:8px}}
 code,pre{{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:13px}}
 pre{{background:#0f172a;color:#e2e8f0;padding:16px;border-radius:10px;overflow-x:auto;position:relative}}
 .key{{background:#f1f5f9;padding:10px 14px;border-radius:8px;word-break:break-all}}
 button{{background:#2563eb;color:#fff;border:0;padding:8px 14px;border-radius:6px;cursor:pointer;font-size:13px}}
 .hint{{color:#64748b;font-size:13px}}
</style></head><body>
<h1>接入 ADHD 服务 · Agent 设置</h1>
<p class="hint">把下面配置加入你的 AI agent 平台（如 WorkBuddy / DeepSeek harness），
agent 即可读写本账号的任务数据。每个接口都带账号身份，天然隔离不同用户。</p>

<h2>1. 你的 API Key</h2>
<div class="key" id="apikey">{html.escape(api_key)}</div>
<p><button onclick="copy('apikey',this)">复制密钥</button></p>

<h2>2. MCP 配置（一键复制）</h2>
<pre id="mcpcfg">{html.escape(cfg_json)}</pre>
<p><button onclick="copy('mcpcfg',this)">复制 MCP 配置</button></p>

<h2>3. 使用示例</h2>
<pre>{html.escape(curl_example)}</pre>

<h2>4. 设计理念（写进 agent 的系统提示）</h2>
<pre>本项目服务 ADHD 用户，核心原则：顺应天性而非压抑——
- 一天只推一件事：聚焦靠高亮推荐，勿一次布置过多任务。
- 好胜心要与「和昨天的自己比」结合，禁止与他人排名造成挫败。
- 完成判定权在 AI：用户点完成只是进入审核；核对不通过时打回为未完成，
  并附一句温和安慰鼓励的话，绝不用红色大字式呈现。
- 「未完成」数据给分析可以，给用户看要温和。
- 静默期绝不提醒；专注计时中不打断。
- 所有任务改动请在 reason 字段附一句理由，便于用户理解。</pre>

<script>
function copy(id,btn){{
 var text=document.getElementById(id).innerText;
 navigator.clipboard.writeText(text).then(()=>{{btn.innerText='已复制';setTimeout(()=>btn.innerText='复制',1500)}});
}}
</script>
</body></html>"""
    return page
