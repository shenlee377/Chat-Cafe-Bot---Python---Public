# 🚀 iCashPay 真實支付部署指南

## ✅ 已設定為真實支付模式

您的系統現在已經配置為使用真實的 iCashPay 支付：

- **API 端點**: `https://payment.icashpay.com.tw/api/order`
- **模擬模式**: `關閉` (預設 false)
- **商戶 ID**: `2507083566`

## 🔧 Railway 環境變數設定

### 必要設定（推薦）：

在您的 Railway 專案中設定以下環境變數：

```bash
# 確保使用真實支付（可選，因為已經是預設值）
ICASH_PAY_SIMULATE=false

# 指定正式環境 API（可選，因為已經是預設值）
ICASH_PAY_ORDER_URL=https://payment.icashpay.com.tw/api/order
```

### 如何設定：

1. 登入 Railway Dashboard
2. 選擇您的專案 `Chat-Cafe-Bot---Python`
3. 進入 "Variables" 標籤
4. 點擊 "New Variable"
5. 添加上述環境變數
6. 點擊 "Deploy" 重新部署

## 🧪 測試真實支付

### 1. 測試網路連接
```
GET https://dashboard.coffeeshoptw.com/pay/icashpay/diag
```

### 2. 建立真實支付訂單
```
POST https://dashboard.coffeeshoptw.com/pay/icashpay/create
Content-Type: application/json

{
  "amount": 100,
  "user_account": "test_user",
  "discord_id": "123456789"
}
```

### 3. 檢查支付流程
- 系統會向 iCashPay 正式環境發送真實請求
- 會收到真實的支付 QR Code
- 用戶可以用手機掃碼進行真實支付

## ⚠️ 重要注意事項

### 商戶帳戶確認
確保您的 iCashPay 商戶帳戶：
1. ✅ 已經通過審核並啟用
2. ✅ 商戶 ID `2507083566` 正確
3. ✅ API 金鑰有效且已啟用
4. ✅ 帳戶餘額充足（如有需要）

### API 端點確認
如果 `https://payment.icashpay.com.tw/api/order` 無法使用：
1. 聯絡 iCashPay 客服確認正確的正式環境 API 端點
2. 可能的替代端點：
   - `https://api.icashpay.com.tw/order`
   - `https://payment.icash.com.tw/api/order`

### 金鑰檔案確認
檢查 `payment/key.txt` 包含：
- ✅ 正確的商戶 ID (MID)
- ✅ 有效的 AES 加密金鑰和 IV
- ✅ 有效的 RSA 公私鑰對
- ✅ iCashPay 提供的伺服器公鑰

## 🔍 問題排除

### 如果遇到 DNS 解析錯誤：
```json
{
  "advice": "部署環境無法解析 iCashPay 網域，請檢查 DNS/網路或暫時設 ICASH_PAY_SIMULATE=true 測試整體流程。",
  "message": "iCashPay 下單錯誤 (DNS 問題)"
}
```

**解決方案**：
1. 聯絡 iCashPay 客服確認正確的 API 端點
2. 檢查 Railway 伺服器的網路連接
3. 暫時可設定 `ICASH_PAY_SIMULATE=true` 測試其他功能

### 如果遇到認證錯誤：
1. 檢查商戶 ID 是否正確
2. 檢查 RSA 私鑰是否正確
3. 檢查 AES 金鑰和 IV 是否正確
4. 聯絡 iCashPay 確認帳戶狀態

## 📊 支付流程說明

### 真實支付流程：
1. 用戶選擇金額並提交 → `POST /pay/icashpay/create`
2. 系統加密支付資料並發送到 iCashPay
3. iCashPay 回傳真實的支付 URL
4. 系統產生 QR Code 供用戶掃描
5. 用戶掃碼後跳轉到 iCashPay 支付頁面
6. 用戶完成支付後，iCashPay 發送通知到 `/pay/icashpay/notify`
7. 系統更新支付狀態並通知 Discord

### 與模擬模式的差異：
- ✅ 發送真實 API 請求到 iCashPay
- ✅ 接收真實的支付 URL
- ✅ 用戶可以進行真實支付
- ✅ 接收真實的支付完成通知
- ❌ 無法使用 `/simulate_complete` 端點

## 🎯 部署完成確認

部署完成後，檢查：

1. **配置確認**：
   ```
   GET https://dashboard.coffeeshoptw.com/pay/icashpay/debug
   ```

2. **網路診斷**：
   ```
   GET https://dashboard.coffeeshoptw.com/pay/icashpay/diag
   ```

3. **建立測試訂單**：
   ```
   POST https://dashboard.coffeeshoptw.com/pay/icashpay/create
   ```

如果所有測試都通過，您的真實 iCashPay 支付系統就可以正常使用了！

## 📞 技術支援

如果需要協助：
1. 檢查 Railway 日誌中的錯誤訊息
2. 使用診斷端點檢查系統狀態
3. 聯絡 iCashPay 客服確認商戶設定
4. 提供診斷結果以便進一步協助
