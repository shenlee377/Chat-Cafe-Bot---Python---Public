# 常見問題（FAQ）

## 1) Bot 啟不動：DISCORD_TOKEN 未設置
- 現象：日誌顯示 `DISCORD_TOKEN 未設置` 或 401。
- 解法：在部署平台或本機 `.env` 設定 `DISCORD_TOKEN`，並確認 Bot 已加入伺服器。

## 2) AI 功能不可用：Cloudflare 憑證缺失
- 現象：提示缺少 `CLOUDFLARE_ACCOUNT_ID` 或 `CLOUDFLARE_API_TOKEN`。
- 解法：設置兩者，格式與權限見 AI 設定文件；可先執行 `python check_ai_setup.py`。

## 3) iCashPay 無法連線或沒有付款連結
- 現象：`/pay/icashpay/diag` 顯示 DNS/TCP 問題，或建立訂單後沒有 pay_url。
- 解法：
  - 確認 `ICASH_PAY_ORDER_URL` 正確（正式 `https://payment.icashpay.com.tw/api/order`）。
  - 環境無法連外時先用 `ICASH_PAY_SIMULATE=true` 測整體流程。
  - 本機若用 `payment/key.txt` 測試，請確保格式正確；切記不可提交真實金鑰。

## 4) PayPal 無法啟用
- 現象：API 檢查頁面顯示未設定。
- 解法：設置 `PAYPAL_CLIENT_ID` / `PAYPAL_CLIENT_SECRET`，並核對 Webhook 設置。

## 5) Spotify 授權後無法控制播放
- 現象：顯示沒有作用中裝置。
- 解法：在官方 App 或 Web 播放器先播放一次，建立作用中裝置後再嘗試控制。

## 6) 我可以把金鑰寫在程式碼裡嗎？
- 不行。請使用環境變數或安全金鑰管理；提交前務必檢查。

更多問題，請建立 Issue，記得遮蔽機密資訊。
