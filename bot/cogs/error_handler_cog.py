import logging
import sys
import traceback
import discord
from discord.ext import commands
from discord import app_commands

class ErrorHandlerCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_error(self, event, *args, **kwargs):
        logging.error(f"Error in {event}: {sys.exc_info()}")
        if event in ['on_message', 'on_voice_state_update']:
            await self.bot.get_channel(834487721619357726).send(
                f"錯誤發生在 {event}！正在嘗試恢復..."
            )

    @commands.Cog.listener()
    async def on_disconnect(self):
        logging.warning("機器人已斷線! Attempting to reconnect...")
        # 交由 discord.py 內建重連機制自動處理。
        # 注意：在 on_disconnect 內手動呼叫 bot.login() 會導致
        # "Task is already launched and is not completed." 錯誤。
        # 因此這裡只記錄日誌，不進行手動登入或重啟。
        return

    @commands.Cog.listener()
    async def on_app_command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError):
        """全域處理斜線指令錯誤，避免未回應超時"""
        try:
            logging.error(f"App command error: {type(error).__name__}: {error}\n{traceback.format_exc()}")

            # 已回應的互動只能用 followup
            if interaction.response.is_done():
                try:
                    await interaction.followup.send(
                        content=f"發生錯誤：{type(error).__name__}\n{str(error)}",
                        ephemeral=True
                    )
                except Exception:
                    pass
            else:
                try:
                    await interaction.response.send_message(
                        content=f"抱歉，處理過程發生錯誤，請稍後再試。\n錯誤：{type(error).__name__}",
                        ephemeral=True
                    )
                except Exception:
                    try:
                        await interaction.followup.send(
                            content=f"發生錯誤：{type(error).__name__}",
                            ephemeral=True
                        )
                    except Exception:
                        pass
        except Exception as e:
            logging.error(f"Error in on_app_command_error handler: {e}")

async def setup(bot):
    await bot.add_cog(ErrorHandlerCog(bot))