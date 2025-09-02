# 聊天咖啡廳 Discord Bot 專案（2025 詳細版）
![聊天咖啡廳Logo](https://www.coffeeshoptw.com/static/images/logo.png)

## 專案概述
聊天咖啡廳 Discord Bot 是一個高度模組化、功能豐富的 Discord 機器人，結合網頁後台管理系統，支援社群互動、伺服器管理、支付整合、教育場景等多元應用。

**官方連結：**
- [Discord 伺服器](https://discord.gg/VzdeVzHfxB)
- [官方網站](https://www.coffeeshoptw.com/)

---

## 目錄
1. [核心功能](#核心功能)
2. [專案結構](#專案結構)
3. [Railway 自動啟動設計](#railway-自動啟動設計)
4. [支付修復與 API](#支付修復與-api)
5. [安裝與部署](#安裝與部署)
6. [環境變數與安全](#環境變數與安全)
7. [開發協作與貢獻](#開發協作與貢獻)
8. [技術細節](#技術細節)
9. [常見問題](#常見問題)
10. [版本歷史](#版本歷史)
11. [授權協議](#授權協議)
12. [聯絡與支持](#聯絡與支持)

---

## 核心功能

### 🔊 語音頻道管理
- 自動化語音頻道創建、權限控制、活動記錄、統計分析
- 支援 Discord 角色分級、動態頻道命名

### 👤 用戶管理與資訊
- 用戶資料庫整合（MongoDB/SQLite）
- 權限分級、帳號連結、Discord OAuth2 驗證
- 支援多平台用戶資料同步

### 📢 公告與通知系統
- 自動公告、定時通知、事件提醒、可自定義模板
- 支援多頻道、多格式推送

### ⚖️ 檢舉與仲裁系統
- 完整檢舉流程、案件追蹤、管理員審核、處分記錄
- 支援 Discord 互動式表單

### 🌐 網頁後台管理
- Flask + Jinja2 網頁介面，支援伺服器狀態監控、數據圖表、遠程控制
- 管理員專屬功能、API 調試、用戶資料查詢

### 🤖 AI 對話與聊天功能（Cloudflare-only）
- 基於 Cloudflare Workers AI 的智能對話，保證可見純文字輸出（自動清理內部語法、必要時二次重述）。
- 互動方式：
   - 在頻道中 @ 機器人，會自動建立對話串並回覆。
   - 斜線指令：`/ai問 <問題>`、`/ai狀態`、`/ai繼續`。
   - 訊息右鍵「用 AI 回覆這則訊息」。
   - 在對話串中回覆「繼續」可自動續寫。
- 設定要求：需要 Cloudflare Workers AI 憑證（詳見 [AI 設定指南](AI_SETUP_GUIDE.md)）。

### 💳 支付整合
- iCashPay、PayPal、PayUNI 多支付平台整合
- 支援模擬模式（iCashPay）、正式環境、API 診斷、訂單狀態查詢

### 🏫 教育場景
- 翻轉教室、課程資料管理、筆記分享、Markdown 支援

---

## 專案結構

```
Chat-Cafe-Bot---Python/
├── bot/                  # Discord 機器人主模組
│   ├── bot.py            # 主機器人程式
│   └── cogs/             # 各功能子模組
├── web/                  # 網頁後台系統
│   ├── app.py            # Flask 主入口
│   ├── routes/           # 路由定義（支付、用戶、管理等）
│   ├── static/           # 靜態資源
│   └── templates/        # HTML模板
├── Userfile/             # 用戶資料、日誌、JSON、DB
├── bot/                  # Discord Bot 主程式 (入口: bot/bot.py)
├── railway_start.py      # Railway 專用啟動腳本
├── Procfile              # Railway 啟動命令
├── config.py             # 配置管理（環境變數、API金鑰等）
├── shared_config.py      # 進程間狀態同步
├── requirements.txt      # 依賴庫清單
├── test/                 # 測試腳本
└── ...                   # 其他輔助腳本
```

---

## Railway 自動啟動設計

- Railway 部署時，`Procfile` 會執行 `railway_start.py`，自動啟動 web 應用與 Discord 機器人。
- `web/app.py` 會根據環境變數自動判斷 Railway 平台，並以新線程啟動 `bot/bot.py`。
- 機器人狀態（如 starting/not_started）會同步至 Mongo 快取與 shared_config，API `/api/bot/status` 可即時查詢。
- 日誌分為 web.log（Flask）與 bot.log（Discord bot），皆儲存於 Userfile 目錄。
- 測試腳本 `test/test_railway_setup.py` 可模擬 Railway 環境並驗證自動啟動。

---

## 支付修復與 API

### iCashPay
- 支援模擬模式（`ICASH_PAY_SIMULATE=true`）與正式環境（`ICASH_PAY_ORDER_URL`）
- API 診斷端點 `/pay/icashpay/diag`、訂單建立 `/pay/icashpay/create`、狀態查詢 `/pay/icashpay/status_json/<order_no>`、模擬支付完成 `/pay/icashpay/simulate_complete/<order_no>`
- Config 類別統一管理所有支付相關環境變數

### PayPal
- 智能判斷 AJAX/表單請求，回傳 JSON 或重導向
- 完善錯誤處理，API 診斷與測試腳本

### PayUNI
- 採用與 NewebPay 類似的 AES/CBC + SHA256 雜湊驗證流程
- 支援多元付款（信用卡 / WebATM / ATM / 超商 / Apple Pay 依商家開通）
- 透過 `/pay/payuni/debug` 檢查金鑰設定，`PAYUNI_HASH_KEY`、`PAYUNI_HASH_IV`、`PAYUNI_MERCHANT_ID`

---

## 安裝與部署

### 系統需求
- Python 3.8+
- Discord.py 2.3.2+
- Flask 2.0+
- MongoDB/SQLite
- 其他依賴見 requirements.txt

### 安裝步驟
1. **克隆專案並安裝依賴**
   ```bash
   git clone https://github.com/shenlee377/Chat-Cafe-Bot---Python.git
   cd Chat-Cafe-Bot---Python
   pip install -r requirements.txt
   ```
2. **配置設定**
   - Discord Developer Portal 創建應用並獲取 Bot Token
   - 更新 config.py 或設置環境變數
   - 設定 iCashPay/PayPal/PayUNI 金鑰
3. **初始化資料庫**
   - 目前以 MongoDB 為主；舊 SQLite 初始化腳本已移除（參見 `LEGACY_SQLITE_REMOVAL.md`）。
4. **啟動應用**
   ```bash
   python run.py
   ```

### Railway 部署
1. 設定必要環境變數（`DISCORD_TOKEN`、`SECRET_KEY`、`ICASH_PAY_SIMULATE` 等）
2. 推送程式碼到 Railway
3. Railway 會自動依照 `Procfile` 啟動，機器人與 web 會自動啟動
4. 可透過 `/api/environment-info` 與 `/api/bot/status` 查詢狀態

### Docker 部署
```bash
docker build -t chat-cafe-bot .
docker run -d -p 5000:5000 --name cafe-bot chat-cafe-bot
```

---

## 環境變數與安全

### 主要環境變數
- `DISCORD_TOKEN`：Discord 機器人金鑰
- `SECRET_KEY`：Flask 應用密鑰
- **`CLOUDFLARE_ACCOUNT_ID`**：Cloudflare Workers AI 帳戶 ID（AI 對話功能必需）
- **`CLOUDFLARE_API_TOKEN`**：Cloudflare Workers AI API Token（AI 對話功能必需）
- `ICASH_PAY_SIMULATE`：iCashPay 模擬模式
- `ICASH_PAY_ORDER_URL`：iCashPay 正式 API
- `PAYPAL_CLIENT_ID`、`PAYPAL_CLIENT_SECRET`：PayPal 金鑰
- `RAILWAY_ENVIRONMENT`、`RAILWAY_PROJECT_ID`、`PORT`：Railway 平台自動設置

### AI 對話功能設定
如果您看到 "AI 對話功能無法使用" 或類似錯誤訊息，請參考 [AI 設定指南](AI_SETUP_GUIDE.md) 進行 Cloudflare Workers AI 憑證設定。

**快速設定步驟：**
1. 前往 [Cloudflare Dashboard](https://dash.cloudflare.com/)
2. 取得 Account ID 和建立 API Token
3. 設定環境變數 `CLOUDFLARE_ACCOUNT_ID` 和 `CLOUDFLARE_API_TOKEN`
4. 重新啟動機器人

**可選模型環境變數（已內建預設）：**
- `CLOUDFLARE_AI_TEXT_MODEL` 預設為 `@cf/openai/gpt-oss-120b`
- `CLOUDFLARE_AI_EMBED_MODEL` 預設為 `@cf/baai/bge-m3`

您可以在 `.env` 明確指定（可選）：

```bash
# AI 模型（可選，若不設定將使用預設值）
CLOUDFLARE_AI_TEXT_MODEL=@cf/openai/gpt-oss-120b
CLOUDFLARE_AI_EMBED_MODEL=@cf/baai/bge-m3
```

### 安全建議
- 所有敏感金鑰請以環境變數或 .env 管理，勿直接寫入程式碼
- 日誌與資料庫檔案皆儲存於 Userfile 目錄，建議定期備份

---

## 開發協作與貢獻

1. Fork 本專案
2. 創建功能分支 (`git checkout -b feature/your-feature`)
3. 提交變更 (`git commit -m 'Add feature'`)
4. 推送到分支 (`git push origin feature/your-feature`)
5. 開啟 Pull Request
6. 參與討論、測試、文件撰寫

---

## 技術細節

- Discord.py 2.3.2+，支援所有新 Discord API
- Flask 2.0+，Jinja2 模板引擎
- 主要使用 MongoDB（SQLite 已淘汰；僅保留遷移腳本於 scripts/ 供歷史資料轉換）
- 多進程/多線程設計，web 與 bot 隔離
- 日誌分離（web.log、bot.log），狀態同步（shared_config、Mongo 快取）
- 支援多平台部署（Railway、Docker、Heroku、本地）
- 完善 API 診斷、測試腳本、錯誤處理

---

## 常見問題

### Q1. Railway 部署後機器人未啟動？
- 檢查 `DISCORD_TOKEN` 是否正確
- 檢查日誌（Userfile/web.log、bot.log）
- 使用 `/api/bot/status` 查詢狀態

### Q2. iCashPay/PayPal API 無法連線？
- 檢查 API 網址、金鑰、環境變數
- 使用 `/pay/icashpay/diag`、`/pay/paypal/diag` 端點診斷

### Q3. AI 對話功能無法使用？顯示"AI 對話功能無法使用"？
- **原因**：未設定 Cloudflare Workers AI 憑證
- **解決方案**：
  1. 參考 [AI 設定指南](AI_SETUP_GUIDE.md) 完整設定教學
  2. 設定環境變數：`CLOUDFLARE_ACCOUNT_ID` 和 `CLOUDFLARE_API_TOKEN`
  3. 重新啟動機器人
- **取得憑證**：前往 [Cloudflare Dashboard](https://dash.cloudflare.com/) → Workers AI

### Q4. 本地開發如何啟動機器人？
- 執行 `python bot/bot.py` 或使用網頁後台啟動

---

## 版本歷史

- v1.0.0 - 初始版本發布
- v1.1.0 - 添加網頁後台管理功能
- v1.2.0 - 增強語音頻道管理功能
- v1.3.0 - 添加檢舉系統
- v2.0.0 - 重構核心架構，提升性能和穩定性
- v2.4.0 - Railway 自動啟動、支付修復、API 診斷、技術文件全面更新

---

## 授權協議

本專案基於 MIT 授權 - 詳見 [LICENSE](LICENSE) 文件

---

## 聯絡與支持

- Discord: [聊天咖啡廳](https://discord.gg/VzdeVzHfxB)
- 網站: [www.coffeeshoptw.com](https://www.coffeeshoptw.com)
- Email: contact@coffeeshoptw.com

---

Made with ❤️ by 聊天咖啡廳團隊

# 聊天咖啡廳 Discord Bot 專案（2025 現況）

![聊天咖啡廳Logo](https://www.coffeeshoptw.com/static/images/logo.png)

## 專案概述
聊天咖啡廳 Discord Bot 是一個功能豐富的 Discord 機器人，結合網頁後台管理，支援 Railway 自動啟動、iCashPay/PayPal 修復、MongoDB/Mongo快取、完整 API 與多平台部署。

**官方連結：**
- [Discord 伺服器](https://discord.gg/VzdeVzHfxB)
- [官方網站](https://www.coffeeshoptw.com/)

## 主要功能
- Discord 語音頻道自動管理、權限分級
- 用戶資料庫、檢舉仲裁、公告通知
- 網頁後台管理、即時狀態監控、數據統計
- 智能聊天互動、活動安排、教育模組
- iCashPay/PayPal 支付整合，支援模擬與正式環境
- API 端點：/api/bot/status、/api/environment-info、/pay/icashpay/* 等

## 專案結構
```
Chat-Cafe-Bot---Python/
├── bot/                      # Discord 機器人主程式 (bot.py)
├── bot/                      # 機器人主程式與功能模組
├── web/                      # 網頁後台系統
│   ├── app.py                # Flask 主入口，支援 Railway 自動啟動
│   ├── routes/               # 路由與 API 定義
│   └── templates/            # HTML 模板
├── Userfile/                 # 用戶資料、日誌、狀態快取
├── railway_start.py          # Railway 專用啟動腳本
├── Procfile                  # Railway 啟動命令
├── config.py                 # 配置管理，支援環境變數
├── requirements.txt          # 依賴庫清單
├── test/                     # 測試腳本
└── README.md                 # 專案說明
```

## 安裝與部署
### 系統需求
- Python 3.8+
- discord.py 2.3+
- Flask 2.0+
- MongoDB（推薦）或 SQLite
- 其他依賴見 requirements.txt

### 安裝步驟
```bash
git clone https://github.com/shenlee377/Chat-Cafe-Bot---Python.git
cd Chat-Cafe-Bot---Python
pip install -r requirements.txt
```

### 配置設定
- Discord Developer Portal 申請 Bot 並取得 Token
- 設定 config.py 或環境變數（如 DISCORD_TOKEN, SECRET_KEY, ICASH_PAY_ORDER_URL 等）
- 參考 railway-env-setup.md、RAILWAY_SETUP.md 取得支付/部署相關設定

### 啟動方式
- 本地開發：
   ```bash
   python run.py
   ```
- Railway 部署：
   1. 設定環境變數
   2. 推送程式碼
   3. Railway 會自動啟動 Discord 機器人與 Web 應用

### 主要 API 端點
- `/api/bot/status`：查詢機器人狀態
- `/api/environment-info`：查詢環境資訊
- `/pay/icashpay/diag`、`/pay/icashpay/create`、`/pay/icashpay/simulate_complete/<order_no>`：iCashPay 支付測試與診斷
- `/pay/paypal/*`：PayPal 支付整合

## 特色與修復
- 支援 Railway 平台自動啟動（railway_start.py, Procfile, web/app.py）
- iCashPay/PayPal 支付修復，模擬/正式環境切換
- 路徑、日誌、狀態快取全面修正，支援多平台
- MongoDB/Mongo快取整合，狀態同步與高效查詢
- 完整測試腳本（test/test_railway_setup.py）

## 貢獻與協作
歡迎社群參與開發！請 Fork 專案、建立分支、提交 PR。

## 授權協議
MIT License - 詳見 LICENSE

## 聯絡與支持
- Discord: [聊天咖啡廳](https://discord.gg/VzdeVzHfxB)
- 網站: [www.coffeeshoptw.com](https://www.coffeeshoptw.com)
- Email: contact@coffeeshoptw.com

---
Made with ❤️ by 聊天咖啡廳團隊
