# Railway 部署設定指南

本指南協助您在 Railway 平台上正確設定 AI 對話功能。

## 環境變數設定

在 Railway 專案中，請按照以下步驟設定環境變數：

### 1. 進入 Railway 專案設定
- 登入 Railway 控制台
- 選擇您的專案
- 點擊 "Variables" 或"環境變數" 頁籤

### 2. 設定 Cloudflare Workers AI 憑證

**CLOUDFLARE_ACCOUNT_ID**
- 值: 您的 32 位 Cloudflare Account ID
- 例如: `a1b2c3d4e5f67890abcdef1234567890`

**CLOUDFLARE_API_TOKEN**
- 值: 具有 Workers AI 權限的 API Token
- 確保此 Token 有 "Cloudflare Workers:Edit" 權限

### 3. 注意事項

- 本專案僅支援 Cloudflare Workers AI，請務必設定 CLOUDFLARE_ACCOUNT_ID 與 CLOUDFLARE_API_TOKEN。

## 常見問題

### Q: 已設定憑證但仍使用模擬 AI
**A:** 請確認 CLOUDFLARE_ACCOUNT_ID / CLOUDFLARE_API_TOKEN 是否正確、無多餘空白與引號，且 Token 權限足夠。

### Q: 如何驗證設定是否正確
**A:** 部署後，在 Discord 中使用 `/ai狀態` 指令檢查設定狀態。

### Q: API 憑證格式錯誤
**A:** 確保：
- Account ID 是 32 位十六進制字串 (a-f, 0-9)
- API Token 沒有多餘的空格或引號
- 憑證來自正確的 Cloudflare 帳戶

## 部署流程

1. 設定所有必要的環境變數
2. 觸發重新部署 (或推送新的 commit)
3. 部署完成後，使用 `/ai狀態` 驗證設定
4. 測試 AI 對話功能

## 除錯工具

如果遇到問題，可以使用以下指令除錯：

### Discord 中
```
/ai狀態
```
顯示目前 AI 設定狀態和連接資訊。

### 本地除錯
```bash
python check_ai_setup.py
```
詳細檢查設定並提供修正建議。

## 環境變數範例

```bash
# Discord 設定 (必要)
DISCORD_TOKEN=你的Discord機器人權杖
DISCORD_CLIENT_ID=你的Discord應用程式ID
GUILD_ID=你的Discord伺服器ID

# Cloudflare Workers AI (AI功能必要)
CLOUDFLARE_ACCOUNT_ID=a1b2c3d4e5f67890abcdef1234567890
CLOUDFLARE_API_TOKEN=你的Cloudflare_API_Token

# 僅支援 Cloudflare Workers AI

# 其他設定...
PRODUCTION=true
```

## 支援

如果設定後仍有問題，請檢查：

1. Railway 部署日誌中是否有錯誤訊息
2. 使用 `/ai狀態` 指令查看詳細狀態
3. 確認 Cloudflare API Token 權限設定正確
4. 確認 Account ID 格式正確

設定完成後，您就可以在 Discord 中使用 `@bot` 或 AI 相關指令進行對話了！