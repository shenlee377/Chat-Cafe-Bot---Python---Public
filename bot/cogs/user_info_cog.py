import discord
from discord.ext import commands
import datetime

class UserInfoCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @discord.app_commands.command(name="使用者", description="顯示您的個人資料和相關資訊")
    async def user_info(self, interaction: discord.Interaction):
        """顯示使用者的個人資料"""
        if not interaction.guild:
            await interaction.response.send_message("此指令只能在伺服器中使用！", ephemeral=True)
            return

        user = interaction.user
        embed = discord.Embed(title=f"{user.name}的個人資料", color=user.color)

        # 加入使用者頭像
        avatar_url = user.display_avatar.url if user.display_avatar else None
        embed.set_thumbnail(url=avatar_url)
        
        # 使用者基本資訊
        embed.add_field(name="用戶名稱", value=user.name, inline=True)
        embed.add_field(name="用戶ID", value=user.id, inline=True)
        embed.add_field(name="帳號建立時間", value=user.created_at.strftime("%Y/%m/%d"), inline=True)
        
        # 伺服器相關資訊
        member = interaction.guild.get_member(user.id)
        if member:
            embed.add_field(name="伺服器加入時間", value=member.joined_at.strftime("%Y/%m/%d") if member.joined_at else "未知", inline=True)
            
            # 狀態和活動
            status = str(getattr(member, 'status', '未知')).title()
            embed.add_field(name="目前狀態", value=status, inline=True)
            
            activity = "無動態"
            if hasattr(member, 'activities') and member.activities:
                activity = getattr(member.activities[0], 'name', "無動態")
            embed.add_field(name="目前動態", value=activity, inline=True)
            
            # 顯示用戶角色
            roles = [role.mention for role in member.roles if role.name != "@everyone"]
            if roles:
                embed.add_field(name="身分組", value=" ".join(roles), inline=False)
        
        # 顯示查詢時間
        current_time = datetime.datetime.now().strftime("%Y/%m/%d %H:%M:%S")
        embed.set_footer(text=f"查詢時間: {current_time}")
        
        # 發送訊息
        await interaction.response.send_message(embed=embed)

    @discord.app_commands.command(name="查詢用戶", description="查詢其他用戶的資料")
    async def lookup_user(self, interaction: discord.Interaction, 用戶: discord.Member = None):
        """查詢指定用戶的個人資料"""
        if not interaction.guild:
            await interaction.response.send_message("此指令只能在伺服器中使用！", ephemeral=True)
            return
        
        # 如果沒有指定用戶，預設為查詢自己
        user = 用戶 if 用戶 else interaction.user
        
        embed = discord.Embed(title=f"{user.name}的個人資料", color=user.color)

        # 加入使用者頭像
        avatar_url = user.display_avatar.url if user.display_avatar else None
        embed.set_thumbnail(url=avatar_url)
        
        # 使用者基本資訊
        embed.add_field(name="用戶名稱", value=user.name, inline=True)
        embed.add_field(name="用戶ID", value=user.id, inline=True)
        embed.add_field(name="帳號建立時間", value=user.created_at.strftime("%Y/%m/%d"), inline=True)
        
        # 伺服器相關資訊
        embed.add_field(name="伺服器加入時間", value=user.joined_at.strftime("%Y/%m/%d") if user.joined_at else "未知", inline=True)
        
        # 狀態和活動
        status = str(getattr(user, 'status', '未知')).title()
        embed.add_field(name="目前狀態", value=status, inline=True)
        
        activity = "無動態"
        if hasattr(user, 'activities') and user.activities:
            activity = getattr(user.activities[0], 'name', "無動態")
        embed.add_field(name="目前動態", value=activity, inline=True)
        
        # 顯示用戶角色
        roles = [role.mention for role in user.roles if role.name != "@everyone"]
        if roles:
            embed.add_field(name="身分組", value=" ".join(roles), inline=False)
        
        # 顯示查詢時間和查詢者
        current_time = datetime.datetime.now().strftime("%Y/%m/%d %H:%M:%S")
        embed.set_footer(text=f"查詢時間: {current_time} | 查詢者: {interaction.user.name}")
        
        # 發送訊息
        await interaction.response.send_message(embed=embed)

    @discord.app_commands.command(name="搜尋使用者", description="在伺服器中搜尋指定用戶名的使用者")
    async def search_user(self, interaction: discord.Interaction, 用戶名稱: str):
        """在伺服器中搜尋指定用戶名的使用者"""
        if not interaction.guild:
            await interaction.response.send_message("此指令只能在伺服器中使用！", ephemeral=True)
            return

        # 搜尋符合條件的成員
        members = [member for member in interaction.guild.members if 用戶名稱.lower() in member.name.lower()]
        
        if not members:
            await interaction.response.send_message("找不到符合條件的使用者。", ephemeral=True)
            return
        
        # 創建搜尋結果嵌入式訊息
        embed = discord.Embed(
            title="搜尋結果",
            description=f"找到 {len(members)} 個符合「{用戶名稱}」的使用者",
            color=discord.Color.green()
        )
        
        # 顯示前 10 個符合條件的成員
        for i, member in enumerate(members[:10]):
            embed.add_field(
                name=f"{i+1}. {member.name}",
                value=f"ID: {member.id}\n加入時間: {member.joined_at.strftime('%Y/%m/%d') if member.joined_at else '未知'}",
                inline=False
            )
        
        # 如果結果超過 10 個，顯示提示訊息
        if len(members) > 10:
            embed.set_footer(text=f"僅顯示前 10 筆結果，共找到 {len(members)} 筆符合的使用者")
        
        # 發送訊息
        await interaction.response.send_message(embed=embed)

    @classmethod
    def get_member(cls, bot, member_id):
        """通過 ID 獲取 Discord 成員"""
        for guild in bot.guilds:
            member = guild.get_member(int(member_id))
            if member:
                return member
        return None

async def setup(bot):
    await bot.add_cog(UserInfoCog(bot))