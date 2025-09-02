import discord
from discord.ext import commands
import json
import logging

# 儲存工具結果與分享連結
try:
    from bot.ai.ai_persistence import (
        is_mongo_enabled,
        save_tool_run,
        build_tool_share_url,
    )
except Exception:  # pragma: no cover
    def is_mongo_enabled() -> bool:  # type: ignore
        return False
    def save_tool_run(*a, **k):  # type: ignore
        return None
    def build_tool_share_url(*a, **k):  # type: ignore
        return ""

class InfoCog(commands.Cog):
    """資訊查詢相關指令 - 用於展示 MCP Server 功能"""
    
    def __init__(self, bot):
        self.bot = bot
        
    @discord.app_commands.command(name='機器人資訊', description='查看機器人的詳細資訊和功能介紹')
    async def info_about_bot(self, interaction: discord.Interaction):
        """顯示機器人詳細資訊 - 展示 MCP Server 提供的資訊"""
        await interaction.response.defer()
        
        try:
            # 使用 MCP server 獲取資訊
            from bot.mcp_server import get_mcp_server
            mcp_server = get_mcp_server()
            mcp_server.set_bot_instance(self.bot)
            
            # 獲取基本資訊
            general_info = await mcp_server._get_bot_general_info()
            bot_stats = await mcp_server._get_bot_stats()
            
            embed = discord.Embed(
                title="🤖 聊天咖啡廳 Discord 機器人", 
                description=general_info['description'],
                color=discord.Color.blue()
            )
            
            # 基本資訊
            embed.add_field(
                name="📋 基本資訊",
                value=f"**版本:** {general_info['version']}\n"
                      f"**作者:** {general_info['author']}\n"
                      f"**程式語言:** {general_info['programming_language']}\n"
                      f"**框架:** {general_info['framework']}",
                inline=False
            )
            
            # AI 功能
            ai_info = general_info['ai_features']
            embed.add_field(
                name="🧠 AI 功能",
                value=f"**服務商:** {ai_info['provider']}\n"
                      f"**模型:** {ai_info['model']}\n"
                      f"**功能:** {', '.join(ai_info['capabilities'])}",
                inline=False
            )
            
            # 核心功能 (前5個)
            core_capabilities = general_info['capabilities'][:5]
            embed.add_field(
                name="⚙️ 核心功能",
                value='\n'.join([f"• {cap}" for cap in core_capabilities]),
                inline=True
            )
            
            # 運行狀態
            embed.add_field(
                name="📊 運行狀態",
                value=f"**狀態:** {bot_stats['status']}\n"
                      f"**延遲:** {bot_stats.get('latency', 'N/A')}\n"
                      f"**伺服器數:** {bot_stats.get('guilds', 'N/A')}",
                inline=True
            )
            
            # 連結資訊
            embed.add_field(
                name="🔗 相關連結",
                value="[Discord 伺服器](https://discord.gg/VzdeVzHfxB)\n"
                      "[官方網站](https://www.coffeeshoptw.com/)\n"
                      "[管理後台](https://dashboard.coffeeshoptw.com/)",
                inline=False
            )
            
            embed.set_footer(text="由 MCP Server 提供資訊 | 使用 /指令搜尋 查看更多指令")
            
            sent = await interaction.followup.send(embed=embed)

            # 工具執行完成後：儲存並分享
            try:
                if is_mongo_enabled():
                    rid = save_tool_run(
                        kind="mcp_bot_info",
                        title="機器人資訊",
                        description="MCP 工具回傳的機器人資訊與狀態",
                        data={
                            "general_info": general_info,
                            "bot_stats": bot_stats,
                        },
                        guild_id=getattr(interaction.guild, 'id', None),
                        channel_id=getattr(interaction.channel, 'id', None),
                        message_id=getattr(sent, 'id', None),
                        user_id=getattr(interaction.user, 'id', None),
                        username=getattr(interaction.user, 'display_name', None),
                    )
                    if rid:
                        url = build_tool_share_url(rid)
                        await interaction.followup.send(f"🖼️ 可嵌入詳情：{url}")
            except Exception as _e:
                logging.debug(f"[InfoCog] share link skipped: {_e}")
            
        except Exception as e:
            logging.error(f"[InfoCog] 獲取機器人資訊失敗: {e}")
            await interaction.followup.send(
                "❌ **無法獲取機器人資訊**\n\n"
                "可能是 MCP Server 服務暫時不可用，請稍後再試。",
                ephemeral=True
            )

    @discord.app_commands.command(name='指令搜尋', description='搜尋特定功能的機器人指令')
    async def search_commands(self, interaction: discord.Interaction, 查詢關鍵字: str):
        """搜尋機器人指令 - 展示 MCP Server 的指令搜尋功能"""
        await interaction.response.defer()
        
        try:
            from bot.mcp_server import get_mcp_server
            mcp_server = get_mcp_server()
            
            # 使用 MCP server 搜尋指令
            search_result = await mcp_server._search_commands(查詢關鍵字)
            
            embed = discord.Embed(
                title=f"🔍 指令搜尋結果: '{查詢關鍵字}'",
                color=discord.Color.green()
            )
            
            if search_result['total_found'] > 0:
                embed.description = f"找到 **{search_result['total_found']}** 個相關指令："
                
                for category, commands in search_result['results'].items():
                    command_list = []
                    for cmd, desc in commands.items():
                        command_list.append(f"`{cmd}` - {desc}")
                    
                    if command_list:
                        embed.add_field(
                            name=f"📂 {category}",
                            value='\n'.join(command_list),
                            inline=False
                        )
            else:
                embed.description = f"未找到與 '{查詢關鍵字}' 相關的指令。"
                embed.add_field(
                    name="💡 建議",
                    value="• 嘗試使用不同的關鍵字\n"
                          "• 使用 `/指令` 查看所有可用指令\n"
                          "• 關鍵字範例：語音、檢舉、帳號、AI 等",
                    inline=False
                )
            
            embed.set_footer(text="由 MCP Server 提供搜尋結果")
            sent = await interaction.followup.send(embed=embed)

            # 工具執行完成後：儲存並分享
            try:
                if is_mongo_enabled():
                    rid = save_tool_run(
                        kind="mcp_search_commands",
                        title=f"指令搜尋：{查詢關鍵字}",
                        description="MCP 工具回傳的指令搜尋結果",
                        data=search_result,
                        guild_id=getattr(interaction.guild, 'id', None),
                        channel_id=getattr(interaction.channel, 'id', None),
                        message_id=getattr(sent, 'id', None),
                        user_id=getattr(interaction.user, 'id', None),
                        username=getattr(interaction.user, 'display_name', None),
                    )
                    if rid:
                        url = build_tool_share_url(rid)
                        await interaction.followup.send(f"🖼️ 可嵌入詳情：{url}")
            except Exception as _e:
                logging.debug(f"[InfoCog] share link (search) skipped: {_e}")
            
        except Exception as e:
            logging.error(f"[InfoCog] 指令搜尋失敗: {e}")
            await interaction.followup.send(
                f"❌ **搜尋失敗**\n\n搜尋 '{查詢關鍵字}' 時發生錯誤，請稍後再試。",
                ephemeral=True
            )

    @discord.app_commands.command(name='社群資訊', description='查看聊天咖啡廳社群和網站相關資訊')
    async def community_info(self, interaction: discord.Interaction):
        """顯示社群資訊 - 展示 MCP Server 提供的社群資訊"""
        await interaction.response.defer()
        
        try:
            from bot.mcp_server import get_mcp_server
            mcp_server = get_mcp_server()
            
            # 獲取社群和網站資訊
            community_info = await mcp_server._get_community_info()
            website_info = await mcp_server._get_website_info()
            
            embed = discord.Embed(
                title="☕ 聊天咖啡廳社群資訊",
                description="歡迎來到聊天咖啡廳！我們是一個友善活躍的中文 Discord 社群。",
                color=discord.Color.gold()
            )
            
            # Discord 資訊
            discord_info = community_info['Discord伺服器']
            embed.add_field(
                name="💬 Discord 伺服器",
                value=f"**邀請連結:** {discord_info['邀請連結']}\n"
                      f"**伺服器ID:** {discord_info['伺服器ID']}\n"
                      f"**說明:** {discord_info['說明']}",
                inline=False
            )
            
            # 網站資訊
            website = community_info['官方網站']
            embed.add_field(
                name="🌐 官方網站",
                value=f"**網址:** {website['網址']}\n"
                      f"**功能:** {', '.join(website['功能'])}\n"
                      f"**說明:** {website['說明']}",
                inline=False
            )
            
            # 管理後台
            dashboard = website_info['管理後台']
            embed.add_field(
                name="🔧 管理後台",
                value=f"**網址:** {dashboard['網址']}\n"
                      f"**權限:** {dashboard['存取權限']}\n"
                      f"**登入方式:** {dashboard['登入方式']}",
                inline=False
            )
            
            # 社群特色
            features = community_info['社群特色'][:3]  # 只顯示前3個特色
            embed.add_field(
                name="✨ 社群特色",
                value='\n'.join([f"• {feature}" for feature in features]),
                inline=True
            )
            
            # 聯絡方式
            contact = community_info['聯絡方式']
            embed.add_field(
                name="📧 聯絡方式",
                value=f"**Email:** {contact['Email']}\n"
                      f"**Discord:** {contact['Discord']}",
                inline=True
            )
            
            embed.set_footer(text="由 MCP Server 提供資訊 | 歡迎加入我們的社群！")
            
            sent = await interaction.followup.send(embed=embed)

            # 工具執行完成後：儲存並分享
            try:
                if is_mongo_enabled():
                    rid = save_tool_run(
                        kind="mcp_community_info",
                        title="社群與網站資訊",
                        description="MCP 工具回傳的社群與網站資訊",
                        data={
                            "community_info": community_info,
                            "website_info": website_info,
                        },
                        guild_id=getattr(interaction.guild, 'id', None),
                        channel_id=getattr(interaction.channel, 'id', None),
                        message_id=getattr(sent, 'id', None),
                        user_id=getattr(interaction.user, 'id', None),
                        username=getattr(interaction.user, 'display_name', None),
                    )
                    if rid:
                        url = build_tool_share_url(rid)
                        await interaction.followup.send(f"🖼️ 可嵌入詳情：{url}")
            except Exception as _e:
                logging.debug(f"[InfoCog] share link (community) skipped: {_e}")
            
        except Exception as e:
            logging.error(f"[InfoCog] 獲取社群資訊失敗: {e}")
            await interaction.followup.send(
                "❌ **無法獲取社群資訊**\n\n"
                "MCP Server 服務暫時不可用，請稍後再試。",
                ephemeral=True
            )

async def setup(bot):
    await bot.add_cog(InfoCog(bot))