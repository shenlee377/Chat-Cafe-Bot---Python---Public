"""AI-enhanced input utilities for Discord interactions.

This module provides AI-aware input processing and validation utilities
to improve the user experience with Discord bot interactions.
"""

import re
import logging
from typing import Optional, List, Dict, Any, Callable
import discord
from discord.ext import commands

logger = logging.getLogger(__name__)


class AIInputProcessor:
    """Process and validate user input with AI-awareness."""
    
    @staticmethod
    def detect_intent(message: str) -> Dict[str, Any]:
        """Detect user intent from message content."""
        message = message.lower().strip()
        
        intents = {
            'help': ['幫助', '協助', 'help', '怎麼', '如何', '不知道'],
            'cancel': ['取消', 'cancel', '算了', '不要', '停止'],
            'confirm': ['確認', '是的', '好的', '對', '確定', 'yes', 'y', '是'],
            'deny': ['不是', '錯了', '不對', 'no', 'n', '否'],
            'retry': ['重新', '再來', 'retry', '重試'],
            'skip': ['跳過', 'skip', '略過', '忽略']
        }
        
        detected = {
            'intent': None,
            'confidence': 0.0,
            'alternatives': []
        }
        
        for intent, keywords in intents.items():
            matches = sum(1 for keyword in keywords if keyword in message)
            confidence = matches / len(keywords) if keywords else 0
            
            if confidence > detected['confidence']:
                detected['alternatives'].append({
                    'intent': detected['intent'],
                    'confidence': detected['confidence']
                })
                detected['intent'] = intent
                detected['confidence'] = confidence
            elif confidence > 0:
                detected['alternatives'].append({
                    'intent': intent,
                    'confidence': confidence
                })
        
        return detected
    
    @staticmethod
    def smart_format_prompt(prompt: str, context: Optional[Dict[str, Any]] = None) -> discord.Embed:
        """Create smart-formatted prompt embed with context awareness."""
        embed = discord.Embed(color=discord.Color.blue())
        
        # Detect prompt type and set appropriate styling
        if any(word in prompt.lower() for word in ['選擇', '選取', 'select', 'choose']):
            embed.title = "🔍 請選擇"
            embed.color = discord.Color.green()
        elif any(word in prompt.lower() for word in ['輸入', 'input', 'enter', '填寫']):
            embed.title = "✍️ 請輸入"
            embed.color = discord.Color.blue()
        elif any(word in prompt.lower() for word in ['確認', 'confirm', '檢查']):
            embed.title = "✅ 請確認"
            embed.color = discord.Color.orange()
        elif any(word in prompt.lower() for word in ['上傳', 'upload', '檔案', 'file']):
            embed.title = "📎 請上傳"
            embed.color = discord.Color.purple()
        else:
            embed.title = "💬 請回應"
        
        embed.description = prompt
        
        # Add context information
        if context:
            if 'step' in context and 'total_steps' in context:
                embed.set_footer(text=f"步驟 {context['step']}/{context['total_steps']}")
            
            if 'timeout' in context:
                timeout_text = f"⏰ 請在 {context['timeout'] // 60} 分鐘內完成"
                if embed.footer:
                    embed.set_footer(text=f"{embed.footer.text} | {timeout_text}")
                else:
                    embed.set_footer(text=timeout_text)
        
        return embed
    
    @staticmethod
    def generate_help_text(step_type: str, examples: Optional[List[str]] = None) -> str:
        """Generate context-aware help text for input steps."""
        help_texts = {
            'text': "請輸入文字內容",
            'email': "請輸入有效的電子郵件地址\n範例：user@example.com",
            'discord_id': "請輸入有效的Discord ID (17-19位數字)\n範例：123456789012345678",
            'date': "請輸入日期時間\n範例：2024/01/01 12:00",
            'url': "請輸入網址\n範例：https://example.com",
            'choice': "請點選下方選項或輸入對應選項",
            'file': "請上傳檔案或輸入檔案連結",
            'confirm': "請確認是否繼續 (是/否)"
        }
        
        base_text = help_texts.get(step_type, "請提供必要資訊")
        
        if examples:
            base_text += f"\n\n📝 範例：\n" + "\n".join(f"• {ex}" for ex in examples)
        
        # Add general help commands
        base_text += "\n\n💡 輸入 '取消' 來結束，'幫助' 獲取更多說明"
        
        return base_text
    
    @staticmethod
    def validate_input_context(input_text: str, expected_type: str) -> Dict[str, Any]:
        """Validate input with context awareness and provide helpful feedback."""
        result = {
            'valid': False,
            'value': input_text,
            'error': None,
            'suggestion': None
        }
        
        # Check for special intents first
        intent = AIInputProcessor.detect_intent(input_text)
        if intent['intent'] in ['cancel', 'help']:
            result['intent'] = intent['intent']
            return result
        
        # Type-specific validation
        if expected_type == 'email':
            if '@' not in input_text or '.' not in input_text:
                result['error'] = "電子郵件格式不正確"
                result['suggestion'] = "請輸入完整的電子郵件地址，例如：user@example.com"
            else:
                result['valid'] = True
        
        elif expected_type == 'discord_id':
            if not input_text.isdigit():
                result['error'] = "Discord ID 必須為純數字"
                result['suggestion'] = "請輸入17-19位的Discord用戶ID數字"
            elif len(input_text) < 17 or len(input_text) > 19:
                result['error'] = "Discord ID 長度不正確"
                result['suggestion'] = "Discord ID 應該是17-19位數字"
            else:
                result['valid'] = True
        
        elif expected_type == 'text':
            if len(input_text.strip()) == 0:
                result['error'] = "內容不能為空"
                result['suggestion'] = "請輸入至少一個字元"
            else:
                result['valid'] = True
                result['value'] = input_text.strip()
        
        elif expected_type == 'url':
            url_pattern = r'https?://[\w\-]+(\.[\w\-]+)+([\w\-\.,@?^=%&:/~\+#]*[\w\-\@?^=%&/~\+#])?'
            if not re.match(url_pattern, input_text):
                result['error'] = "網址格式不正確"
                result['suggestion'] = "請輸入有效的網址，例如：https://example.com"
            else:
                result['valid'] = True
        
        else:
            # Default text validation
            result['valid'] = bool(input_text.strip())
            if not result['valid']:
                result['error'] = "輸入不能為空"
        
        return result


class SmartInputModal(discord.ui.Modal):
    """Smart modal with AI-enhanced input processing."""
    
    def __init__(self, title: str, fields: List[Dict[str, Any]], callback: Callable):
        super().__init__(title=title, timeout=300)
        self.callback_func = callback
        self.field_configs = fields
        
        # Create text inputs based on field configurations
        for field in fields:
            text_input = discord.ui.TextInput(
                label=field['label'],
                placeholder=field.get('placeholder', ''),
                required=field.get('required', True),
                max_length=field.get('max_length', 200),
                style=field.get('style', discord.TextStyle.short)
            )
            self.add_item(text_input)
    
    async def on_submit(self, interaction: discord.Interaction):
        results = {}
        errors = []
        
        # Process each field
        for i, (field_config, text_input) in enumerate(zip(self.field_configs, self.children)):
            if isinstance(text_input, discord.ui.TextInput):
                field_type = field_config.get('type', 'text')
                validation = AIInputProcessor.validate_input_context(text_input.value, field_type)
                
                if validation.get('intent') == 'cancel':
                    await interaction.response.send_message("操作已取消。", ephemeral=True)
                    return
                
                if not validation['valid']:
                    errors.append(f"**{field_config['label']}**: {validation['error']}")
                    if validation['suggestion']:
                        errors.append(f"💡 {validation['suggestion']}")
                else:
                    results[field_config['key']] = validation['value']
        
        if errors:
            error_embed = discord.Embed(
                title="❌ 輸入驗證失敗",
                description="\n".join(errors),
                color=discord.Color.red()
            )
            await interaction.response.send_message(embed=error_embed, ephemeral=True)
        else:
            try:
                await self.callback_func(interaction, results)
            except Exception as e:
                logger.error(f"Error in modal callback: {e}")
                await interaction.response.send_message("處理輸入時發生錯誤，請稍後再試。", ephemeral=True)


def create_smart_select_view(
    user: discord.User,
    options: List[Dict[str, str]],
    callback: Callable,
    placeholder: str = "請選擇選項...",
    timeout: int = 180
) -> discord.ui.View:
    """Create a smart select view with AI-enhanced options."""
    
    class SmartSelectView(discord.ui.View):
        def __init__(self):
            super().__init__(timeout=timeout)
            self.value = None
            
        @discord.ui.select(
            placeholder=placeholder,
            options=[
                discord.SelectOption(
                    label=option['label'],
                    value=option['value'],
                    description=option.get('description', '')[:100],
                    emoji=option.get('emoji')
                ) for option in options[:25]  # Discord limit
            ]
        )
        async def select_callback(self, interaction: discord.Interaction, select: discord.ui.Select):
            if interaction.user != user:
                await interaction.response.send_message("此選單不是給您使用的。", ephemeral=True)
                return
            
            self.value = select.values[0]
            await callback(interaction, self.value)
            self.stop()
    
    return SmartSelectView()


# Utility functions for common validations
def is_valid_email(email: str) -> bool:
    """Check if email format is valid."""
    pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
    return re.match(pattern, email) is not None


def is_valid_discord_id(discord_id: str) -> bool:
    """Check if Discord ID format is valid."""
    return discord_id.isdigit() and 17 <= len(discord_id) <= 19


def sanitize_text_input(text: str) -> str:
    """Sanitize text input for safe processing."""
    # Remove potentially harmful characters while preserving legitimate content
    text = text.strip()
    # Remove control characters but keep newlines and tabs
    text = ''.join(char for char in text if ord(char) >= 32 or char in '\n\t')
    return text