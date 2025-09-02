import logging
import discord
from discord import app_commands
from discord.ext import commands

class GeneralBasicCog(commands.Cog):
    """一般測試與診斷用指令 (斜線命令)"""
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="ping", description="測試機器人延遲 (pong)")
    async def ping(self, interaction: discord.Interaction):
        try:
            latency_ms = round(self.bot.latency * 1000)
            await interaction.response.send_message(f"Pong! 延遲 {latency_ms} ms", ephemeral=True)
        except Exception as e:
            logging.error(f"/ping 執行失敗: {e}")
            if not interaction.response.is_done():
                await interaction.response.send_message("指令執行失敗", ephemeral=True)

    @app_commands.command(name="reloadslash", description="重新同步斜線指令 (管理員)")
    async def reloadslash(self, interaction: discord.Interaction):
        if not interaction.user.guild_permissions.administrator:
            return await interaction.response.send_message("需要管理員權限", ephemeral=True)
        try:
            cmds = await self.bot.tree.sync()
            await interaction.response.send_message(f"已重新同步 {len(cmds)} 個全域指令", ephemeral=True)
        except Exception as e:
            logging.error(f"/reloadslash 失敗: {e}")
            await interaction.response.send_message("同步失敗", ephemeral=True)

async def setup(bot: commands.Bot):
    await bot.add_cog(GeneralBasicCog(bot))
    logging.info("Loaded GeneralBasicCog (ping / reloadslash)")
