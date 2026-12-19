"""設定とパス解決。

APIキーは次の順で探します（Garmin 公式クライアントの resolve_api_key() の仕様）:
  1. 環境変数 GARMIN_PERSONAL_API_KEY（このプロジェクトの .env から読み込み）
  2. 公式の既定キーファイル  %USERPROFILE%\\.config\\garmin\\connect-personal-api-key
"""
from __future__ import annotations

from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
DATA_DIR.mkdir(exist_ok=True)
CACHE_FILE = DATA_DIR / "cache.json"

KEY_URL = "https://connect.garmin.com/app/settings/personalApiToken"
SWAGGER_URL = "https://developer.garmin.com/gc-developer-program/personal/swagger-docs/"

# 日付範囲の取得はこの日数ごとに分割する（API側の範囲制限に備えた安全策）
CHUNK_DAYS = 28

# .env の値を環境変数として読み込む（既存の環境変数は上書きしない）
load_dotenv(PROJECT_ROOT / ".env", override=False)
