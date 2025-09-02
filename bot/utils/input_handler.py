"""Centralized input handler for Discord interactions.

This module provides a unified system for handling user input across the Discord bot,
replacing scattered wait_for patterns with modern Discord UI components.

Features:
- Unified modal-based input collection
- Consistent timeout and error handling
- Input validation utilities
- Reusable UI components
- Automatic cleanup and error recovery
"""

import asyncio
import logging
from typing import Optional, Dict, Any, Callable, List, Union
from datetime import datetime, timedelta
import discord
from discord.ext import commands

# Configure logging
logger = logging.getLogger(__name__)


class InputTimeoutError(Exception):
    """Raised when user input times out."""
    pass


class InputValidationError(Exception):
    """Raised when input validation fails."""
    pass


class InputHandler:
    """Centralized handler for Discord user input operations."""
    
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.active_sessions: Dict[int, datetime] = {}
        self.default_timeout = 300  # 5 minutes
        
    def is_session_active(self, user_id: int) -> bool:
        """Check if user has an active input session."""
        if user_id in self.active_sessions:
            if datetime.now() - self.active_sessions[user_id] < timedelta(seconds=self.default_timeout):
                return True
            else:
                # Clean up expired session
                del self.active_sessions[user_id]
        return False
        
    def start_session(self, user_id: int) -> None:
        """Start a new input session for user."""
        self.active_sessions[user_id] = datetime.now()
        
    def end_session(self, user_id: int) -> None:
        """End input session for user."""
        if user_id in self.active_sessions:
            del self.active_sessions[user_id]
    
    async def collect_modal_input(
        self,
        interaction: discord.Interaction,
        modal: discord.ui.Modal,
        timeout: Optional[int] = None
    ) -> Dict[str, str]:
        """Collect input using a Discord modal with proper error handling."""
        timeout = timeout or self.default_timeout
        
        try:
            self.start_session(interaction.user.id)
            await interaction.response.send_modal(modal)
            
            # Wait for modal submission
            if await modal.wait():
                raise InputTimeoutError("Modal input timed out")
                
            # Extract input values
            result = {}
            for item in modal.children:
                if isinstance(item, discord.ui.TextInput):
                    result[item.label] = item.value
                    
            return result
            
        except asyncio.TimeoutError:
            raise InputTimeoutError("Modal input timed out")
        except Exception as e:
            logger.error(f"Error in modal input collection: {e}")
            raise
        finally:
            self.end_session(interaction.user.id)


class StepByStepInput:
    """Handle multi-step input processes with modern Discord UI."""
    
    def __init__(self, bot: commands.Bot, user: discord.User, channel: discord.abc.Messageable):
        self.bot = bot
        self.user = user
        self.channel = channel
        self.steps: List[Dict[str, Any]] = []
        self.responses: Dict[str, Any] = {}
        self.current_step = 0
        self.timeout = 300
        
    def add_text_step(self, key: str, prompt: str, validator: Optional[Callable] = None):
        """Add a text input step."""
        self.steps.append({
            'type': 'text',
            'key': key,
            'prompt': prompt,
            'validator': validator
        })
        
    def add_choice_step(self, key: str, prompt: str, choices: List[Dict[str, str]]):
        """Add a choice selection step."""
        self.steps.append({
            'type': 'choice',
            'key': key,
            'prompt': prompt,
            'choices': choices
        })
        
    def add_file_step(self, key: str, prompt: str, optional: bool = True):
        """Add a file upload step."""
        self.steps.append({
            'type': 'file',
            'key': key,
            'prompt': prompt,
            'optional': optional
        })
        
    async def execute(self) -> Dict[str, Any]:
        """Execute all input steps and return collected responses."""
        try:
            for i, step in enumerate(self.steps):
                self.current_step = i
                
                if step['type'] == 'text':
                    response = await self._handle_text_step(step)
                elif step['type'] == 'choice':
                    response = await self._handle_choice_step(step)
                elif step['type'] == 'file':
                    response = await self._handle_file_step(step)
                else:
                    raise ValueError(f"Unknown step type: {step['type']}")
                    
                self.responses[step['key']] = response
                
            return self.responses
            
        except Exception as e:
            logger.error(f"Error in step-by-step input: {e}")
            await self._send_error_message("輸入過程中發生錯誤，請重新開始。")
            raise
            
    async def _handle_text_step(self, step: Dict[str, Any]) -> str:
        """Handle text input step."""
        embed = discord.Embed(
            title="請輸入資訊",
            description=step['prompt'],
            color=discord.Color.blue()
        )
        embed.set_footer(text=f"步驟 {self.current_step + 1}/{len(self.steps)} | 請在 {self.timeout // 60} 分鐘內完成")
        
        await self.channel.send(embed=embed)
        
        def check(m):
            return m.author == self.user and m.channel == self.channel
            
        try:
            message = await self.bot.wait_for('message', timeout=self.timeout, check=check)
            response = message.content.strip()
            
            # Validate input if validator is provided
            if step.get('validator'):
                if not step['validator'](response):
                    await self.channel.send("輸入格式不正確，請重新輸入。")
                    return await self._handle_text_step(step)  # Retry
                    
            return response
            
        except asyncio.TimeoutError:
            raise InputTimeoutError("Text input timed out")
            
    async def _handle_choice_step(self, step: Dict[str, Any]) -> str:
        """Handle choice selection step."""
        embed = discord.Embed(
            title="請選擇選項",
            description=step['prompt'],
            color=discord.Color.green()
        )
        embed.set_footer(text=f"步驟 {self.current_step + 1}/{len(self.steps)}")
        
        class ChoiceView(discord.ui.View):
            def __init__(self):
                super().__init__(timeout=300)
                self.value = None
                
            @discord.ui.select(
                placeholder="請選擇選項...",
                options=[
                    discord.SelectOption(
                        label=choice['label'],
                        value=choice['value'],
                        description=choice.get('description', '')
                    ) for choice in step['choices']
                ]
            )
            async def select_callback(self, interaction: discord.Interaction, select: discord.ui.Select):
                if interaction.user != self.user:
                    await interaction.response.send_message("此選單不是給您使用的。", ephemeral=True)
                    return
                    
                self.value = select.values[0]
                await interaction.response.send_message(f"已選擇：{select.values[0]}", ephemeral=True)
                self.stop()
        
        view = ChoiceView()
        message = await self.channel.send(embed=embed, view=view)
        
        await view.wait()
        
        if view.value is None:
            raise InputTimeoutError("Choice selection timed out")
            
        return view.value
        
    async def _handle_file_step(self, step: Dict[str, Any]) -> List[str]:
        """Handle file upload step."""
        embed = discord.Embed(
            title="請上傳檔案",
            description=step['prompt'] + ("\n（此步驟為可選，您可以輸入 '跳過' 來略過）" if step.get('optional') else ""),
            color=discord.Color.orange()
        )
        embed.set_footer(text=f"步驟 {self.current_step + 1}/{len(self.steps)}")
        
        await self.channel.send(embed=embed)
        
        def check(m):
            return m.author == self.user and m.channel == self.channel
            
        try:
            message = await self.bot.wait_for('message', timeout=self.timeout, check=check)
            
            # Check for skip command
            if step.get('optional') and message.content.lower() in ['跳過', 'skip', '略過']:
                return []
                
            # Extract file URLs
            file_urls = []
            if message.attachments:
                file_urls.extend([att.url for att in message.attachments])
            
            if not file_urls and not step.get('optional'):
                await self.channel.send("請上傳至少一個檔案，或者重新設計為可選步驟。")
                return await self._handle_file_step(step)  # Retry
                
            return file_urls
            
        except asyncio.TimeoutError:
            if step.get('optional'):
                return []
            raise InputTimeoutError("File upload timed out")
            
    async def _send_error_message(self, message: str):
        """Send error message to user."""
        embed = discord.Embed(
            title="錯誤",
            description=message,
            color=discord.Color.red()
        )
        await self.channel.send(embed=embed)


class ConfirmationView(discord.ui.View):
    """Reusable confirmation dialog."""
    
    def __init__(self, user: discord.User, timeout: int = 180):
        super().__init__(timeout=timeout)
        self.user = user
        self.value = None
        
    @discord.ui.button(label="確認", style=discord.ButtonStyle.green, emoji="✅")
    async def confirm_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user != self.user:
            await interaction.response.send_message("此按鈕不是給您使用的。", ephemeral=True)
            return
            
        self.value = True
        await interaction.response.send_message("已確認！", ephemeral=True)
        self.stop()
        
    @discord.ui.button(label="取消", style=discord.ButtonStyle.red, emoji="❌")
    async def cancel_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user != self.user:
            await interaction.response.send_message("此按鈕不是給您使用的。", ephemeral=True)
            return
            
        self.value = False
        await interaction.response.send_message("已取消。", ephemeral=True)
        self.stop()


# Input validation utilities
def validate_email(email: str) -> bool:
    """Validate email format."""
    return "@" in email and "." in email and len(email) > 5


def validate_discord_id(discord_id: str) -> bool:
    """Validate Discord ID format."""
    return discord_id.isdigit() and len(discord_id) >= 17


def validate_not_empty(text: str) -> bool:
    """Validate that text is not empty."""
    return bool(text.strip())


def validate_length(text: str, min_length: int = 1, max_length: int = 200) -> bool:
    """Validate text length."""
    return min_length <= len(text.strip()) <= max_length


# Global input handler instance (will be initialized by bot)
_input_handler: Optional[InputHandler] = None


def init_input_handler(bot: commands.Bot):
    """Initialize the global input handler."""
    global _input_handler
    _input_handler = InputHandler(bot)
    logger.info("Input handler initialized")


def get_input_handler() -> InputHandler:
    """Get the global input handler instance."""
    if _input_handler is None:
        raise RuntimeError("Input handler not initialized. Call init_input_handler() first.")
    return _input_handler