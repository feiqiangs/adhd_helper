"""WebSocket 长连接端点。"""
from __future__ import annotations

from fastapi import APIRouter, WebSocket

from ..realtime import handle_socket

router = APIRouter(tags=["ws"])


@router.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await handle_socket(ws)
