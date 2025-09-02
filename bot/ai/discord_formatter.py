"""Discord-specific formatting utilities for AI responses.

This module provides utilities to format AI responses using Discord's native features:
- Embeds for structured information
- Interactive components (buttons, select menus)
- Rich text formatting (markdown, mentions, timestamps)
- Server context integration
- Emoji and reaction utilities
"""

from __future__ import annotations
import re
import json
import logging
from typing import Dict, List, Any, Optional, Union, Tuple
from dataclasses import dataclass
from datetime import datetime

try:
    import discord
    from discord import ui
except ImportError:
    discord = None
    ui = None

LOG = logging.getLogger(__name__)


@dataclass
class DiscordFormatContext:
    """Context information for Discord formatting."""
    guild: Optional[Any] = None
    channel: Optional[Any] = None
    author: Optional[Any] = None
    bot: Optional[Any] = None


class DiscordResponseFormatter:
    """Formats AI responses to use Discord's native features."""
    
    def __init__(self, context: DiscordFormatContext):
        self.context = context
        
    def should_use_embed(self, content: str) -> bool:
        """Determine if the response should use an embed instead of plain text."""
        # Be more conservative with embed usage - only for clearly structured content
        indicators = [
            # Only use embeds for clearly structured content with multiple sections
            content.count('**') > 6,  # Many bold sections (like headings)
            content.count('\n- ') > 5,  # Long lists
            content.count('\n• ') > 5,  # Long bullet lists
            content.count('\n1. ') > 3,  # Numbered lists with many items
            len(content) > 1000,  # Very long responses
            # Complex structured content with multiple sections
            (content.count('**') > 4 and content.count('\n') > 8),
        ]
        return any(indicator in content if isinstance(indicator, str) else indicator for indicator in indicators)
    
    def extract_embed_structure(self, content: str) -> Dict[str, Any]:
        """Extract structured information from AI response for embed formatting."""
        embed_data = {
            'title': None,
            'description': content,
            'fields': [],
            'color': 0x3498db,  # Default blue
        }
        
        lines = content.split('\n')
        current_field = None
        description_lines = []
        
        for line in lines:
            line = line.strip()
            if not line:
                continue
                
            # Check for titles (lines with ** at start and end)
            if line.startswith('**') and line.endswith('**') and len(line) > 4:
                if embed_data['title'] is None:
                    embed_data['title'] = line.strip('*').strip()
                    continue
                else:
                    # This is a section header for a field
                    if current_field:
                        embed_data['fields'].append(current_field)
                    current_field = {
                        'name': line.strip('*').strip(),
                        'value': '',
                        'inline': False
                    }
                    continue
            
            # Check for list items or steps
            if re.match(r'^[•\-\*]\s+|^\d+\.\s+', line):
                if not current_field:
                    current_field = {
                        'name': '詳細內容',
                        'value': '',
                        'inline': False
                    }
                current_field['value'] += line + '\n'
                continue
                
            # Regular content
            if current_field:
                current_field['value'] += line + '\n'
            else:
                description_lines.append(line)
        
        # Add the last field if exists
        if current_field and current_field['value'].strip():
            embed_data['fields'].append(current_field)
            
        # Update description if we extracted fields
        if embed_data['fields'] and description_lines:
            embed_data['description'] = '\n'.join(description_lines)
        elif not embed_data['fields']:
            embed_data['description'] = content
            
        # Clean up empty values
        embed_data['description'] = embed_data['description'].strip()
        if len(embed_data['description']) > 2048:
            embed_data['description'] = embed_data['description'][:2045] + "..."
            
        return embed_data
    
    def create_embed(self, content: str, **kwargs) -> Optional[Any]:
        """Create a Discord embed from AI response content."""
        if not discord:
            return None
            
        embed_data = self.extract_embed_structure(content)
        
        embed = discord.Embed(
            title=embed_data.get('title'),
            description=embed_data.get('description'),
            color=embed_data.get('color', 0x3498db),
            timestamp=datetime.now()
        )
        
        # Add fields
        for field in embed_data.get('fields', []):
            if field.get('value', '').strip():
                embed.add_field(
                    name=field['name'][:256],  # Discord limit
                    value=field['value'][:1024],  # Discord limit
                    inline=field.get('inline', False)
                )
        
        # Add footer with bot info
        if self.context.bot and hasattr(self.context.bot, 'user'):
            embed.set_footer(
                text=f"{self.context.bot.user.display_name} • AI 助理",
                icon_url=self.context.bot.user.display_avatar.url
            )
        else:
            embed.set_footer(text="咖啡廳的服務生 • AI 助理")
            
        # Add server context if available
        if self.context.guild:
            embed.set_author(
                name=f"來自 {self.context.guild.name}",
                icon_url=self.context.guild.icon.url if self.context.guild.icon else None
            )
            
        return embed
    
    def enhance_with_markdown(self, content: str) -> str:
        """Enhance AI response with Discord markdown formatting."""
        enhanced = content

        # Truncate oversized code blocks to avoid flooding Discord
        try:
            def _truncate_code_block(match):
                block = match.group(0)
                # split header line (```lang) and body
                lines = block.split('\n')
                if len(lines) <= 3:
                    return block
                # keep at most 12 content lines inside the fence
                # find first line that starts the code (after opening fence)
                # block shape: ```lang\n...code...\n```
                open_line = lines[0]
                close_line = lines[-1]
                body_lines = lines[1:-1]
                if len(body_lines) > 12:
                    body_trunc = body_lines[:12]
                    body_trunc.append('...（已截斷以避免洗版）')
                    return '\n'.join([open_line, *body_trunc, close_line])
                return block

            enhanced = re.sub(r"```[\s\S]*?```", _truncate_code_block, enhanced)
        except Exception:
            pass

        # If it's already heavily formatted, keep as-is after code truncation
        if enhanced.count('**') > 8 or enhanced.count('```') > 1:
            return enhanced
        
        # Enhance common patterns
        patterns = [
            # Steps and numbering
            (r'^(\d+)\.\s+(.+)$', r'**\1.** \2', re.MULTILINE),
            # Important words in Chinese
            (r'(重要|注意|警告|提示|建議)', r'**\1**'),
            # Success/error indicators
            (r'(成功|完成|已完成)', r'✅ **\1**'),
            (r'(錯誤|失敗|無法|問題)', r'❌ **\1**'),
            # Commands and code
            (r'`([^`]+)`', r'`\1`'),  # Keep existing backticks
            # URLs: show clearly and suppress Discord preview with angle brackets
            (r'(https?://[^\s]+)', r'🔗 <\1>'),
        ]
        
        for pattern, replacement, *flags in patterns:
            flag = flags[0] if flags else 0
            enhanced = re.sub(pattern, replacement, enhanced, flags=flag)
        
        return enhanced
    
    # Removed server context suffix to avoid auto-appending metadata to replies.
    
    def suggest_reactions(self, content: str) -> List[str]:
        """Suggest appropriate reactions based on AI response content."""
        reactions = []
        
        content_lower = content.lower()
        
        # Positive responses
        if any(word in content_lower for word in ['成功', '完成', '好的', '沒問題', '可以']):
            reactions.append('✅')
            
        # Help or information
        if any(word in content_lower for word in ['教學', '說明', '幫助', '如何', '方法']):
            reactions.append('📚')
            
        # Questions or need more info
        if '?' in content or '嗎' in content_lower or '需要' in content_lower:
            reactions.append('❓')
            
        # Technical/code related
        if '```' in content or 'code' in content_lower or '程式' in content_lower:
            reactions.append('💻')
            
        # Server/Discord related
        if any(word in content_lower for word in ['discord', '機器人', '伺服器', '頻道']):
            reactions.append('🤖')
        
        # Default helpful reaction
        if not reactions:
            reactions.append('👍')
            
        return reactions[:3]  # Limit to 3 reactions


class InteractiveComponents:
    """Create interactive Discord components for AI responses."""
    
    def __init__(self, context: DiscordFormatContext):
        self.context = context
    
    def create_help_menu(self, options: List[Dict[str, str]]) -> Optional[Any]:
        """Create a select menu for help topics."""
        if not discord or not ui:
            return None
        
        class HelpSelect(ui.Select):
            def __init__(self):
                select_options = []
                for i, option in enumerate(options[:25]):  # Discord limit
                    select_options.append(discord.SelectOption(
                        label=option.get('label', f'選項 {i+1}')[:100],
                        description=option.get('description', '')[:100],
                        value=option.get('value', str(i)),
                        emoji=option.get('emoji')
                    ))
                
                super().__init__(
                    placeholder="選擇一個主題來獲得更多幫助...",
                    options=select_options
                )
            
            async def callback(self, interaction):
                # This would be handled by the parent view
                pass
        
        class HelpView(ui.View):
            def __init__(self):
                super().__init__(timeout=300)  # 5 minutes
                self.add_item(HelpSelect())
        
        return HelpView()
    
    def create_action_buttons(self, actions: List[Dict[str, str]]) -> Optional[Any]:
        """Create action buttons for AI responses."""
        if not discord or not ui:
            return None
        
        class ActionView(ui.View):
            def __init__(self):
                super().__init__(timeout=300)
                for i, action in enumerate(actions[:5]):  # Discord limit of 5 buttons per row
                    button = ui.Button(
                        label=action.get('label', f'動作 {i+1}'),
                        style=getattr(discord.ButtonStyle, action.get('style', 'secondary')),
                        emoji=action.get('emoji'),
                        custom_id=action.get('id', f'action_{i}')
                    )
                    button.callback = self.create_callback(action)
                    self.add_item(button)
            
            def create_callback(self, action):
                async def callback(interaction):
                    await interaction.response.send_message(
                        f"已執行動作: {action.get('label', '未知動作')}", 
                        ephemeral=True
                    )
                return callback
        
        return ActionView()


def format_ai_response(
    content: str, 
    context: DiscordFormatContext,
    use_embed: bool = None,
    add_reactions: bool = True,
    add_components: bool = False
) -> Dict[str, Any]:
    """
    Format an AI response for Discord with rich features.
    
    Args:
        content: The AI response content
        context: Discord context information
        use_embed: Force embed usage (None for auto-detect)
        add_reactions: Whether to suggest reactions
        add_components: Whether to add interactive components
    
    Returns:
        Dict with formatted content, embed, view, and reactions
    """
    formatter = DiscordResponseFormatter(context)
    
    # Determine if we should use embed
    if use_embed is None:
        use_embed = formatter.should_use_embed(content)
    
    result = {
        'content': None,
        'embed': None,
        'view': None,
        'reactions': []
    }
    
    if use_embed:
        # Create embed
        result['embed'] = formatter.create_embed(content)
        result['content'] = None  # Use embed instead of content
    else:
        # Enhanced text content
        enhanced_content = formatter.enhance_with_markdown(content)
        result['content'] = enhanced_content
    
    # Add reactions
    if add_reactions:
        result['reactions'] = formatter.suggest_reactions(content)
    
    # Add interactive components
    if add_components:
        # This could be expanded based on content analysis
        pass
    
    return result