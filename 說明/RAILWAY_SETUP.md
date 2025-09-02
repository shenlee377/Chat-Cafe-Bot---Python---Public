
# Railway Discord 機器人自動啟動設置說明（2025 現況）

## 概述
本專案已完整支援 Railway 平台自動啟動 Discord 機器人，並同時啟動 Flask Web 應用。

## 工作原理
1. `railway_start.py` 為 Railway 主啟動腳本，負責環境檢測、日誌設定、啟動 web 應用。
2. `web/app.py` 的 `run_app()` 會根據環境自動啟動 Discord 機器人（Railway 環境自動，開發環境手動）。
3. 機器人啟動採用 `start_bot_thread()`，以新線程執行 `bot/bot.py`，並記錄日誌。
4. 機器人狀態（如 starting/not_started）會同步至 Mongo 快取與 shared_config。
5. 所有日誌（web 與 bot）分開記錄於 Userfile 目錄。

## 主要檔案
- `Procfile`：Railway 啟動命令，內容為 `web: python railway_start.py`
- `railway_start.py`：自動檢測 Railway 環境，啟動 web 應用與機器人
- `web/app.py`：主 Flask 應用，包含環境檢測與自動啟動邏輯
- `bot/bot.py`：Discord 機器人主程式（唯一啟動入口）
- `test/test_railway_setup.py`：可模擬 Railway 環境並驗證自動啟動

## 使用方法
### Railway 部署
1. 設定必要環境變數（`DISCORD_TOKEN`、`SECRET_KEY` 等）
2. 推送程式碼到 Railway
3. Railway 會自動依照 `Procfile` 啟動，機器人與 web 會自動啟動
4. 可透過 `/api/environment-info` 與 `/api/bot/status` 查詢狀態

### 本地開發
1. 運行 `python run.py` 啟動 web 應用
2. 機器人需手動啟動（可用網頁介面或直接執行 `python bot/bot.py`）

### 測試環境檢測
```bash
python test/test_railway_setup.py --simulate-railway
```

## 狀態管理與日誌
- 機器人狀態同步至 Mongo 快取與 shared_config，API `/api/bot/status` 可即時查詢
- 日誌分為 web.log（Flask）與 bot.log（Discord bot），皆儲存於 Userfile 目錄
- 啟動、錯誤、狀態變更均詳細記錄

## 主要環境變數
- Railway 自動設置：`RAILWAY_ENVIRONMENT`、`RAILWAY_PROJECT_ID`、`PORT`
- 需手動設置：`DISCORD_TOKEN`、`SECRET_KEY`、其他參考 `config.py`

## 故障排除
1. 機器人無法啟動：檢查 `DISCORD_TOKEN`、權限、日誌
2. Web 無法訪問：檢查部署狀態、端口、日誌
3. 依賴問題：確認 `requirements.txt` 完整
4. 狀態與日誌：查閱 Userfile/web.log 與 API 狀態端點

## 技術細節
- 機器人以子進程（subprocess.Popen）啟動，與 web 主進程隔離
- 狀態同步採用 Mongo 快取與 shared_config，API 可即時查詢
- 支援機器人重啟、停止、狀態查詢
- 所有環境變數安全管理，錯誤與日誌完整記錄

設置已完成！您的 Discord 機器人會在 Railway 部署時自動啟動，並可即時監控狀態。
