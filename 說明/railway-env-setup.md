
# Railway iCashPay 修復部署指南（2025 現況）

## 🚀 修復設計與現況
本專案已完整支援 iCashPay 模擬與正式環境，並提供多項診斷與測試 API。

### 方案一：模擬模式（預設推薦）
在 Railway 專案環境變數設定：
```
ICASH_PAY_SIMULATE=true
```
可完整測試支付流程、QR Code、支付完成通知。

### 方案二：正式環境
```
ICASH_PAY_SIMULATE=false
ICASH_PAY_ORDER_URL=https://payment.icashpay.com.tw/api/order
```
如遇 DNS 問題，請聯絡 iCashPay 客服確認 API 端點。

## 🛠️ 修復與新增功能
- DNS 解析問題已修正，正式環境網址可自訂
- 模擬模式可完整測試所有支付流程
- Config 類別統一管理所有環境變數
- 錯誤處理與提示更完善
- 新增 API：
   - `/pay/icashpay/simulate_complete/<order_no>` 模擬支付完成
   - `/pay/icashpay/diag` 網路診斷
   - `/pay/icashpay/status_json/<order_no>` 狀態查詢

## 📋 設定與測試步驟
1. Railway Dashboard 設定環境變數
2. 重新部署，Railway 會自動啟動
3. 測試 API：
    - `GET /pay/icashpay/diag` 網路診斷
    - `POST /pay/icashpay/create` 建立訂單
    - `POST /pay/icashpay/simulate_complete/<order_no>` 模擬支付完成（模擬模式）
    - `GET /pay/icashpay/status_json/<order_no>` 查詢訂單狀態

## 🔍 問題排除
1. DNS 問題：確認 API 網址、可用 IP、聯絡客服
2. 模擬模式問題：檢查日誌是否顯示「ICashPay 使用模擬模式」
3. 網路問題：檢查 Railway 伺服器外網連線、代理、防火牆

## 📞 聯絡支援
- 聯絡 iCashPay 客服，確認商戶 ID、API 端點、帳戶狀態
- 檢查 API 金鑰有效性

## 🎯 預期結果
- ✅ 訪問 `/pay/icashpay` 支付頁面
- ✅ 建立支付訂單
- ✅ 看到 QR Code
- ✅ 完成支付流程
- ✅ 接收支付完成通知
