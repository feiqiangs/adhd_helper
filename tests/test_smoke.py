"""端到端冒烟测试：覆盖认证、任务状态机、核验、版本同步、统计、提醒。

运行前需先启动服务：uvicorn server.main:app --port 8000
账号由本机 127.0.0.1:8444 添加，不再走公开注册。
"""
from __future__ import annotations

import os
import uuid

import httpx
import pytest

BASE = os.environ.get("ADHD_TEST_BASE", "http://127.0.0.1:8000")


@pytest.fixture(scope="module")
def client():
    with httpx.Client(base_url=BASE, timeout=10) as c:
        # 确认服务在线
        r = c.get("/health")
        assert r.status_code == 200
        yield c


def _local_token() -> str:
    path = os.path.join(os.path.dirname(__file__), "..", ".env")
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            if line.startswith("LOCAL_ADMIN_TOKEN="):
                return line.split("=", 1)[1].strip()
    return os.environ.get("LOCAL_ADMIN_TOKEN", "")


@pytest.fixture(scope="module")
def user(client: httpx.Client):
    u = "smoke_" + uuid.uuid4().hex[:8]
    token = _local_token()
    created = httpx.post(
        "http://127.0.0.1:8444/users",
        headers={"Authorization": f"Bearer {token}"},
        json={"username": u, "password": "testpass123"},
        timeout=10,
    )
    assert created.status_code == 201, created.text
    r = client.post("/api/v1/auth/login", json={"username": u, "password": "testpass123"})
    assert r.status_code == 200, r.text
    return r.json()


def test_register_closed(client):
    r = client.post("/api/v1/auth/register", json={"username": "nobody", "password": "testpass123"})
    assert r.status_code == 403


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/ready").json()["db"] == "ok"


def test_auth_me(client, user):
    r = client.get("/api/v1/auth/me")
    assert r.status_code == 200
    assert r.json()["username"] == user["user"]["username"]
    assert r.json()["api_key"].startswith("adhf_")


def test_task_lifecycle(client, user):
    # 创建任务
    r = client.post("/api/v1/tasks", json={
        "title": "完成方案初稿", "description": "写第一版", "recommended": True, "priority": 50,
    })
    assert r.status_code == 201, r.text
    task = r.json()
    tid = task["id"]
    assert task["status"] == "pending"
    assert task["recommended"] is True

    # 列表可见 + 版本号递增
    lst = client.get("/api/v1/tasks").json()
    assert any(t["id"] == tid for t in lst["tasks"])
    v1 = lst["version"]

    # 用户点完成 → 审核中，不是直接完成
    r = client.post(f"/api/v1/tasks/{tid}/complete", json={"feedback": "顺利做完了", "tag": "顺利做完"})
    assert r.status_code == 200
    assert r.json()["status"] == "reviewing"
    assert client.get("/api/v1/tasks").json()["version"] > v1

    # AI 核验打回 → rejected + 安慰话
    r = client.post(f"/api/v1/tasks/{tid}/verify", params={"passed": False, "reason": "这次好像有点卡，没关系，拆细一点再来"})
    assert r.status_code == 200
    assert r.json()["status"] == "rejected"
    assert "拆细" in r.json()["reject_reason"]

    # 再完成 → 再核验通过 → done
    client.post(f"/api/v1/tasks/{tid}/complete", json={"feedback": "重做了一遍"})
    r = client.post(f"/api/v1/tasks/{tid}/verify", params={"passed": True, "reason": "质量不错"})
    assert r.json()["status"] == "done"
    assert r.json()["completed_at"]

    # 已完成任务不在待办列表，但在 all 里
    active_ids = [t["id"] for t in client.get("/api/v1/tasks").json()["tasks"]]
    assert tid not in active_ids
    all_ids = [t["id"] for t in client.get("/api/v1/tasks/all").json()["tasks"]]
    assert tid in all_ids


def test_postpone_and_logs(client, user):
    r = client.post("/api/v1/tasks", json={"title": "整理资料"})
    tid = r.json()["id"]
    r = client.post(f"/api/v1/tasks/{tid}/postpone", json={"reason": "今天没时间"})
    assert r.status_code == 200
    logs = client.get("/api/v1/tasks/meta/operation-logs").json()
    assert any(l["action"] == "postpone" and l["task_id"] == tid for l in logs)
    feedbacks = client.get("/api/v1/tasks/meta/feedbacks").json()
    assert any(f["kind"] == "postpone" and f["content"] == "今天没时间" for f in feedbacks)


def test_soft_delete(client, user):
    r = client.post("/api/v1/tasks", json={"title": "待删除任务"})
    tid = r.json()["id"]
    assert client.delete(f"/api/v1/tasks/{tid}").status_code == 204
    assert client.get(f"/api/v1/tasks/{tid}").status_code == 404


def test_state_machine_guard(client, user):
    r = client.post("/api/v1/tasks", json={"title": "失效测试"})
    tid = r.json()["id"]
    # pending 直接置 invalid 是允许的
    assert client.patch(f"/api/v1/tasks/{tid}/status", json={"status": "invalid", "reason": "不再需要"}).status_code == 200
    # invalid 不能再改
    r = client.patch(f"/api/v1/tasks/{tid}/status", json={"status": "pending"})
    assert r.status_code == 409


def test_focus_and_stats(client, user):
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone.utc)
    r = client.post("/api/v1/focus/sessions", json={
        "kind": "focus", "duration_s": 1500,
        "started_at": (now - timedelta(seconds=1500)).isoformat(),
        "ended_at": now.isoformat(),
    })
    assert r.status_code == 201
    stats = client.get("/api/v1/stats").json()
    assert stats["today_focus_minutes"] >= 25
    assert "praise" in stats


def test_daily_stats_sync(client, user):
    r = client.put("/api/v1/stats/daily", json={"days": [{
        "day": "2026-12-14",
        "focus_minutes": 50,
        "rest_minutes": 10,
        "completed": 2,
        "postponed": 1,
    }]})
    assert r.status_code == 200, r.text
    assert r.json()["saved"] == 1
    rows = client.get("/api/v1/stats/daily", params={"days": 7}).json()
    assert any(x["day"] == "2026-12-14" and x["focus_minutes"] == 50 and x["postponed"] == 1 for x in rows)
    # 同一天再传一次，覆盖而不是累加
    client.put("/api/v1/stats/daily", json={"days": [{
        "day": "2026-12-14", "focus_minutes": 55, "rest_minutes": 10, "completed": 3, "postponed": 1,
    }]})
    rows = client.get("/api/v1/stats/daily").json()
    row = next(x for x in rows if x["day"] == "2026-12-14")
    assert row["focus_minutes"] == 55 and row["completed"] == 3


def test_sync_version(client, user):
    v = client.get("/api/v1/sync/version").json()["version"]
    # 本地版本一致 → changed=False，tasks 为空
    r = client.get("/api/v1/sync/tasks", params={"version": v}).json()
    assert r["changed"] is False and r["tasks"] == []
    # 本地版本落后 → changed=True，返回全量
    r = client.get("/api/v1/sync/tasks", params={"version": -1}).json()
    assert r["changed"] is True and isinstance(r["tasks"], list)


def test_reminder_silent_window(client, user):
    # 静默期提醒应被拒绝（02:00 落在 10:00 前）
    r = client.post("/api/v1/reminders", json={
        "content": "测试提醒", "trigger_at": "2026-12-15T02:00:00+08:00",
    })
    assert r.status_code == 422


def test_settings(client, user):
    r = client.get("/api/v1/settings").json()
    assert r["focus_minutes"] == 25
    r = client.patch("/api/v1/settings", json={"focus_minutes": 30, "rest_minutes": 8})
    assert r.status_code == 200
    assert r.json()["focus_minutes"] == 30


def test_agent_api_key(client, user):
    """MCP 走 API Key 认证，能读能写，账号隔离。"""
    key = user["user"]["api_key"]
    h = {"Authorization": f"Bearer {key}"}
    r = client.get("/api/v1/tasks", headers=h)
    assert r.status_code == 200
    r = client.post("/api/v1/tasks", headers=h, json={"title": "由 agent 创建"})
    assert r.status_code == 201
    # 错误 key 被拒
    r = client.get("/api/v1/tasks", headers={"Authorization": "Bearer wrong_key"})
    assert r.status_code == 401
