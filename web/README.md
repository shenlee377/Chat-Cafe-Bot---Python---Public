# 網頁後台系統

這個目錄包含聊天咖啡廳 Discord Bot 的網頁後台管理系統，使用 Flask 框架開發。後台系統提供了圖形化介面，讓管理員可以輕鬆地管理 Discord 機器人、用戶資料、檢舉案件和語音頻道等功能。

## 目錄結構

```
web/
├── app.py                 # 網站主程序入口
├── decorators.py          # 自定義裝飾器（如權限控制）
├── shared_config.py       # 共享配置文件
├── routes/                # 路由模組目錄
│   ├── __init__.py        # 路由初始化文件
│   ├── admin.py           # 管理員面板路由
│   ├── auth.py            # 身份驗證路由
│   ├── files.py           # 文件管理路由
│   ├── reports.py         # 檢舉系統路由
│   ├── user.py            # 用戶管理路由
│   └── voice.py           # 語音頻道管理路由
├── static/                # 靜態資源目錄
│   ├── css/               # 樣式表文件
│   ├── js/                # JavaScript 文件
│   └── img/               # 圖片資源
└── templates/             # HTML 模板目錄
    ├── admin/             # 管理面板模板
    ├── auth/              # 身份驗證模板
    ├── common/            # 共用組件模板
    ├── reports/           # 檢舉系統模板
    ├── user/              # 用戶管理模板
    └── voice/             # 語音頻道管理模板
```

## 主要功能

### 1. 用戶驗證與授權

- Discord OAuth2 整合登入
- 多層級權限控制系統
- 安全的 Session 管理
- CSRF 保護

### 2. 管理員儀表板

- 伺服器狀態即時監控
- 用戶活動分析與統計
- 系統日誌查看器
- 機器人設定管理

### 3. 檢舉案件管理

- 檢舉案件列表與搜索
- 詳細案件查看介面
- 案件處理與結果記錄
- 檢舉統計與趨勢分析

### 4. 語音頻道管理

- 語音頻道狀態監控
- 語音頻道設置修改
- 用戶語音活動記錄
- 語音頻道使用統計

### 5. 用戶管理

- 用戶資料查詢與編輯
- 用戶權限設置
- 用戶活動記錄查詢
- 帳號連結與驗證管理

## 技術架構

- **後端框架**: Flask 2.0+
- **模板引擎**: Jinja2
- **資料庫**: SQLite (通過父目錄的資料庫文件)
- **前端框架**: Bootstrap 5
- **JavaScript 庫**: jQuery, Chart.js
- **API 整合**: Discord API, OAuth2

## 開發指南

### 環境設置

確保您已經安裝了所有依賴：

```bash
pip install flask flask-session flask-cors werkzeug requests discord.py
```

### 運行開發伺服器

```bash
python web/app.py
```

或從專案根目錄：

```bash
python run.py
```

### 新增路由模組

1. 在 `routes/` 目錄下創建新的路由文件 (例如 `new_feature.py`)
2. 實現路由邏輯和視圖函數
3. 在 `routes/__init__.py` 中註冊新模組

### 安全性考量

- 所有表單都需要實現 CSRF 保護
- 敏感操作需要重新驗證用戶身份
- API 端點需實現速率限制
- 日誌不應包含敏感用戶資訊

## 部署說明

### 生產環境配置

1. 確保將 `debug=False` 設置在生產環境中
2. 使用環境變數存儲敏感資訊
3. 設置適當的 CORS 策略
4. 配置 HTTPS 以保護敏感資料傳輸

### Railway 部署指南

本專案可以部署到 Railway 雲平台：

1. 在 Railway 儀表板中建立新專案，選擇從 GitHub 倉庫部署
2. 設定必要的環境變數：
   - `DISCORD_TOKEN`：Discord Bot 令牌
   - `DISCORD_CLIENT_ID`：Discord OAuth2 客戶端 ID
   - `DISCORD_CLIENT_SECRET`：Discord OAuth2 客戶端密鑰
   - `SECRET_KEY`：Flask 應用程式的密鑰
   - `PRODUCTION`：設為 `true`
3. 部署後，Railway 會自動生成一個公開 URL（記下此 URL）
4. 在 Discord 開發者門戶中更新 OAuth2 重定向 URL

### 整合 Cloudflare

本專案設計為可與 Cloudflare 一起使用，以提供額外的安全保護和性能優化：

1. 在 Cloudflare 儀表板中添加您的網站
2. 在 Workers & Pages 區域創建新的 Worker
3. 將 `cloudflare_worker.js` 代碼複製到 Worker 中，設置 `BACKEND_URL` 為您的 Railway URL
4. 確保 SSL/TLS 設置為 "Full" 或 "Full (Strict)"
5. 在 Worker 的 "Triggers" 標籤中添加自訂域名（如 dashboard.coffeeshoptw.com）
6. 啟用 Cloudflare 的安全功能 (WAF, Bot Management)

## 故障排除

常見問題及解決方案：

1. **Flask 應用無法啟動**
   - 檢查端口 5000 是否被佔用
   - 確認 Python 環境中已安裝所有依賴

2. **無法連接到 Discord 機器人**
   - 確認 Bot Token 是否正確
   - 檢查 `shared_config.py` 中的配置

3. **用戶無法登入**
   - 確認 OAuth2 設置是否正確
   - 檢查回調 URL 是否正確設置

4. **資料庫連接錯誤**
   - 確認資料庫文件路徑是否正確
   - 檢查資料庫文件權限