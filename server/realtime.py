"""WebSocket 连接管理 + 事件总线：服务端变更经此推送到 APP。

同步策略（方案 2026-12-03）：长连接为主。APP 收到 push 后按 payload.version
判断本地缓存是否过期，不一致以服务端为准重新拉取。
"""
from __future__ import annotations

import asyncio
import json
from collections import defaultdict
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect

from .logging_conf import get_logger
from .security import decode_access_token

log = get_logger(__name__)


class ConnectionManager:
    def __init__(self):
        # uid -> set[WebSocket]
        self._connections: dict[int, set[WebSocket]] = defaultdict(set)
        self._lock = asyncio.Lock()

    async def connect(self, uid: int, ws: WebSocket) -> None:
        await ws.accept()
        async with self._lock:
            self._connections[uid].add(ws)
        log.info("ws connected", extra={"user_id": uid})

    async def disconnect(self, uid: int, ws: WebSocket) -> None:
        async with self._lock:
            self._connections[uid].discard(ws)
            if not self._connections[uid]:
                self._connections.pop(uid, None)
        log.info("ws disconnected", extra={"user_id": uid})

    async def send_personal(self, uid: int, event: str, payload: dict[str, Any]) -> None:
        """向某用户所有在线连接推送事件。"""
        message = json.dumps(
            {"event": event, "payload": payload}, ensure_ascii=False
        )
        async with self._lock:
            targets = list(self._connections.get(uid, set()))
        if not targets:
            log.info("ws publish skipped (offline)", extra={"user_id": uid, "event": event})
            return
        log.info("ws publish", extra={"user_id": uid, "event": event, "targets": len(targets)})
        stale: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_text(message)
            except Exception:
                stale.append(ws)
        for ws in stale:
            await self.disconnect(uid, ws)

    def online_count(self, uid: int) -> int:
        return len(self._connections.get(uid, set()))


manager = ConnectionManager()


async def publish(uid: int, event: str, payload: dict[str, Any]) -> None:
    """由服务层调用：发布领域事件。当前同步推送，未来可换成消息队列。"""
    try:
        await manager.send_personal(uid, event, payload)
    except Exception as exc:  # 推送失败不影响主流程，APP 有兜底同步
        log.warning("ws publish failed", extra={"user_id": uid, "event": event})


async def handle_socket(ws: WebSocket) -> None:
    """WebSocket 端点处理器：握手鉴权 + 心跳 + 接收客户端消息。"""
    token = ws.query_params.get("token")
    if not token:
        await ws.close(code=4401, reason="missing token")
        return
    try:
        uid = decode_access_token(token)
    except Exception:
        await ws.close(code=4401, reason="invalid token")
        return

    await manager.connect(uid, ws)
    try:
        while True:
            raw = await ws.receive_text()
            if raw == "ping":
                await ws.send_text(json.dumps({"event": "pong"}))
            elif raw == "refresh":
                # 客户端主动请求刷新时，回一条指令让其重新拉取（轻量）
                await ws.send_text(json.dumps({"event": "refresh_needed"}))
            # 其余消息为客户端上报（如前台状态），预留
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        log.warning("ws error", extra={"user_id": uid})
    finally:
        await manager.disconnect(uid, ws)
