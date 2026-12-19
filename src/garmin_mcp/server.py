"""Garmin Connect 公式 Personal API（読み取り専用）をラップするローカル MCP サーバー。

通信はこの PC と Garmin の間だけで、第三者のサービスを経由しません。
認証とトークン管理には Garmin 公式の garmin-connect-personal-api-python を使います。
"""
from __future__ import annotations

import datetime as dt
from typing import Any, Callable

from fastmcp import FastMCP
from garmin_personal_api import GarminPersonalApiClient, PersonalApiAuthenticator, resolve_api_key

from . import config
from .cache import cache_get, cache_put
from .summarize import date_chunks, merge_chunks, readiness_signal, slim, summarize_recovery

mcp = FastMCP("garmin-personal")
# すべてのツールは読み取り専用（Garmin 側のデータを変えない）。クライアントが確認なしで呼べるように宣言する
READ_ONLY = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": True}


# ---------------------------------------------------------------- 共通処理
def _today() -> str:
    return dt.date.today().isoformat()


def _date(s: str | None) -> str:
    """YYYY-MM-DD を検証して返す。未指定なら今日。"""
    if not s:
        return _today()
    return dt.date.fromisoformat(s).isoformat()


def _call(fn: Callable[[GarminPersonalApiClient], Any]) -> Any:
    """トークン（キャッシュを再利用）を取得して fn(client) を実行。401 のときだけ再取得して1回再試行。"""
    api_key = resolve_api_key()
    with PersonalApiAuthenticator() as auth:
        token = auth.obtain_token(api_key)
        with GarminPersonalApiClient(token.access_token) as client:
            try:
                return fn(client)
            except Exception as exc:  # noqa: BLE001
                if getattr(exc, "status_code", None) != 401:
                    raise
                token = auth.obtain_token(api_key, force_refresh=True)
                client.update_bearer_token(token.access_token)
                return fn(client)


def _error(exc: Exception) -> dict[str, Any]:
    code = getattr(exc, "status_code", None)
    msg = str(exc)[:300]
    hint = ""
    if code is None and "key" in msg.lower():
        hint = "（APIキーが未設定の可能性があります。.env に GARMIN_PERSONAL_API_KEY を設定してください）"
    elif code in (401, 403):
        hint = f"（APIキーの期限切れ・無効の可能性があります。{config.KEY_URL} で再発行し .env を更新してください）"
    elif code == 429:
        hint = "（リクエストが多すぎます。しばらく待ってから再実行してください）"
    return {"error": f"{type(exc).__name__}{f'({code})' if code else ''}: {msg}{hint}"}


def _range_fetch(name: str, start: str, end: str, method: str, detail: bool) -> Any:
    """日付範囲の取得。28日ごとに分割し、過去の区間はローカルキャッシュを使う。"""
    start, end = _date(start), _date(end)
    today = _today()
    parts = []
    for cs, ce in date_chunks(start, end, config.CHUNK_DAYS):
        key = f"{name}:{cs}:{ce}"
        cached = cache_get(key) if ce < today else None
        if cached is not None:
            parts.append(cached)
            continue
        data = _call(lambda c, cs=cs, ce=ce: getattr(c, method)(cs, ce))
        if ce < today and data is not None:
            cache_put(key, data)
        parts.append(data)
    return slim(merge_chunks(parts), detail)


def recovery_status(date: str | None = None) -> dict[str, Any]:
    """前夜の睡眠・HRV・Body Battery・日次サマリーを取得して要約し、練習強度シグナルを付ける。"""
    d = _date(date)
    errors: list[str] = []

    def run(c: GarminPersonalApiClient) -> dict[str, Any]:
        errors.clear()
        out: dict[str, Any] = {}
        calls = {
            "sleep": lambda: c.get_daily_sleep(d),
            "hrv": lambda: c.get_daily_hrv(d),
            "body_battery": lambda: c.get_daily_body_battery(d, d),
            "daily": lambda: c.get_daily_summaries(d, d),
        }
        for name, f in calls.items():
            try:
                out[name] = f()
            except Exception as exc:  # noqa: BLE001
                if getattr(exc, "status_code", None) == 401:
                    raise
                out[name] = None
                errors.append(f"{name}: {_error(exc)['error']}")
        return out

    raw = _call(run)
    summary = summarize_recovery(d, raw.get("sleep"), raw.get("hrv"), raw.get("body_battery"), raw.get("daily"))
    summary["signal"] = readiness_signal(summary)
    if errors:
        summary["partial_errors"] = errors
    return summary


# ---------------------------------------------------------------- MCP ツール（すべて読み取り専用）
@mcp.tool(annotations=READ_ONLY)
def get_recovery_status(date: str | None = None) -> dict[str, Any]:
    """指定日（YYYY-MM-DD、既定は今日）のコンディション要約。

    前夜の睡眠（合計・深い・浅い・REM・覚醒・スコア）、夜間HRV（前夜平均・7日平均・ステータス・基準帯）、
    Body Battery（最高・最低・最新・充電/消費）、安静時心拍、平均ストレスと、
    練習強度の目安シグナル（通常練習OK／軽めに／休養推奨、理由つき）を返す。"""
    try:
        return recovery_status(date)
    except Exception as exc:  # noqa: BLE001
        return _error(exc)


@mcp.tool(annotations=READ_ONLY)
def get_hrv(start_date: str, end_date: str, detail: bool = False) -> Any:
    """期間（YYYY-MM-DD）の夜間HRVの日次サマリー（前夜平均・7日平均・ステータス・基準帯）。"""
    try:
        return _range_fetch("hrv", start_date, end_date, "get_daily_hrv_summaries", detail)
    except Exception as exc:  # noqa: BLE001
        return _error(exc)


@mcp.tool(annotations=READ_ONLY)
def get_sleep(start_date: str, end_date: str, detail: bool = False) -> Any:
    """期間（YYYY-MM-DD）の睡眠の日次サマリー（睡眠時間・各段階・スコアなど）。"""
    try:
        return _range_fetch("sleep", start_date, end_date, "get_daily_sleep_summaries", detail)
    except Exception as exc:  # noqa: BLE001
        return _error(exc)


@mcp.tool(annotations=READ_ONLY)
def get_sleep_detail(date: str | None = None, detail: bool = False) -> Any:
    """指定日（既定は今日＝前夜）の睡眠の詳細。detail=True で夜間の時系列も含める。"""
    try:
        d = _date(date)
        return slim(_call(lambda c: c.get_daily_sleep(d)), detail)
    except Exception as exc:  # noqa: BLE001
        return _error(exc)


@mcp.tool(annotations=READ_ONLY)
def get_body_battery(start_date: str, end_date: str, detail: bool = False) -> Any:
    """期間（YYYY-MM-DD）の Body Battery の日次レポート（充電・消費など）。"""
    try:
        return _range_fetch("body_battery", start_date, end_date, "get_daily_body_battery", detail)
    except Exception as exc:  # noqa: BLE001
        return _error(exc)


@mcp.tool(annotations=READ_ONLY)
def get_daily_summaries(start_date: str, end_date: str, detail: bool = False) -> Any:
    """期間（YYYY-MM-DD）の日次サマリー（安静時心拍・ストレス・歩数・Body Battery など）。"""
    try:
        return _range_fetch("daily", start_date, end_date, "get_daily_summaries", detail)
    except Exception as exc:  # noqa: BLE001
        return _error(exc)


@mcp.tool(annotations=READ_ONLY)
def get_stress(start_date: str, end_date: str, detail: bool = False) -> Any:
    """期間（YYYY-MM-DD）のストレスの日次統計。"""
    try:
        return _range_fetch("stress", start_date, end_date, "get_daily_stress", detail)
    except Exception as exc:  # noqa: BLE001
        return _error(exc)


@mcp.tool(annotations=READ_ONLY)
def get_vo2max(start_date: str, end_date: str, detail: bool = False) -> Any:
    """期間（YYYY-MM-DD）の VO2max の推移（Garmin が推定した値。ランニングは generic、自転車は cycling）。"""
    try:
        return _range_fetch("vo2max", start_date, end_date, "get_daily_vo2_max", detail)
    except Exception as exc:  # noqa: BLE001
        return _error(exc)


@mcp.tool(annotations=READ_ONLY)
def list_activities(start_date: str | None = None, end_date: str | None = None, limit: int = 20,
                    activity_type: str | None = None, detail: bool = False) -> Any:
    """Garmin のアクティビティ一覧（新しい順・最大100件）。トレーニング効果など Garmin 独自の値を含む場合がある。"""
    try:
        kwargs: dict[str, Any] = {"start": 0, "limit": max(1, min(100, int(limit)))}
        if start_date:
            kwargs["start_date"] = _date(start_date)
        if end_date:
            kwargs["end_date"] = _date(end_date)
        if activity_type:
            kwargs["activity_type"] = activity_type
        return slim(_call(lambda c: c.search_activities(**kwargs)), detail)
    except Exception as exc:  # noqa: BLE001
        return _error(exc)


@mcp.tool(annotations=READ_ONLY)
def get_activity(activity_id: int, detail: bool = False) -> Any:
    """Garmin のアクティビティ1件の詳細。"""
    try:
        return slim(_call(lambda c: c.get_activity(int(activity_id))), detail)
    except Exception as exc:  # noqa: BLE001
        return _error(exc)


@mcp.tool(annotations=READ_ONLY)
def get_heart_rate_zones() -> Any:
    """Garmin に設定されている心拍ゾーン。"""
    try:
        return _call(lambda c: c.get_heart_rate_zones())
    except Exception as exc:  # noqa: BLE001
        return _error(exc)


@mcp.tool(annotations=READ_ONLY)
def get_profile_settings() -> Any:
    """Garmin のプロフィール設定（単位・身長・体重など）。"""
    try:
        return slim(_call(lambda c: c.get_user_profile_settings()))
    except Exception as exc:  # noqa: BLE001
        return _error(exc)


@mcp.tool(annotations=READ_ONLY)
def raw_get(path: str, params: dict[str, Any] | None = None, detail: bool = False) -> Any:
    """読み取り専用の探索用ツール。Personal API の任意の GET エンドポイントを呼ぶ。

    path は '/' から始まる相対パス（例: /hrv-service/hrv/2026-12-19）。
    利用可能なエンドポイントは Swagger（README 参照）を確認すること。"""
    if not path.startswith("/") or "://" in path or ".." in path:
        return {"error": "path は '/' から始まる相対パスで指定してください（例: /hrv-service/hrv/2026-12-19）"}
    try:
        return slim(_call(lambda c: c.get(path, params=params or None)), detail)
    except Exception as exc:  # noqa: BLE001
        return _error(exc)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
