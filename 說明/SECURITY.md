# 資安與祕密管理

本專案已移除所有已提交的私鑰/Token，並強化 `.gitignore` 規則。請遵守以下準則：

## 祕密管理

- 一律使用環境變數或部署平台的 Secret 管理（如 Railway、Docker secrets）。
- 本機可用 `.env` 測試，但不可提交。
- `payment/key.txt` 僅供本機測試；已加入 `.gitignore`，請勿提交真實金鑰。

## 密鑰輪換

- 若曾經提交過金鑰或 Token，必須在對應平台「撤銷並重發」。
- 更新部署環境的 Secret，並重新部署。

## Git 歷史清理（選擇性、建議）

若曾將機密提交到 Git 歷史，可使用以下工具清理（請先備份）：

- `git filter-repo`（推薦）：
  1. 安裝 `git-filter-repo` 後，針對特定檔案（例如 `payment/icashpay/key.txt`）執行移除。
  2. 強制推送至遠端，並通知協作者重新 clone。
- BFG Repo-Cleaner：較簡便的替代方案。

> 歷史清理後，請務必更換所有外洩的金鑰/Token。

## 稽核與檢測

- 可在 CI 或 pre-commit 加入 secrets 掃描（如 gitleaks）。
- 定期檢查部署平台的環境變數權限與使用記錄。

## 回報安全問題

- 請以私訊或私有 issue 通報，勿公開貼出疑似機密內容。
