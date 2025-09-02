import discord
from discord.ext import commands

class AnnouncementCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @discord.app_commands.command(name='公告', description='發布公告到指定的公告頻道（管理員專用）')
    @commands.has_permissions(administrator=True)
    async def announce(self, interaction: discord.Interaction, message: str):
        if not message:
            await interaction.response.send_message('請提供公告內容！使用方式：/公告 <內容>', ephemeral=True)
            return

        announcement_channel = self.bot.get_channel(834770383323791420)  # Replace with your announcement channel ID
        if not announcement_channel:
            await interaction.response.send_message('找不到公告頻道！請確認頻道ID是否正確。', ephemeral=True)
            return

        embed = discord.Embed(
            title='📢 公告',
            description=message,
            color=discord.Color.blue()
        )
        embed.set_footer(text=f'由 {interaction.user.name} ��布')

        try:
            await announcement_channel.send(embed=embed)
            await interaction.response.send_message('公告已發布！', ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(f'發生錯誤：{str(e)}', ephemeral=True)

async def setup(bot):
    cog = AnnouncementCog(bot)
    await bot.add_cog(cog)