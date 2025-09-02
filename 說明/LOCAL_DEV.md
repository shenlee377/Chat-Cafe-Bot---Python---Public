# 本機開發指南（Windows/PowerShell）

本文以 Windows + PowerShell 為例，說明如何在本機啟動與測試。

## 1. 先決條件

- Python 3.11+（建議）
- Git、Node.js（僅前端資產若需）

## 2. 取得原始碼

```powershell
git clone <your-fork-or-repo-url>
cd Chat-Cafe-Bot---Python - 公開
```

> 若路徑包含空白或非 ASCII，請確保工具鏈與編碼設定正常。

## 3. 虛擬環境與依賴

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -U pip
pip install -r requirements.txt
```

## 4. 設定環境變數（本機）

建立 `.env`（不會被提交），至少包含：

```
DISCORD_TOKEN=your_bot_token
SECRET_KEY=please_use_random_long_value
CLOUDFLARE_ACCOUNT_ID=your_account_id
CLOUDFLARE_API_TOKEN=your_api_token
ICASH_PAY_SIMULATE=true
```

> 完整清單見：[環境變數大全](./ENV_VARS.md)。

## 5. 啟動後端

```powershell
python run.py
```

- 首次若出現設定不足的提示，依指引補齊環境變數。
- 造訪對應的本機網址（例如 http://127.0.0.1:5000/）。

## 6. 執行測試

```powershell
pytest -q
```

## 7. 常見疑難

- Token 無效：請重新產生或確認是否貼錯環境。
- 無法連外（iCashPay）：以 `/pay/icashpay/diag` 確認 DNS/TCP；必要時用 `ICASH_PAY_SIMULATE=true` 模式測流程。
- Discord 相關 API 403/401：檢查 `DISCORD_TOKEN` 權限與 Bot 是否加進目標伺服器。

## 8. 代碼風格

- 使用 Black/Flake8（如專案有設定）。
- 提交前確保測試通過。
