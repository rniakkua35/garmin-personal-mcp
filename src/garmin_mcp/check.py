"""接続確認用 CLI:  python -m garmin_mcp.check

APIキーでトークンを取得し、プロフィールと今日のコンディション要約を表示します。
"""
from __future__ import annotations

import json

from .server import _call, _error, recovery_status
from .summarize import slim


def main() -> None:
    try:
        profile = _call(lambda c: c.get_user_profile_settings())
    except Exception as exc:  # noqa: BLE001
        print("[エラー] 接続できませんでした:", _error(exc)["error"])
        raise SystemExit(1) from exc
    print("[OK] Garmin Personal API に接続できました")
    print(json.dumps(slim(profile), ensure_ascii=False, indent=2)[:1200])
    print("\n--- 今日のコンディション要約 ---")
    try:
        print(json.dumps(recovery_status(None), ensure_ascii=False, indent=2))
    except Exception as exc:  # noqa: BLE001
        print("[警告] コンディション要約の取得に失敗:", _error(exc)["error"])


if __name__ == "__main__":
    main()
