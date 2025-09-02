# 貢獻指南（Contributing）

感謝你願意貢獻！請先閱讀此指南以便協作順暢。

## 開發流程

1. Fork 並建立功能分支：`feat/…`、`fix/…`、`docs/…`
2. 本機開發與測試（見 [LOCAL_DEV.md](./LOCAL_DEV.md)）
3. 確保測試通過、程式碼格式符合規範。
4. 提交 PR，描述變更動機與影響面，附上測試或截圖。

## 提交訊息（建議格式）

- `feat(scope): add ...`
- `fix(scope): resolve ...`
- `docs(scope): update ...`
- `refactor(scope): ...`

## 程式碼品質

- 優先撰寫/更新最小可驗證的測試（pytest）。
- 注意安全：不要在程式碼或測試中硬編碼任何實際金鑰或 Token。

## Issue 與 PR

- Issue：提供重現步驟、期望行為、實際行為、日誌/錯誤訊息（遮蔽機密）。
- PR：描述「做了什麼、為什麼要做、如何驗證」，列出任何破壞性變更。
