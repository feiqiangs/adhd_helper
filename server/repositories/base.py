"""仓储层基类：只负责数据查询与写入，不含业务逻辑。"""
from __future__ import annotations

import json
from typing import Any

from ..db import Database


def row_to_dict(row) -> dict[str, Any]:
    return dict(row) if row is not None else {}


def dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False)


def loads(text: str | None, default):
    if not text:
        return default
    try:
        return json.loads(text)
    except (ValueError, TypeError):
        return default


class BaseRepository:
    def __init__(self, db: Database):
        self.db = db
