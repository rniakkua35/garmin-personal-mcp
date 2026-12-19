"""Garmin Personal API のレスポンスを AI コーチ向けに軽量化・要約する純粋関数（外部依存なし）。

API のレスポンス構造は Swagger の定義に従いますが、細部のネストが変わっても壊れにくいよう、
キー名でネストを横断検索する find() を使って値を取り出します。
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

# 秒〜分単位の時系列など、AI に渡すには重すぎる配列。既定では件数だけ残して省く。
HEAVY_KEYS = {
    "sleepMovement", "sleepLevels", "sleepRestlessMoments", "sleepHeartRate", "sleepStress",
    "sleepBodyBattery", "sleepSpO2", "sleepRespiration", "hrvReadings", "hrvData",
    "wellnessEpochRespirationDataDTOList", "wellnessEpochRespirationAveragesList",
    "bodyBatteryValuesArray", "bodyBatteryValueDescriptorDTOList", "heartRateValues",
    "heartRateValueDescriptors", "stressValuesArray", "stressValueDescriptorsDTOList",
    "breathingDisruptionData",
}
MAX_LIST = 120


def slim(obj: Any, detail: bool = False) -> Any:
    """重い時系列を省き、長すぎる配列を切り詰める。detail=True なら元のまま返す。"""
    if detail:
        return obj
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            if k in HEAVY_KEYS:
                if isinstance(v, list):
                    out[k + "_count"] = len(v)
                continue
            out[k] = slim(v)
        return out
    if isinstance(obj, list):
        if len(obj) > MAX_LIST:
            return [slim(x) for x in obj[:MAX_LIST]] + [{"_truncated": len(obj) - MAX_LIST}]
        return [slim(x) for x in obj]
    return obj


def find(obj: Any, key: str, default: Any = None) -> Any:
    """ネストされた dict/list を浅い順に探し、最初に見つかった key の値（None 以外）を返す。"""
    queue = [obj]
    while queue:
        cur = queue.pop(0)
        if isinstance(cur, dict):
            if cur.get(key) is not None:
                return cur[key]
            queue.extend(cur.values())
        elif isinstance(cur, list):
            queue.extend(cur)
    return default


def dig(obj: Any, *keys: str) -> Any:
    """find() を順に適用してネストをたどる。例: dig(daily, "heartRate", "restingValue")"""
    for k in keys:
        obj = find(obj, k)
        if obj is None:
            return None
    return obj


def series_stats(values: Any) -> dict[str, float] | None:
    """[[timestamp, level], ...] または [level, ...] から最高・最低・最新を返す。"""
    nums: list[float] = []
    for v in values or []:
        if isinstance(v, (list, tuple)) and len(v) >= 2 and isinstance(v[1], (int, float)):
            nums.append(v[1])
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            nums.append(v)
    if not nums:
        return None
    return {"max": max(nums), "min": min(nums), "last": nums[-1]}


def _hours(sec: Any) -> float | None:
    return round(sec / 3600, 2) if isinstance(sec, (int, float)) and not isinstance(sec, bool) else None


def date_chunks(start: str, end: str, days: int) -> list[tuple[str, str]]:
    """[start, end] を days 日ごとの区間に分割する（両端を含む）。"""
    s, e = date.fromisoformat(start), date.fromisoformat(end)
    if e < s:
        raise ValueError("end_date は start_date 以降の日付にしてください")
    out: list[tuple[str, str]] = []
    cur = s
    while cur <= e:
        ce = min(cur + timedelta(days=days - 1), e)
        out.append((cur.isoformat(), ce.isoformat()))
        cur = ce + timedelta(days=1)
    return out


def merge_chunks(parts: list[Any]) -> Any:
    """分割取得した結果を結合する。配列は連結、辞書は配列フィールドを連結して他は最後の値を採用。"""
    parts = [p for p in parts if p is not None]
    if not parts:
        return None
    if len(parts) == 1:
        return parts[0]
    if all(isinstance(p, list) for p in parts):
        return [x for p in parts for x in p]
    if all(isinstance(p, dict) for p in parts):
        merged = dict(parts[-1])
        for k in set().union(*[p.keys() for p in parts]):
            lists = [p[k] for p in parts if isinstance(p.get(k), list)]
            if lists:
                merged[k] = [x for lst in lists for x in lst]
        return merged
    return parts


def summarize_recovery(day: str, sleep: Any, hrv: Any, body_battery: Any, daily: Any) -> dict[str, Any]:
    """前夜の睡眠・HRV・Body Battery・日次サマリーをコンディション要約にまとめる。"""
    s = find(sleep, "dailySleepDTO") or sleep or {}
    overall = find(s, "overall")
    sleep_out = {
        "total_h": _hours(find(s, "sleepTimeSeconds")),
        "deep_h": _hours(find(s, "deepSleepSeconds")),
        "light_h": _hours(find(s, "lightSleepSeconds")),
        "rem_h": _hours(find(s, "remSleepSeconds")),
        "awake_h": _hours(find(s, "awakeSleepSeconds")),
        "score": overall.get("value") if isinstance(overall, dict) else None,
        "score_label": overall.get("qualifierKey") if isinstance(overall, dict) else None,
    }
    hs = find(hrv, "hrvSummary") or {}
    base = hs.get("baseline") if isinstance(hs, dict) else None
    hrv_out = {
        "last_night_avg": find(hs, "lastNightAvg"),
        "weekly_avg": find(hs, "weeklyAvg"),
        "status": find(hs, "status"),
        "baseline_low": base.get("balancedLow") if isinstance(base, dict) else None,
        "baseline_high": base.get("balancedUpper") if isinstance(base, dict) else None,
    }
    bb_day = body_battery[0] if isinstance(body_battery, list) and body_battery else body_battery
    stats = series_stats(find(bb_day, "bodyBatteryValuesArray"))
    bb_out: dict[str, Any] = {"charged": find(bb_day, "charged"), "drained": find(bb_day, "drained")}
    if stats:
        bb_out.update({"high": stats["max"], "low": stats["min"], "latest": stats["last"]})
    else:
        # Personal API の日次サマリーは bodyBattery.{maxValue,minValue}。旧形式（bodyBatteryHighestValue など）にも対応
        bb_out.update({
            "high": dig(daily, "bodyBattery", "maxValue") or find(daily, "bodyBatteryHighestValue"),
            "low": dig(daily, "bodyBattery", "minValue") or find(daily, "bodyBatteryLowestValue"),
            "latest": find(daily, "bodyBatteryMostRecentValue"),
        })
    steps = dig(daily, "movement", "steps")
    daily_out = {
        # Personal API: heartRate.restingValue / stress.avgLevel / movement.steps.value（2026-12-19 実データで確認）
        "resting_hr": dig(daily, "heartRate", "restingValue") or find(daily, "restingHeartRate")
        or find(sleep, "restingHeartRate"),
        "avg_stress": dig(daily, "stress", "avgLevel") or find(daily, "averageStressLevel"),
        "steps": (steps.get("value") if isinstance(steps, dict) else None) or find(daily, "totalSteps"),
    }
    return {"date": day, "sleep": sleep_out, "hrv": hrv_out, "body_battery": bb_out, "daily": daily_out}


def readiness_signal(summary: dict[str, Any]) -> dict[str, Any]:
    """HRV・睡眠・Body Battery から、今日の練習強度の目安を返す（医療的判断ではない簡易ルール）。"""
    points = 0
    reasons: list[str] = []
    status = str(summary.get("hrv", {}).get("status") or "").upper()
    if status in ("LOW", "POOR"):
        points += 2
        reasons.append("HRVが基準より低い")
    elif status == "UNBALANCED":
        points += 1
        reasons.append("HRVが不安定")
    score = summary.get("sleep", {}).get("score")
    if isinstance(score, (int, float)):
        if score < 50:
            points += 2
            reasons.append("睡眠スコアが低い")
        elif score < 65:
            points += 1
            reasons.append("睡眠スコアがやや低い")
    high = summary.get("body_battery", {}).get("high")
    if isinstance(high, (int, float)):
        if high < 35:
            points += 2
            reasons.append("Body Batteryが回復しきっていない")
        elif high < 55:
            points += 1
            reasons.append("Body Batteryがやや低め")
    level = "休養推奨" if points >= 3 else ("軽めに" if points >= 1 else "通常練習OK")
    return {"level": level, "points": points, "reasons": reasons or ["大きな懸念なし"]}
