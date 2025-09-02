# Railway Discord 機器人自動啟動設置 - 完成報告

## ✅ 設置完成

您的項目現在已經配置為在 Railway 伺服器上啟動時自動啟動 Discord 機器人。

## 🔧 已實施的修改

### 1. **Procfile** 更新
```
web: python railway_start.py
```
- 修改為使用專用的 Railway 啟動腳本

### 2. **railway_start.py** - 新建

# Railway Discord 機器人自動啟動設計 - 完整現況報告

## ✅ 自動啟動設計現況
本專案已完整支援 Railway 平台自動啟動 Discord 機器人，並同時啟動 Flask Web 應用。

## 🔧 關鍵設計與程式現況

### 1. Procfile 設定
```
web: python railway_start.py
```
Railway 以 `railway_start.py` 為主啟動腳本，確保自動啟動。

### 2. railway_start.py
- 自動檢測 Railway 環境（`RAILWAY_ENVIRONMENT`、`RAILWAY_PROJECT_ID`）
- 設定日誌、工作目錄、環境變數
- 匯入並啟動 `web/app.py` 的 `run_app()`，自動啟動 Discord 機器人與 Web 服務

### 3. web/app.py
- 以 `run_app()` 為主入口，根據環境自動啟動 Discord 機器人（Railway 環境自動，開發環境手動）
- 機器人啟動採用 `start_bot_thread()`，以新線程執行 `bot/bot.py`，並記錄日誌
- 機器人狀態（如 starting/not_started）會同步至 Mongo 快取與 shared_config
- Web 日誌與機器人日誌分開記錄於 Userfile 目錄

### 4. 測試與調試
- `test/test_railway_setup.py` 可模擬 Railway 環境並驗證自動啟動
- `/api/environment-info`、`/api/bot/status` 提供即時環境與機器人狀態查詢
- `RAILWAY_SETUP.md` 詳細記錄設置流程

### 5. 錯誤處理與日誌
- 所有啟動、錯誤、狀態變更均記錄於 Userfile/web.log
- 機器人啟動失敗會記錄詳細錯誤並更新狀態

## 🚀 Railway 部署流程
1. 設定必要環境變數（`DISCORD_TOKEN`、`SECRET_KEY` 等）
2. 部署程式碼至 Railway
3. 檢查日誌與 `/api/bot/status` 確認機器人已啟動

## 📋 主要環境變數
- Railway 自動設置：`RAILWAY_ENVIRONMENT`、`RAILWAY_PROJECT_ID`、`PORT`
- 需手動設置：`DISCORD_TOKEN`、`SECRET_KEY`、其他參考 `config.py`

## 🧪 測試與驗證
### 本地測試
```bash
python test/test_railway_setup.py --simulate-railway
python railway_start.py
```
### Railway 部署後
1. 訪問 `/api/environment-info` 檢查環境
2. 訪問 `/api/bot/status` 檢查機器人狀態
3. 查看 Railway 日誌確認啟動

## 🔍 故障排除
1. 機器人無法連接：檢查 `DISCORD_TOKEN`、權限
2. Web 無法訪問：檢查部署狀態、端口
3. 依賴問題：確認 `requirements.txt` 完整
4. 日誌與狀態：查閱 Userfile/web.log 與 API 狀態端點

## 🎯 下一步
1. 配置環境變數
2. 部署應用
3. 驗證機器人與 Web 功能
4. 監控 `/api/bot/status` 與日誌

## 📝 重要提醒
- 本地開發：機器人需手動啟動
- Railway 部署：機器人自動啟動
- 狀態同步：機器人狀態透過 Mongo 快取與 shared_config 共享
- 日誌記錄：所有重要事件皆記錄於 Userfile/web.log

設置已完成！您的 Discord 機器人會在 Railway 部署時自動啟動，並可即時監控狀態。
   - 確認機器人權限設置
