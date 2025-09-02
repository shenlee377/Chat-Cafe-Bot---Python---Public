# AI 對話功能設定指南

## 問題：AI 無法對話，顯示錯誤訊息

如果您看到以下任何錯誤訊息：
- "抱歉，我沒有生成任何回應。"
- "AI 對話目前尚未啟用"
- "AI 對話功能無法使用"

這表示 Cloudflare Workers AI 憑證尚未設定。

## 解決方案

本專案僅支援 Cloudflare Workers AI（Cloudflare-only），請依下方步驟設定憑證。

### 完整解決：設定 Cloudflare Workers AI

如果需要完整的 AI 功能，請按照以下步驟：

### 步驟 1: 取得 Cloudflare Workers AI 憑證

1. 前往 [Cloudflare Dashboard](https://dash.cloudflare.com/)
2. 登入您的帳戶
3. 在左側選單中找到 **Workers AI**
4. 記下您的 **Account ID**（32 個字符的十六進位字串）
5. 建立 API Token：
   - 點選 "API Tokens" 
   - 點選 "Create Token"
   - 選擇 "Workers AI" 權限
   - 複製產生的 Token

### 步驟 2: 設定環境變數

有幾種方式可以設定環境變數：

#### 方法 1: Railway 部署平台（推薦）
在 Railway 的專案設定中添加環境變數：
1. 進入您的 Railway 專案
2. 點選 "Variables" 標籤
3. 添加以下變數：
   - `CLOUDFLARE_ACCOUNT_ID` = 您的 Account ID
   - `CLOUDFLARE_API_TOKEN` = 您的 API Token
   - `DISCORD_TOKEN` = 您的 Discord Bot Token
   - `DISCORD_CLIENT_ID` = 您的 Discord Client ID
   - `DISCORD_CLIENT_SECRET` = 您的 Discord Client Secret
   - `GUILD_ID` = 您的 Discord 伺服器 ID
4. 儲存後 Railway 會自動重新部署

#### 方法 2: 使用 .env 檔案（本機開發）
1. 在專案根目錄建立 `.env` 檔案
2. 添加以下內容：
```bash
# 必要的環境變數
CLOUDFLARE_ACCOUNT_ID=your_32_character_account_id_here
CLOUDFLARE_API_TOKEN=your_api_token_here
DISCORD_TOKEN=your_discord_bot_token_here
DISCORD_CLIENT_ID=your_discord_client_id_here
DISCORD_CLIENT_SECRET=your_discord_client_secret_here
GUILD_ID=your_guild_id_here
SECRET_KEY=your_secret_key_here

# 可選：指定 AI 模型（不設定則使用內建預設）
# 預設文字模型：@cf/openai/gpt-oss-120b
# 預設嵌入模型：@cf/baai/bge-m3
#CLOUDFLARE_AI_TEXT_MODEL=@cf/openai/gpt-oss-120b
#CLOUDFLARE_AI_EMBED_MODEL=@cf/baai/bge-m3
```

#### 方法 3: 系統環境變數
```bash
export CLOUDFLARE_ACCOUNT_ID="your_account_id"
export CLOUDFLARE_API_TOKEN="your_api_token"
export DISCORD_TOKEN="your_discord_token"
export DISCORD_CLIENT_ID="your_client_id"
export DISCORD_CLIENT_SECRET="your_client_secret"
export GUILD_ID="your_guild_id"

# 可選：指定 AI 模型（不設定則使用預設）
export CLOUDFLARE_AI_TEXT_MODEL="@cf/openai/gpt-oss-120b"
export CLOUDFLARE_AI_EMBED_MODEL="@cf/baai/bge-m3"
```

#### 方法 4: 其他部署平台
在您的部署平台的環境變數設定中添加所有必要變數：
- `CLOUDFLARE_ACCOUNT_ID`
- `CLOUDFLARE_API_TOKEN`
- `DISCORD_TOKEN`
- `DISCORD_CLIENT_ID`
- `DISCORD_CLIENT_SECRET`
- `GUILD_ID`

### 步驟 3: 重新啟動機器人

設定環境變數後，需要重新啟動機器人：
```bash
python bot/bot.py
```

或如果使用 Railway 等平台，重新部署即可。

### 步驟 4: 驗證設定

重新啟動後，可以使用我們的診斷工具檢查配置：

```bash
python check_ai_setup.py
```

或查看機器人日誌是否出現：
- `[AIChat] Using Cloudflare Workers AI client`

您也可以在 Discord 中使用 `/ai狀態` 指令檢查 AI 功能狀態。

## 使用 AI 功能（Discord）

設定完成後，您可以：

1. **在頻道中 @ 機器人**：`@機器人 你好嗎？`
   - 機器人會自動建立對話串（Thread）並在該串內回覆。
2. **使用斜線指令**：
   - `/ai問 <問題>` - 直接向 AI 提問（會在新對話串或目前串回覆）
   - `/ai狀態` - 檢查 AI 功能狀態與設定
   - `/ai繼續` - 接續上一則 AI 回覆
3. **情境選單（訊息右鍵）**：
   - 「用 AI 回覆這則訊息」：對選取訊息建立 AI 回覆串
4. **在 AI 對話串中直接回覆**：
   - 回覆傳送「繼續」即可請 AI 自動續寫。

### 可見輸出保證
為避免模型輸出內部工具語法或空白內容，系統會自動進行清理與二次重述，保證使用者能看到可貼上的純文字內容。

## 故障排除

### Account ID 格式錯誤
如果看到錯誤 "Invalid CLOUDFLARE_ACCOUNT_ID format"，請確認：
- Account ID 是 32 個字符的十六進位字串
- 沒有空格或特殊字符
- 格式類似：`1234567890abcdef1234567890abcdef`

### API Token 無效
如果 API 呼叫失敗：
- 確認 Token 有 Workers AI 權限
- 檢查 Token 是否已過期
- 重新產生新的 Token

### 網路連線問題
如果偶爾無法生成回應：
- 稍後再試
- 檢查網路連線
- 查看是否是 Cloudflare 服務暫時不可用

### 使用診斷工具
我們提供了方便的診斷工具來檢查 AI 配置：

```bash
# 檢查完整的 AI 配置狀態
python check_ai_setup.py
```

在 Discord 中也可以使用 `/ai狀態` 指令檢查當前狀態。

## 安全注意事項

- **絕對不要**將 API Token 或 Account ID 提交到版本控制
- 使用 `.env` 檔案並確保它在 `.gitignore` 中
- 定期旋轉 API Token
- 如果 Token 洩漏，立即在 Cloudflare Dashboard 中撤銷並重新產生

## 聯繫支援

如果按照上述步驟仍無法解決問題，請聯繫技術管理員並提供：
- 錯誤訊息的完整截圖
- 機器人日誌（隱去敏感資訊）
- 您的部署環境（本機/Railway/其他）