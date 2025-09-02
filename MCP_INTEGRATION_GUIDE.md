# MCP Server 整合功能文檔

## 概述

我們已成功為聊天咖啡廳 Discord 機器人整合了 **MCP (Model Context Protocol) Server** 功能。這個整合讓 AI 能夠透過結構化的方式獲取和利用專案的各種資訊，提供更準確、更即時的回覆給 Discord 使用者。

## 功能特色

### 🤖 AI 智能資訊查詢
AI 現在可以自動調用 MCP Server 來獲取關於機器人、網站和社群的最新資訊：

- **機器人功能查詢**: 當用戶詢問機器人有什麼功能時
- **指令搜索**: 當用戶想知道特定功能的指令時  
- **社群資訊**: 當用戶詢問 Discord 伺服器或官方網站時
- **伺服器狀態**: 當用戶想了解伺服器統計資料時

### 📋 新增的指令功能
我們也新增了三個展示 MCP 功能的斜線指令：

1. `/機器人資訊` - 顯示機器人詳細資訊和功能介紹
2. `/指令搜尋 <關鍵字>` - 搜尋特定功能的機器人指令
3. `/社群資訊` - 查看聊天咖啡廳社群和網站相關資訊

## 技術架構

### MCP Server 組件
- **檔案位置**: `bot/mcp_server.py`
- **協議**: 基於 Model Context Protocol 1.0
- **傳輸方式**: stdio (標準輸入/輸出)
- **依賴套件**: `mcp>=1.0.0`

### AI 整合
- **整合點**: `bot/cogs/ai_chat_cog.py` 中的工具系統
- **工具前綴**: `mcp_` (如 `mcp_get_server_status`)
- **調用方式**: AI 使用工具語法 `[[call: tool_name {JSON參數}]]`

### 新增的 Cog
- **檔案**: `bot/cogs/info_cog.py`
- **功能**: 展示 MCP Server 提供的資訊
- **指令**: `/機器人資訊`、`/指令搜尋`、`/社群資訊`

## MCP Server 提供的資源

### 資源 (Resources)
1. **coffee-bot://info/general** - 機器人基本資訊
2. **coffee-bot://info/commands** - 機器人指令列表
3. **coffee-bot://info/community** - 社群資訊
4. **coffee-bot://info/features** - 功能特色

### 工具 (Tools)
1. **get_server_status** - 獲取 Discord 伺服器狀態和統計資料
2. **get_bot_stats** - 獲取機器人運行統計資料
3. **search_commands** - 搜索特定功能的機器人指令
4. **get_website_info** - 獲取聊天咖啡廳網站和相關服務資訊

## AI 可用的 MCP 工具

AI 現在可以使用以下新工具來回答用戶問題：

- `mcp_get_server_status(guild_id?: str)` - 獲取 Discord 伺服器即時狀態
- `mcp_get_bot_stats()` - 獲取機器人運行狀態和性能指標
- `mcp_search_commands(query: str)` - 根據關鍵字搜索相關指令
- `mcp_get_website_info()` - 獲取官網、後台、API 等完整資訊

## 使用場景示例

### 1. 用戶詢問機器人功能
**用戶**: "@機器人 這個機器人有什麼功能？"
**AI 處理流程**:
1. 識別為功能查詢
2. 調用 `mcp_get_bot_stats()` 和相關 MCP 工具
3. 獲取機器人能力、版本、AI 功能等資訊
4. 生成自然語言回應

### 2. 用戶搜索特定指令
**用戶**: "@機器人 怎麼使用語音頻道相關的指令？"
**AI 處理流程**:
1. 識別為指令查詢
2. 調用 `mcp_search_commands("語音")`
3. 獲取所有語音相關指令和說明
4. 格式化為 Discord 友善的回應

### 3. 用戶詢問社群資訊
**用戶**: "@機器人 官方網站在哪裡？"
**AI 處理流程**:
1. 識別為社群資訊查詢
2. 調用 `mcp_get_website_info()`
3. 獲取官網、管理後台、API 端點等資訊
4. 提供完整的連結和說明

## 安裝和設置

### 1. 安裝依賴
```bash
pip install mcp>=1.0.0
```

### 2. 更新 requirements.txt
已新增 `mcp>=1.0.0` 到 requirements.txt

### 3. 載入新的 Cog
新的 `info_cog.py` 會自動被機器人載入，提供展示指令。

## 測試和驗證

### 測試腳本
- `test_mcp_integration.py` - 測試 MCP Server 基本功能
- `demo_mcp_ai_integration.py` - 展示 AI 與 MCP 整合效果

### 執行測試
```bash
python test_mcp_integration.py
python demo_mcp_ai_integration.py
```

## 優勢和好處

### 🎯 準確性提升
- AI 回覆基於最新的專案資訊，不會過時
- 結構化資料確保回覆的一致性和準確性

### 🔧 可維護性
- 集中管理機器人資訊，更新一處即可反映到所有 AI 回覆
- MCP Server 可獨立測試和維護

### 🚀 擴展性
- 易於新增更多工具和資源
- 支援標準 MCP 協議，可與其他 MCP 客戶端整合

### 💬 用戶體驗
- AI 回覆更貼近實際機器人功能
- 用戶可獲得即時、準確的幫助資訊

## 未來擴展方向

### 可能的新功能
1. **即時統計資料** - 整合 MongoDB 快取，提供即時的伺服器統計
2. **管理員工具** - 為管理員提供更多專用的 MCP 工具
3. **API 整合** - 連接網站後台 API，提供更豐富的資料
4. **多語言支援** - 支援其他語言的資訊查詢

### 技術改進
1. **快取機制** - 實作 MCP 資料快取，提升回應速度
2. **錯誤處理** - 更完善的錯誤處理和降級機制
3. **監控和日誌** - 添加 MCP 調用的監控和日誌記錄

## 結論

MCP Server 的整合成功讓聊天咖啡廳的 AI 助理能夠提供更準確、更豐富的資訊服務。這個功能不僅提升了用戶體驗，也為未來的功能擴展奠定了良好的基礎。透過標準化的 MCP 協議，我們建立了一個可持續、可擴展的 AI 資訊查詢系統。