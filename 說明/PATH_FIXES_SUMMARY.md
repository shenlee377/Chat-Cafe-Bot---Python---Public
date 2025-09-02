# 路徑修正總結

## 修正的檔案路徑問題

# 路徑修正與資料庫遷移詳細總結

## 1. 路徑修正原則
- 全專案所有檔案路徑（資料庫、JSON、日誌、課程檔案等）皆移除硬編碼，統一以 `project_root` 為基準。
- 主要路徑取得方式：
  - `os.path.dirname(os.path.abspath(__file__))` 取得目前檔案目錄
  - 根據檔案層級向上導航至專案根目錄
  - 以 `os.path.join(project_root, 'Userfile', ...)` 取得 Userfile 相關路徑
- 支援環境變數（如 `PERSIST_DIR`），可自訂資料儲存目錄，並有 `/data` 備用路徑。
- 所有目錄建立均自動檢查並建立，確保跨平台（Windows/Linux/macOS）皆可運作。

## 2. 主要修正檔案與範例
- **bot/bot.py**：
  - 新增 `project_root`，所有資料庫、日誌、JSON 路徑皆改為相對路徑。
  - 例：`LOG_FILE = os.path.join(project_root, 'Userfile', 'bot.log')`
- **shared_config.py**：
  - 統一路徑取得，移除硬編碼。
- **Userfile/convert_to_sql.py**：
  - 修正原本硬編碼路徑，改為 `os.path.join(project_root, 'Userfile', 'reports')`
- **web/routes/school_note.py**：
  - 支援多平台路徑，並有備用目錄（`/data`、`PERSIST_DIR`）。
  - 課程檔案、筆記內容路徑皆動態生成，並自動建立目錄。
- **web/routes/** 目錄下所有檔案：
  - `profile.py`、`other_admin.py`、`forgot_password.py`、`change_password.py`、`connect_to_discord.py`、`bot_status.py`、`download.py` 等，均已修正所有資料庫、JSON、課程檔案路徑。

## 3. 資料庫型態遷移
- 部分原本硬編碼 SQLite 路徑（如 `userdata.db`、`Voiceroom.db`）已遷移為 MongoDB，路徑修正不再侷限於檔案系統，需注意資料庫型態。
- 例：`from web.db_mongo import users_col, voice_rooms_col` 取代原本 SQLite 路徑。

## 4. 配置檔案與啟動命令
- **Procfile**：
  - 啟動命令已修正為 `bot: python bot/bot.py`，確保正確啟動 bot 主程式。

## 5. 驗證建議
1. 啟動 bot 檢查資料庫、日誌、JSON 是否正確存取。
2. 啟動 web 應用程式檢查 Userfile 目錄、課程檔案、筆記內容是否正確。
3. 測試檔案上傳/下載、課程資料、用戶資料等功能。
4. 檢查所有自動建立目錄是否正確生成。

## 6. 注意事項
- 所有硬編碼絕對路徑已移除，路徑皆以專案根目錄為基準。
- 支援環境變數與備用路徑，確保彈性與跨平台相容性。
- 路徑修正同時考量資料庫型態遷移（SQLite → MongoDB）。
- 原有錯誤處理與備用邏輯均保留，確保穩定性。
1. **專案根目錄**: 使用 `os.path.dirname(os.path.abspath(__file__))` 來確定當前檔案位置
