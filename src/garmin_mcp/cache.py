"""過去日のデータは変わらないため、ローカルにキャッシュして API 呼び出しを減らす。"""
from __future__ import annotations

import json
from typing import Any

from .config import CACHE_FILE


def _load() -> dict[str, Any]:
    if not CACHE_FILE.exists():
        return {}
    try:
        return json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def cache_get(key: str) -> Any:
    return _load().get(key)


def cache_put(key: str, value: Any) -> None:
    data = _load()
    data[key] = value
    try:
        CACHE_FILE.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
