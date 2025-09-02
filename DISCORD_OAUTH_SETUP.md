# Discord OAuth 設定指南

## 問題描述
當您嘗試登入時收到錯誤訊息「認證過程中發生錯誤。請稍後再試。」，這通常是由於 Discord OAuth 設定不正確所導致。

## 解決方法

### 1. 設置 Discord Application

1. 前往 [Discord Developer Portal](https://discord.com/developers/applications)
2. 建立新的 Application 或選擇現有的
3. 在 **OAuth2** 頁面中：
   - 複製 **Client ID** 
   - 複製 **Client Secret**
   - 在 **Redirects** 中新增：`https://dashboard.coffeeshoptw.com/auth/callback`

### 2. 設置環境變數

在您的部署環境中設置以下環境變數：

```bash
DISCORD_CLIENT_ID=您的_Client_ID
DISCORD_CLIENT_SECRET=您的_Client_Secret
GUILD_ID=您的_Discord_伺服器_ID
DOMAIN=dashboard.coffeeshoptw.com
PRODUCTION=true
SECRET_KEY=您的_隨機_密鑰
```

### 3. 本地開發設定

如果要在本地測試，創建 `.env` 文件：

```env
DISCORD_CLIENT_ID=您的_Client_ID
DISCORD_CLIENT_SECRET=您的_Client_Secret
GUILD_ID=您的_Discord_伺服器_ID
DOMAIN=localhost:5000
PRODUCTION=false
SECRET_KEY=test_secret_key
```

### 4. 驗證設定

訪問 `https://dashboard.coffeeshoptw.com/auth/debug/config` 來檢查設定是否正確（僅在開發環境可用）。

### 5. 常見問題

- **Redirect URI 不匹配**：確保 Discord Application 中的 redirect URI 與實際域名匹配
- **缺少必要權限**：確保 Discord bot 在您的伺服器中有適當權限
- **環境變數未載入**：確保部署平台正確設置了環境變數

## 更新後的錯誤處理

現在系統會提供更具體的錯誤訊息：
- Discord OAuth 設定錯誤
- 資料庫連接失敗  
- 網路連接錯誤
- Discord API 服務不可用

這些改進將幫助您更容易診斷和解決登入問題。