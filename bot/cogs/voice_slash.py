import discord
from discord import app_commands
from discord.ext import commands
from bot.cogs.voice_room_management import VoiceRoomManager

# Mongo helpers
try:
    from web.db_mongo import voice_rooms_col, upsert_voice_room, log_event
except Exception:
    def voice_rooms_col():
        raise RuntimeError("Mongo 未初始化")
    def upsert_voice_room(*a, **k):
        pass
    def log_event(*a, **k):
        pass

class VoiceSlash(commands.Cog):
    """語音頻道快捷設定 Slash 指令 (以使用者為中心)。"""

    def __init__(self, bot):
        self.bot = bot
        # 屬性需縮排在 __init__ 內
        self.voice_room_manager = VoiceRoomManager(bot)

    # 取得互動中的成員 (確保是 discord.Member 而非僅是 User)
    def _resolve_member(self, interaction: discord.Interaction) -> discord.Member | None:
        """確保 interaction.user 轉為 guild Member。"""
        if isinstance(interaction.user, discord.Member):
            return interaction.user
        if interaction.guild:
            return interaction.guild.get_member(getattr(interaction.user, 'id', 0))
        return None

    def _ensure_owner_channel(self, member: discord.Member):
        """從資料庫確認 member 是否為其語音房擁有者並回傳頻道。"""
        if not member or not member.guild:
            return None
        # 先用當前語音頻道比對 Mongo
        if getattr(member, 'voice', None) and member.voice and member.voice.channel:
            try:
                doc = voice_rooms_col().find_one({
                    'channel_id': str(member.voice.channel.id),
                    'owner_id': str(member.id),
                    'active': True
                })
                if doc:
                    return member.voice.channel
            except Exception:
                pass
        # 再次透過 owner 查詢
        try:
            doc = voice_rooms_col().find_one({'owner_id': str(member.id), 'active': True})
            if doc:
                return self.bot.get_channel(int(doc['channel_id']))
        except Exception:
            pass
        return None

    @app_commands.command(name="rename_channel", description="重命名你的語音頻道")
    async def rename_channel(self, interaction: discord.Interaction, name: str):
        """重命名語音頻道"""
        await self._update_channel(interaction, {'name': name})

    @app_commands.command(name="set_bitrate", description="設置語音頻道的音頻碼率")
    async def set_bitrate(self, interaction: discord.Interaction, bitrate: int):
        """設置語音頻道的音頻碼率"""
        await self._update_channel(interaction, {'bitrate': bitrate})

    @app_commands.command(name="set_rtc_region", description="設置語音頻道的伺服器位置")
    async def set_rtc_region(self, interaction: discord.Interaction, rtc_region: str):
        """設置語音頻道的伺服器位置"""
        await self._update_channel(interaction, {'rtc_region': rtc_region})

    @app_commands.command(name="set_user_limit", description="設定語音頻道人數上限 (0=無限制, 最大99)")
    async def set_user_limit(self, interaction: discord.Interaction, user_limit: int):
        await self._update_channel(interaction, {'user_limit': user_limit})

    @app_commands.command(name="set_region", description="以友好名稱設定語音地區 (中文/英文/auto)")
    async def set_region(self, interaction: discord.Interaction, region: str):
        mapping = {
            "美國西部": "us-west", "美國東部": "us-east", "美國中部": "us-central", "美國南部": "us-south",
            "新加坡": "singapore", "日本": "japan", "巴西": "brazil", "香港": "hongkong", "雪梨": "sydney",
            "南非": "southafrica", "韓國": "south-korea", "鹿特丹": "rotterdam", "歐洲": "rotterdam", "自動": None
        }
        allowed = { 'brazil','hongkong','india','japan','rotterdam','singapore','south-korea','southafrica','sydney',
                    'us-central','us-east','us-south','us-west'}
        raw = region.strip()
        lower = raw.lower().replace('_','-')
        if lower == 'south-africa':
            lower = 'southafrica'
        if raw in mapping:
            value = mapping[raw]
        elif lower in allowed:
            value = lower
        elif lower in ('auto','automatic','自動'):
            value = None
        else:
            await interaction.response.send_message("無效地區代碼", ephemeral=True)
            return
        await self._update_channel(interaction, {'rtc_region': value})

    @app_commands.command(name="add_admin", description="新增語音頻道管理員")
    async def add_admin(self, interaction: discord.Interaction, user: discord.Member):
        try:
            member = self._resolve_member(interaction)
            if not member:
                await interaction.response.send_message("無法解析身分", ephemeral=True)
                return
            channel = self._ensure_owner_channel(member)
            if not channel:
                await interaction.response.send_message("你必須在自己擁有的語音頻道內", ephemeral=True)
                return
            # 更新資料庫 admins
            doc = voice_rooms_col().find_one({'channel_id': str(channel.id), 'active': True}) or {}
            admins = doc.get('admins', [])
            if str(user.id) in admins:
                await interaction.response.send_message(f"{user.display_name} 已是管理員", ephemeral=True)
                return
            admins.append(str(user.id))
            upsert_voice_room(str(channel.guild.id), str(channel.id), str(doc.get('owner_id') or member.id), admins=admins, active=True, status='active')
            await channel.set_permissions(user, manage_channels=True, move_members=True, mute_members=True, connect=True, speak=True)
            await interaction.response.send_message(f"已新增 {user.display_name} 為管理員", ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(f"新增失敗: {e}", ephemeral=True)

    @app_commands.command(name="mute_member", description="禁言某人")
    async def mute_member(self, interaction: discord.Interaction, member: discord.Member):
        """禁言某人"""
        await self._update_member_permissions(interaction, member, mute=True)

    @app_commands.command(name="unmute_member", description="解除禁言某人")
    async def unmute_member(self, interaction: discord.Interaction, member: discord.Member):
        """解除禁言某人"""
        await self._update_member_permissions(interaction, member, mute=False)

    @app_commands.command(name="blacklist_member", description="將某人加入黑名單")
    async def blacklist_member(self, interaction: discord.Interaction, member: discord.Member):
        """將某人加入黑名單"""
        await self._update_member_permissions(interaction, member, blacklist=True)

    @app_commands.command(name="unblacklist_member", description="將某人移出黑名單")
    async def unblacklist_member(self, interaction: discord.Interaction, member: discord.Member):
        """將某人移出黑名單"""
        await self._update_member_permissions(interaction, member, blacklist=False)

    @app_commands.command(name="enable_server_reject", description="開啟伺服器端拒聽")
    async def enable_server_reject(self, interaction: discord.Interaction, member: discord.Member):
        """開啟伺服器端拒聽"""
        await self._update_server_reject(interaction, member, enable=True)

    @app_commands.command(name="disable_server_reject", description="關閉伺服器端拒聽")
    async def disable_server_reject(self, interaction: discord.Interaction, member: discord.Member):
        """關閉伺服器端拒聽"""
        await self._update_server_reject(interaction, member, enable=False)

    async def _update_channel(self, interaction, settings):
        """更新頻道設置"""
        try:
            if not interaction.guild:
                await interaction.response.send_message("此指令只能在伺服器內使用", ephemeral=True)
                return
            member = self._resolve_member(interaction)
            if not member:
                await interaction.response.send_message("無法解析你的身分資料 (Member 物件)", ephemeral=True)
                return
            # 擁有者頻道解析
            channel = self._ensure_owner_channel(member)
                
            if not channel:
                await interaction.response.send_message("你沒有創建任何語音頻道或不在自己的語音頻道中！", ephemeral=True)
                return

            # 驗證設定參數
            validated_settings = {}
            
            # 處理名稱
            if 'name' in settings:
                validated_settings['name'] = str(settings['name'])
                
            # 處理比特率，確保在有效範圍內
            if 'bitrate' in settings:
                bitrate = int(settings['bitrate'])
                if bitrate < 8000:
                    bitrate = 8000
                elif bitrate > 384000:
                    bitrate = 384000
                validated_settings['bitrate'] = bitrate
                
            # 處理RTC區域
            if 'rtc_region' in settings:
                region = settings['rtc_region']
                if region.lower() == 'auto' or region.lower() == 'automatic' or region.lower() == '':
                    validated_settings['rtc_region'] = None
                else:
                    validated_settings['rtc_region'] = region
                    
            # 處理用戶限制
            if 'user_limit' in settings:
                user_limit = int(settings.get('user_limit', 0))
                if user_limit < 0:
                    user_limit = 0
                elif user_limit > 99:  # Discord 允許的最大值
                    user_limit = 99
                validated_settings['user_limit'] = user_limit

            # 如果沒有有效設定值，返回成功
            if not validated_settings:
                await interaction.response.send_message("沒有可更新的設定", ephemeral=True)
                return

            # 使用VoiceRoomManager更新設定
            try:
                success = await self.voice_room_manager.update_channel_settings(channel.id, validated_settings)
                if not success:
                    await interaction.response.send_message("更新頻道設置失敗，請稍後再試", ephemeral=True)
                    return
                
                # 回應用戶
                settings_str = ", ".join([f"{k}: {v}" for k, v in validated_settings.items()])
                await interaction.response.send_message(f"頻道設置已更新: {settings_str}", ephemeral=True)
                
            except discord.Forbidden as e:
                await interaction.response.send_message(f"機器人缺少必要權限: {e}", ephemeral=True)
            except discord.HTTPException as e:
                await interaction.response.send_message(f"Discord API錯誤: {e}", ephemeral=True)
            except ValueError as e:
                await interaction.response.send_message(f"參數錯誤: {e}", ephemeral=True)
            except Exception as e:
                print(f"更新頻道設定時發生未預期的錯誤: {e}")
                import traceback
                traceback.print_exc()
                await interaction.response.send_message(f"更新頻道設置時發生錯誤: {e}", ephemeral=True)
            
        except Exception as e:
            print(f"執行_update_channel命令時發生錯誤: {e}")
            import traceback
            traceback.print_exc()
            await interaction.response.send_message(f"操作頻道設置時發生未知錯誤: {e}", ephemeral=True)

    async def _update_member_permissions(self, interaction, member, mute=None, blacklist=None):
        """更新成員權限"""
        try:
            if not interaction.guild:
                await interaction.response.send_message("此指令只能在伺服器內使用", ephemeral=True)
                return
            owner_member = self._resolve_member(interaction)
            if not owner_member:
                await interaction.response.send_message("無法解析你的身分資料 (Member 物件)", ephemeral=True)
                return
            # 擁有者頻道解析
            channel = self._ensure_owner_channel(owner_member)
                
            if not channel:
                await interaction.response.send_message("你沒有創建任何語音頻道或不在自己的語音頻道中！", ephemeral=True)
                return

            # 修改權限
            try:
                if mute is not None:
                    await channel.set_permissions(member, speak=not mute)
                if blacklist is not None:
                    await channel.set_permissions(member, connect=not blacklist)

                # 保存設定到資料庫
                await self._save_channel_settings(channel)
                
                # 設定成功訊息
                action = ""
                if mute is not None:
                    action = "禁言" if mute else "解除禁言"
                if blacklist is not None:
                    action = "加入黑名單" if blacklist else "移出黑名單"
                
                await interaction.response.send_message(f"已{action}: {member.display_name}", ephemeral=True)
                
            except discord.Forbidden as e:
                await interaction.response.send_message(f"機器人缺少必要權限: {e}", ephemeral=True)
            except Exception as e:
                print(f"設定成員權限時發生錯誤: {e}")
                import traceback
                traceback.print_exc()
                await interaction.response.send_message(f"更新成員權限時發生錯誤: {e}", ephemeral=True)
                
        except Exception as e:
            print(f"執行_update_member_permissions命令時發生錯誤: {e}")
            import traceback
            traceback.print_exc()
            await interaction.response.send_message(f"操作成員權限時發生未知錯誤: {e}", ephemeral=True)

    async def _update_server_reject(self, interaction, member, enable):
        """更新伺服器端拒聽設置"""
        try:
            if not interaction.guild:
                await interaction.response.send_message("此指令只能在伺服器內使用", ephemeral=True)
                return
            owner_member = self._resolve_member(interaction)
            if not owner_member:
                await interaction.response.send_message("無法解析你的身分資料 (Member 物件)", ephemeral=True)
                return
            # 擁有者頻道解析
            channel = self._ensure_owner_channel(owner_member)
                
            if not channel:
                await interaction.response.send_message("你沒有創建任何語音頻道或不在自己的語音頻道中！", ephemeral=True)
                return

            # 修改伺服器端拒聽設定
            try:
                if enable:
                    await self.voice_room_manager.enable_server_reject(channel)
                    action = "開啟"
                else:
                    await self.voice_room_manager.disable_server_reject(channel)
                    action = "關閉"

                # 保存設定到資料庫
                await self._save_channel_settings(channel)
                
                await interaction.response.send_message(f"已{action}伺服器端拒聽: {member.display_name}", ephemeral=True)
                
            except discord.Forbidden as e:
                await interaction.response.send_message(f"機器人缺少必要權限: {e}", ephemeral=True)
            except Exception as e:
                print(f"設定伺服器端拒聽時發生錯誤: {e}")
                import traceback
                traceback.print_exc()
                await interaction.response.send_message(f"更新伺服器端拒聽設定時發生錯誤: {e}", ephemeral=True)
                
        except Exception as e:
            print(f"執行_update_server_reject命令時發生錯誤: {e}")
            import traceback
            traceback.print_exc()
            await interaction.response.send_message(f"操作伺服器端拒聽設定時發生未知錯誤: {e}", ephemeral=True)

    async def _get_user_channel(self, user_id):
        """獲取使用者創建的語音頻道"""
        doc = voice_rooms_col().find_one({'owner_id': str(user_id), 'active': True})
        if doc:
            return self.bot.get_channel(int(doc['channel_id']))
        return None

    async def _save_channel_settings(self, channel):
        """儲存頻道設定"""
        try:
            settings = {
                'name': channel.name,
                'user_limit': channel.user_limit,
                'bitrate': channel.bitrate,
                'region': str(channel.rtc_region),
                'permissions': {}
            }

            for target, overwrite in channel.overwrites.items():
                settings['permissions'][str(target.id)] = {
                    'type': 'role' if isinstance(target, discord.Role) else 'member',
                    'allow': overwrite.pair()[0].value,
                    'deny': overwrite.pair()[1].value
                }

            upsert_voice_room(str(channel.guild.id), str(channel.id), '0', last_settings=settings, settings=settings, active=True, status='active')
            log_event('voice_channel_settings_snapshot', None, channel_id=str(channel.id))

        except Exception as e:
            print(f"Error saving channel settings: {e}")

async def setup(bot):
    await bot.add_cog(VoiceSlash(bot))
