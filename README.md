# garmin-personal-mcp

Garmin Connect の **公式 Personal API（読み取り専用）** を使い、HRV・睡眠・Body Battery・ストレス・安静時心拍・VO2max・アクティビティを
Claude（Claude Desktop / Cowork / Claude Code）から参照できるようにするローカル MCP サーバーです。

- 通信は **この PC と Garmin の間だけ**。第三者のサービスを経由しません。
- 認証は Garmin 公式の Python クライアント（[garmin-connect-personal-api-python](https://github.com/garmin/connect-personal-api-python)）を使用。パスワードは使いません。
- **読み取り専用** です。Garmin 側のデータを書き換えたり、時計へワークアウトを送ったりはしません（Personal API の仕様上できません）。

> [!NOTE]
> 個人が作ったものです。Garmin とは関係がなく、Garmin が提供・保証するものではありません。
> 「Garmin」「Garmin Connect」「Body Battery」は Garmin Ltd. またはその子会社の商標です。

## 提供する MCP ツール

| ツール | 内容 |
| --- | --- |
| `get_recovery_status(date)` | その日のコンディション要約（前夜の睡眠・HRV・Body Battery・安静時心拍・ストレス）と、練習強度の目安（通常練習OK／軽めに／休養推奨＋理由） |
| `get_hrv(start_date, end_date)` | 夜間HRVの日次サマリー（前夜平均・7日平均・ステータス・基準帯） |
| `get_sleep(start_date, end_date)` | 睡眠の日次サマリー |
| `get_sleep_detail(date)` | 指定日の睡眠の詳細 |
| `get_body_battery(start_date, end_date)` | Body Battery の日次レポート |
| `get_daily_summaries(start_date, end_date)` | 日次サマリー（安静時心拍・ストレス・歩数など） |
| `get_stress(start_date, end_date)` | ストレスの日次統計 |
| `get_vo2max(start_date, end_date)` | VO2max の推移（ランニング／自転車） |
| `list_activities(...)` / `get_activity(id)` | Garmin のアクティビティ一覧・詳細 |
| `get_heart_rate_zones()` / `get_profile_settings()` | 心拍ゾーン・プロフィール設定 |
| `raw_get(path, params)` | 上記にない GET エンドポイントを呼ぶ探索用（読み取りのみ） |

日付は `YYYY-MM-DD`。長い期間は自動で28日ごとに分割して取得し、**過去日のデータはローカルにキャッシュ**します（`data/cache.json`）。
重い時系列データは既定で省略し、`detail=true` で全量を返します。

`get_recovery_status` の練習強度の目安は、HRV のステータス・睡眠スコア・Body Battery の最高値を点数にした簡単なルールです
（`src/garmin_mcp/summarize.py` の `readiness_signal`）。医療的な判断ではありません。

## セットアップ（Windows の例）

### 0. 前提
- **Python 3.12 以上**（公式クライアントの要件）。確認: `py -3.12 --version`
- Garmin の時計のデータが Garmin Connect に同期されていること

### 1. Personal API キーを発行する（本人のみ可能）
1. Garmin Connect の **Web 版**にログインし、設定の「個人用APIキー」（<https://connect.garmin.com/app/settings/personalApiToken>）を開く
2. 有効期限を選んでキーを作成し、表示されたキーを控える（キーは作成時にしか表示されません）
3. **利用規約を確認する**：キーのページの「使用許諾条項」を読み、AI ツールから使ってよいかをご自身で判断してください

キーは**パスワードと同じ扱い**です。他人に見せたり、チャットやメモに貼ったりしないでください。

### 2. インストール
```powershell
git clone https://github.com/rniakkua35/garmin-personal-mcp.git
cd garmin-personal-mcp
py -3.12 -m venv venv
venv\Scripts\activate
pip install -e .
```

### 3. キーを設定
```powershell
copy .env.example .env
```
`.env` を開き、`GARMIN_PERSONAL_API_KEY=` の後ろに発行したキーを貼り付けて保存します。
（Garmin 公式の既定キーファイル `%USERPROFILE%\.config\garmin\connect-personal-api-key` に置いても読み込まれます）

### 4. 接続確認
```powershell
python -m garmin_mcp.check
```
`[OK] Garmin Personal API に接続できました` と今日のコンディション要約が出れば成功です。
トークンは公式クライアントが `%USERPROFILE%\.config\garmin\connect-personal-api-bearer-token.json` にキャッシュし、期限前に自動で取り直します。

### 5. Claude に登録

**Claude Desktop / Cowork**: アプリの「設定 → 開発者 → 設定を編集（Edit Config）」で `claude_desktop_config.json` を開き、
`mcpServers` の中に追記します（すでにほかのサーバーがあるときは、カンマで区切って並べます）。
`command` には、手順 2 で作った venv の `python.exe` の絶対パスを `/` 区切りで書きます。

```json
{
  "mcpServers": {
    "garmin-personal": {
      "command": "C:/path/to/garmin-personal-mcp/venv/Scripts/python.exe",
      "args": ["-m", "garmin_mcp.server"]
    }
  }
}
```
保存後、アプリを**完全終了（タスクトレイからも）→ 再起動**し、新しい会話で `garmin-personal` のツールが見えれば完了です。

**Claude Code**:
```powershell
claude mcp add garmin-personal -- "C:/path/to/garmin-personal-mcp/venv/Scripts/python.exe" -m garmin_mcp.server
```

## 注意事項
- **キーには有効期限があります。** 期限が切れたら同じページでキーを削除して作り直し、`.env` を更新してください（401/403 のエラーメッセージにも案内が出ます）。
- 回復時間・トレーニングレディネスなど一部の指標は、公式クライアントに取得方法がありません。
- 規約・仕様は Garmin により変更されることがあります。最新は [Personal API の Swagger](https://developer.garmin.com/gc-developer-program/personal/swagger-docs/) を参照してください。
- `.env` と `data/*.json`（取得したデータのキャッシュ）は `.gitignore` 済みです。フォルダーを共有・公開するときは含めないでください。

## 開発
```powershell
pip install -e ".[dev]"
pytest
```

## ライセンス
[MIT](LICENSE)
