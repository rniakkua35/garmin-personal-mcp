from garmin_mcp.summarize import date_chunks, find, merge_chunks, readiness_signal, series_stats, slim, summarize_recovery

SLEEP = {"dailySleepDTO": {"calendarDate": "2026-12-19", "sleepTimeSeconds": 25200, "deepSleepSeconds": 5400,
                           "lightSleepSeconds": 14400, "remSleepSeconds": 5400, "awakeSleepSeconds": 900,
                           "sleepScores": {"overall": {"value": 78, "qualifierKey": "FAIR"}}},
         "sleepMovement": [{"x": 1}] * 300, "restingHeartRate": 52}
HRV = {"hrvSummary": {"calendarDate": "2026-12-19", "weeklyAvg": 61, "lastNightAvg": 60, "status": "BALANCED",
                      "baseline": {"balancedLow": 55, "balancedUpper": 68}}}
BB = [{"date": "2026-12-19", "charged": 55, "drained": 40,
       "bodyBatteryValuesArray": [[1, 30], [2, 85], [3, 62]]}]
DAILY = {"restingHeartRate": 51, "averageStressLevel": 28, "totalSteps": 9000}


def test_date_chunks():
    assert date_chunks("2026-11-01", "2026-12-19", 28) == [("2026-11-01", "2026-11-28"), ("2026-11-29", "2026-12-19")]
    assert date_chunks("2026-12-19", "2026-12-19", 28) == [("2026-12-19", "2026-12-19")]


def test_merge_chunks():
    assert merge_chunks([[1, 2], [3]]) == [1, 2, 3]
    assert merge_chunks([{"hrvSummaries": [1], "x": 1}, {"hrvSummaries": [2], "x": 2}]) == {"hrvSummaries": [1, 2], "x": 2}
    assert merge_chunks([None, {"a": 1}]) == {"a": 1}


def test_slim_and_find():
    s = slim(SLEEP)
    assert "sleepMovement" not in s and s["sleepMovement_count"] == 300
    assert find(SLEEP, "deepSleepSeconds") == 5400
    assert series_stats([[1, 30], [2, 85], [3, 62]]) == {"max": 85, "min": 30, "last": 62}


def test_summary_and_signal():
    r = summarize_recovery("2026-12-19", SLEEP, HRV, BB, DAILY)
    assert r["sleep"]["total_h"] == 7.0 and r["sleep"]["score"] == 78
    assert r["hrv"]["status"] == "BALANCED" and r["hrv"]["baseline_low"] == 55
    assert r["body_battery"]["high"] == 85 and r["daily"]["resting_hr"] == 51
    assert readiness_signal(r)["level"] == "通常練習OK"
    bad = summarize_recovery("2026-12-19", {"dailySleepDTO": {"sleepScores": {"overall": {"value": 45}}}},
                             {"hrvSummary": {"status": "LOW"}}, [{"bodyBatteryValuesArray": [[1, 20], [2, 30]]}], {})
    assert readiness_signal(bad)["level"] == "休養推奨"


def test_personal_api_daily_format():
    # Personal API の get_daily_summaries の実際の形（2026-12-19 確認）
    daily = {"data": [{"calendarDate": "2026-12-19", "movement": {"steps": {"goal": 10080, "value": 26078}},
                       "heartRate": {"minValue": 43, "maxValue": 170, "restingValue": 46},
                       "stress": {"avgLevel": 16, "maxLevel": 86},
                       "bodyBattery": {"minValue": 28, "maxValue": 100, "chargedValue": 72}}]}
    r = summarize_recovery("2026-12-19", None, None, None, daily)
    assert r["daily"] == {"resting_hr": 46, "avg_stress": 16, "steps": 26078}
    assert r["body_battery"]["high"] == 100 and r["body_battery"]["low"] == 28


def test_missing_data_is_safe():
    r = summarize_recovery("2026-12-19", None, None, None, None)
    assert r["sleep"]["total_h"] is None and readiness_signal(r)["level"] == "通常練習OK"
