# 環境變數大全（Env Vars）

本專案嚴格以環境變數讀取機密與設定，請勿將任何金鑰、Token 寫入程式碼或提交到 Git。

> 重要：上線前請確認所有必要變數都已設定，且本機 `.env` 不應提交（已在 .gitignore）。

## 必要（核心功能）

- DISCORD_TOKEN：Discord Bot Token
- SECRET_KEY：Flask/Session 等用途的站台密鑰（請用長亂數）

## OAuth / 平台整合

- DISCORD_CLIENT_ID / DISCORD_CLIENT_SECRET：Discord OAuth2
- SPOTIFY_CLIENT_ID / SPOTIFY_CLIENT_SECRET：Spotify OAuth（非串流播放，只做控制與清單）

## AI（Cloudflare Workers AI）

- CLOUDFLARE_ACCOUNT_ID
- CLOUDFLARE_API_TOKEN
- 可選：CLOUDFLARE_API_BASE、CLOUDFLARE_AI_TEXT_MODEL、CLOUDFLARE_AI_EMBED_MODEL

## iCashPay（金流）

優先以環境變數提供；若本機以 `payment/key.txt` 測試，請勿提交真實金鑰。

- ICASH_MID
- ICASH_AES_KEY
- ICASH_AES_IV
- ICASH_AES_KEY_ID（對應 X-iCP-EncKeyID）
- ICASH_PAY_ORDER_URL（正式：https://payment.icashpay.com.tw/api/order）
- ICASH_PAY_SIMULATE（true/false）

## PayPal（可選）

- PAYPAL_CLIENT_ID
- PAYPAL_CLIENT_SECRET
- 可選：PAYPAL_WEBHOOK_ID、PAYPAL_API_BASE

## 2FA / 加密

- TWOFA_FERNET_KEY：以 `cryptography.fernet.Fernet.generate_key()` 產生。

## 安全等級建議

- 高敏感：所有 Token/Client Secret/金鑰 → 僅設於部署平台或密鑰管家，不寫入檔案。
- 中敏感：非機密端點、旗標 → 可放 `.env`（勿提交）。

## 驗證方式

- `python check_ai_setup.py` 可檢查 Cloudflare AI 設定是否齊全。
- 後端 /pay/icashpay/diag 與 /pay/icashpay/debug 便於檢查 iCashPay 端點與金鑰狀態（不輸出真值）。
