"""Discord bot cog for chat-related commands and functionalities."""
import discord
from discord.ext import commands

class ChatCog(commands.Cog):
    """A cog for managing chat-related commands and functionalities."""
    
    def __init__(self, bot):
        self.bot = bot

    @discord.app_commands.command(name='聊天', description='發布內容到指定的文字頻道')
    @commands.has_permissions(administrator=True)
    async def announce(self, interaction: discord.Interaction, message: str, message_id: str = None):
        """Send an announcement to a specified channel, optionally replying to a specific message."""
        if not message:
            await interaction.response.send_message('請提供文字內容！使用方式：/聊天 <內容> [message_id]', ephemeral=True)
            return

        # 先回應交互以避免逾時
        await interaction.response.defer(ephemeral=True)

        announcement_channel = self.bot.get_channel(630009594760134676)
        if not announcement_channel:
            await interaction.followup.send('找不到文字頻道！請確認頻道ID是否正確。', ephemeral=True)
            return

        webhook = await announcement_channel.create_webhook(name=interaction.user.name)
        
        try:
            embed = discord.Embed(
                title='注意看',
                description=message,
                color=discord.Color.blue()
            )
            
            # Check for reply target message
            reference_message = None
            
            # If message_id is provided, try to fetch that message
            if message_id:
                try:
                    reference_message = await announcement_channel.fetch_message(int(message_id))
                except (discord.NotFound, ValueError, AttributeError):
                    await interaction.followup.send(f'找不到ID為 {message_id} 的訊息。', ephemeral=True)
                    await webhook.delete()
                    return
            else:
                # Check if interaction itself is a reply
                if hasattr(interaction, 'message') and interaction.message and hasattr(interaction.message, 'reference') and interaction.message.reference:
                    try:
                        original_message_id = interaction.message.reference.message_id
                        reference_message = await announcement_channel.fetch_message(int(original_message_id))
                    except (discord.NotFound, ValueError, AttributeError):
                        # If target message not found, just send without reply
                        reference_message = None
            
            if reference_message:
                # Send as reply
                await webhook.send(
                    embed=embed,
                    username=interaction.user.name,
                    avatar_url=interaction.user.display_avatar.url,
                    reference=reference_message
                )
            else:
                # Send as regular message
                await webhook.send(
                    embed=embed,
                    username=interaction.user.name,
                    avatar_url=interaction.user.display_avatar.url
                )
            
            await webhook.delete()
            await interaction.followup.send('訊息已發送！', ephemeral=True)
        except (discord.HTTPException, discord.NotFound) as e:
            await interaction.followup.send(f'發生錯誤：{str(e)}', ephemeral=True)
            if webhook:
                await webhook.delete()

    @discord.app_commands.command(name='編輯聊天', description='編輯機器人發送的訊息')
    @commands.has_permissions(administrator=True)
    async def edit_message(self, interaction: discord.Interaction, message_id: str, new_content: str):
        """Edit a bot message."""
        await interaction.response.defer(ephemeral=True)
        
        announcement_channel = self.bot.get_channel(630009594760134676)
        if not announcement_channel:
            await interaction.followup.send('找不到文字頻道！請確認頻道ID是否正確。', ephemeral=True)
            return
        
        try:
            # Try to fetch and edit the message
            target_message = await announcement_channel.fetch_message(int(message_id))
            
            # Check if message is from this bot
            if target_message.author != self.bot.user:
                await interaction.followup.send('只能編輯機器人發送的訊息。', ephemeral=True)
                return
            
            # Create new embed
            new_embed = discord.Embed(
                title='注意看',
                description=new_content,
                color=discord.Color.blue()
            )
            
            await target_message.edit(embed=new_embed)
            await interaction.followup.send('訊息已編輯！', ephemeral=True)
            
        except (discord.NotFound, ValueError):
            await interaction.followup.send(f'找不到ID為 {message_id} 的訊息。', ephemeral=True)
        except discord.HTTPException as e:
            await interaction.followup.send(f'編輯訊息時發生錯誤：{str(e)}', ephemeral=True)
    

async def setup(bot):
    cog = ChatCog(bot)
    await bot.add_cog(cog)
