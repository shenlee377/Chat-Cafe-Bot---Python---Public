# Discord AI 文字輸入邏輯重整 - 文檔

## 概述

本次重整將分散在各個 Cog 中的 Discord 文字輸入處理邏輯統一化，使用現代的 Discord UI 組件，並提供更好的用戶體驗。

## 主要改進

### 1. 統一輸入處理系統 (`bot/utils/input_handler.py`)

- **集中化管理**: 統一的輸入處理邏輯，避免重複代碼
- **現代 UI 組件**: 使用 Discord Modals、Buttons 和 Select menus 替代 `wait_for` 模式
- **超時處理**: 一致的超時和錯誤處理機制
- **會話管理**: 防止用戶同時進行多個輸入流程

#### 核心組件

```python
# 基本輸入處理器
input_handler = InputHandler(bot)

# 分步輸入系統
step_input = StepByStepInput(bot, user, channel)
step_input.add_text_step('key', 'prompt', validator_function)
step_input.add_choice_step('key', 'prompt', choices_list)
step_input.add_file_step('key', 'prompt', optional=True)
responses = await step_input.execute()

# 確認對話框
view = ConfirmationView(user)
await channel.send("請確認操作", view=view)
```

### 2. AI 增強輸入工具 (`bot/utils/ai_input.py`)

- **智能意圖檢測**: 自動識別用戶意圖 (取消、確認、幫助等)
- **上下文感知提示**: 根據輸入類型自動生成友好提示
- **增強驗證**: 更精確的輸入驗證和錯誤提示
- **智能格式化**: 自動美化提示和回應

#### 核心功能

```python
# 意圖檢測
intent = AIInputProcessor.detect_intent("取消操作")
# 結果: {'intent': 'cancel', 'confidence': 0.8}

# 智能提示生成
embed = AIInputProcessor.smart_format_prompt(
    "請輸入電子郵件", 
    context={'step': 1, 'total_steps': 3}
)

# 上下文驗證
result = AIInputProcessor.validate_input_context(
    "test@example.com", 
    expected_type='email'
)
```

### 3. 改進的檢舉系統

**Before (舊系統)**:
```python
# 使用 wait_for 模式，分散的超時處理
await message.author.send("請輸入違規原因：")
resp = await bot.wait_for('message', timeout=300, check=check)
```

**After (新系統)**:
```python
# 使用統一的分步輸入系統
input_handler = StepByStepInput(bot, user, channel)
input_handler.add_choice_step('violation_type', '請選擇違規類型', choices)
input_handler.add_text_step('violation_reason', '請描述違規原因', validate_not_empty)
responses = await input_handler.execute()
```

### 4. 改進的帳號創建系統

**增強功能**:
- 實時輸入驗證和提示
- 美化的成功/錯誤信息
- 智能密碼安全檢查
- 詳細的操作指導

**Before**:
```python
class AccountCreationModal(discord.ui.Modal):
    async def on_submit(self, interaction):
        if "@" not in email or "." not in email:
            await interaction.response.send_message("電子郵件格式錯誤")
```

**After**:
```python
class EnhancedAccountCreationModal(discord.ui.Modal):
    async def on_submit(self, interaction):
        validation_errors = []
        if not is_valid_email(email):
            validation_errors.append("• 電子郵件格式不正確")
        
        if validation_errors:
            error_embed = discord.Embed(title="❌ 輸入驗證失敗")
            # 詳細的錯誤提示和建議
```

## 向後兼容性

- 所有新功能都有 fallback 機制
- 原有的 Modal 系統仍然保留作為後備
- 漸進式升級，不會破壞現有功能

## 使用方法

### 1. 在新的 Cog 中使用

```python
from bot.utils.input_handler import StepByStepInput, get_input_handler
from bot.utils.ai_input import AIInputProcessor, SmartInputModal

class MyCog(commands.Cog):
    async def my_command(self, interaction):
        # 使用分步輸入
        step_input = StepByStepInput(self.bot, interaction.user, interaction.channel)
        step_input.add_text_step('name', '請輸入姓名', validate_not_empty)
        responses = await step_input.execute()
```

### 2. 更新現有系統

```python
# 檢查是否可以使用新系統
try:
    from bot.utils.input_handler import StepByStepInput
    # 使用新系統
    await self._handle_modern_report(user, channel, reported_user)
except ImportError:
    # 降級到舊系統
    await self._handle_legacy_report(user, channel, reported_user)
```

## 測試

運行以下命令測試系統：

```bash
python test_simple.py
```

測試涵蓋：
- 核心驗證功能
- 意圖檢測邏輯
- 文件結構完整性
- Python 語法正確性

## 效益

1. **開發效率**: 統一的輸入處理，減少重複代碼
2. **用戶體驗**: 現代化 UI，更好的錯誤提示和指導
3. **維護性**: 集中化管理，更容易維護和擴展
4. **一致性**: 所有輸入流程都有一致的行為和外觀
5. **安全性**: 統一的輸入驗證和清理

## 遷移指南

### 對於現有的 `wait_for` 代碼

**舊代碼**:
```python
await channel.send("請輸入內容：")
try:
    msg = await bot.wait_for('message', timeout=300, check=check)
    content = msg.content
except asyncio.TimeoutError:
    await channel.send("超時")
```

**新代碼**:
```python
step_input = StepByStepInput(bot, user, channel)
step_input.add_text_step('content', '請輸入內容', validate_not_empty)
try:
    responses = await step_input.execute()
    content = responses['content']
except InputTimeoutError:
    # 自動處理超時
```

### 對於現有的 Modal 系統

直接使用 `EnhancedModal` 或繼承並擴展現有功能，保持向後兼容。

## 未來擴展

- 支持更多輸入類型 (數字、日期、圖片等)
- 集成語音輸入處理
- 多語言支持
- 更智能的上下文理解
- 與 AI 對話系統的深度集成