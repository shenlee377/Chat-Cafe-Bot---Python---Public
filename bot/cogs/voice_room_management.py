"""Voice room management (Mongo 最終版)

完全移除 SQLite；所有資料改寫入 Mongo：
    - voice_rooms : guild_id, channel_id, owner_id, participants, status, active, settings, last_settings, admins
    - event_logs  : 各種事件 (voice_channel_create/delete, voice_member_activity, voice_permission_change, voice_text_log 等)
使用 Mongo caches (key=channel_cache) 快取頻道成員 5 分鐘。
"""

import os
import asyncio
import logging
import traceback
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, Optional

import discord
from discord.ext import commands, tasks

# Mongo helpers
try:
    from web.db_mongo import (
        voice_rooms_col,
        upsert_voice_room,
        append_voice_participant,
        remove_voice_participant,
        close_voice_room,
        log_event,
        get_note_db,
        get_cache,
        set_cache
    )
except Exception as e:  # pragma: no cover
    logging.error(f"無法載入 Mongo 模組: {e}")
    def voice_rooms_col():
        raise RuntimeError("Mongo 未正確初始化")
    def upsert_voice_room(*a, **k):
        pass
    def append_voice_participant(*a, **k):
        pass
    def remove_voice_participant(*a, **k):
        pass
    def close_voice_room(*a, **k):
        pass
    def log_event(*a, **k):
        pass
    def get_note_db():
        return None
    def get_cache(*a, **k):
        return None
    def set_cache(*a, **k):
        pass

class VoiceRoomManager:
    """核心語音頻道操作 (以 Mongo 為後端)。"""
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.executor = ThreadPoolExecutor(max_workers=3)

    async def initialize(self):  # 兼容舊接口
        return True

    # --------------- Mongo 資料存取輔助 ---------------
    def _get_voice_room(self, channel_id: int) -> Optional[Dict[str, Any]]:
        try:
            return voice_rooms_col().find_one({'channel_id': str(channel_id)})
        except Exception as e:  # pragma: no cover
            logging.error(f"Mongo 查詢 voice_room 失敗: {e}")
            return None

    async def update_channel_settings(self, channel_id: int, settings: Dict[str, Any]) -> bool:
        """更新語音頻道設定 (名稱 / user_limit / bitrate / rtc_region)。"""
        channel_id = int(channel_id)
        channel = self.bot.get_channel(channel_id)
        if not channel:
            for g in self.bot.guilds:
                c = g.get_channel(channel_id)
                if c:
                    channel = c
                    break
        if not channel or not isinstance(channel, discord.VoiceChannel):
            raise ValueError("找不到語音頻道")

        kwargs: Dict[str, Any] = {}
        if 'name' in settings:
            name = str(settings['name']).strip()
            if 1 <= len(name) <= 100:
                kwargs['name'] = name
        if 'user_limit' in settings:
            ul = int(settings['user_limit'])
            if ul < 0: ul = 0
            if ul > 99: ul = 99
            kwargs['user_limit'] = ul
        if 'bitrate' in settings:
            br = int(settings['bitrate'])
            if br < 8000: br = 8000
            if br > 384000: br = 384000
            kwargs['bitrate'] = br
        if 'rtc_region' in settings:
            rv = settings['rtc_region']
            if rv in (None, '', 'auto', 'automatic'):
                kwargs['rtc_region'] = None
            else:
                kwargs['rtc_region'] = str(rv)

        if not kwargs:
            return True

        for attempt in range(3):
            try:
                await channel.edit(**kwargs, reason="voice room update")
                break
            except discord.Forbidden:
                raise
            except discord.HTTPException:
                if attempt == 2:
                    raise
                await asyncio.sleep(1.2)

        # 更新 Mongo 設定
        vr_doc = self._get_voice_room(channel_id)
        merged = (vr_doc.get('settings', {}) if vr_doc else {}).copy()
        merged.update(kwargs)
        try:
            upsert_voice_room(str(channel.guild.id), str(channel.id), str(vr_doc.get('owner_id') if vr_doc else 0),
                              settings=merged, active=True, status='active')
        except Exception as e:  # pragma: no cover
            logging.error(f"寫入 Mongo 設定失敗: {e}")

        await self.update_channel_cache(channel)
        return True

    async def update_channel_cache(self, channel: discord.VoiceChannel):
        try:
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(self.executor, self._update_channel_cache_sync, channel)
        except Exception as e:
            logging.error(f"更新頻道快取失敗: {e}")

    def _update_channel_cache_sync(self, channel: discord.VoiceChannel):
        try:
            members = []
            for m in channel.members:
                try:
                    perms = channel.permissions_for(m)
                    members.append({
                        'id': str(m.id),
                        'display_name': m.display_name,
                        'avatar_url': str(m.avatar.url) if m.avatar else '',
                        'connect': perms.connect,
                        'speak': perms.speak,
                        'joined_at': m.joined_at.isoformat() if m.joined_at else None
                    })
                except Exception:
                    continue
            cache = {}
            try:
                existing = get_cache('channel_cache') or {}
                if isinstance(existing, dict):
                    cache.update(existing)
            except Exception:
                pass
            cache[str(channel.id)] = {
                'guild_id': str(channel.guild.id),
                'channel_id': str(channel.id),
                'members': members,
                'bitrate': channel.bitrate,
                'user_limit': channel.user_limit,
                'rtc_region': str(channel.rtc_region) if channel.rtc_region else 'auto',
                'updated_at': datetime.utcnow().isoformat()
            }
            try:
                set_cache('channel_cache', cache, ttl_seconds=300)
            except Exception:
                pass
        except Exception as e:  # pragma: no cover
            logging.error(f"_update_channel_cache_sync error: {e}")

    async def save_channel_settings_before_delete(self, channel_id):
        """異步保存設置並刪除頻道"""
        try:
            channel = self.bot.get_channel(channel_id)
            if not channel:
                return
            owner_id = None
            vr_doc = self._get_voice_room(channel_id)
            if vr_doc:
                owner_id = vr_doc.get('owner_id')
            if not owner_id:
                owner_id = next((str(m.id) for m in channel.members if m.guild_permissions.manage_channels), None)

            # 記錄頻道的基本設置
            settings = {
                'name': channel.name,
                'user_limit': channel.user_limit,
                'bitrate': channel.bitrate,
                'rtc_region': channel.rtc_region,
                'permissions': {
                    str(target.id): {
                        'type': 'role' if isinstance(target, discord.Role) else 'member',
                        'allow': overwrite.pair()[0].value,
                        'deny': overwrite.pair()[1].value
                    }
                    for target, overwrite in channel.overwrites.items()
                }
            }

            try:
                # 將 rtc_region 轉為字串或 None
                if settings.get('rtc_region'):
                    settings['rtc_region'] = str(settings['rtc_region'])
                upsert_voice_room(
                    str(channel.guild.id),
                    str(channel.id),
                    str(owner_id or 0),
                    status='deleted',
                    active=False,
                    last_settings=settings
                )
                log_event('voice_channel_snapshot', str(owner_id or 0), channel_id=str(channel.id), action='snapshot_before_delete')
            except Exception as e:
                logging.error(f"Mongo 保存頻道設定快照失敗: {e}")

            logging.info(f"Successfully saved settings for channel {channel.name} before deletion")

        except Exception as e:
            print(f"Error saving channel settings before delete: {e}")
            raise

    async def log_permission_change(self, channel_id, user_id, action, details, operator_id):
        """記錄權限變更 (寫入 event_logs)。"""
        try:
            log_event('voice_permission_change', str(operator_id), channel_id=str(channel_id),
                      target_id=str(details.get('target_id')), action=action, details=details)
        except Exception as e:  # pragma: no cover
            logging.error(f"寫入權限變更事件失敗: {e}")

    async def apply_saved_settings(self, channel, owner_id):
        """套用使用者上次的頻道設定 (Mongo: 取最近 deleted 的 last_settings)。"""
        try:
            # 找到最近刪除的紀錄 (使用 updated_at / created_at 排序)
            doc = voice_rooms_col().find_one(
                {'owner_id': str(owner_id), 'status': 'deleted', 'last_settings': {'$exists': True}},
                sort=[('updated_at', -1), ('created_at', -1)]
            )
            if not doc or 'last_settings' not in doc:
                return
            settings = doc['last_settings'] or {}
            # 安全取得欄位
            name = settings.get('name', channel.name)
            user_limit = settings.get('user_limit', 0) or 0
            bitrate = settings.get('bitrate', 96000) or 96000
            rtc_region = settings.get('rtc_region') or None
            await channel.edit(
                name=name,
                user_limit=user_limit,
                bitrate=bitrate,
                rtc_region=rtc_region
            )
            for target_id, perms in settings.get('permissions', {}).items():
                target = channel.guild.get_role(int(target_id)) if perms.get('type') == 'role' else channel.guild.get_member(int(target_id))
                if target:
                    allow = discord.Permissions(perms.get('allow', 0))
                    deny = discord.Permissions(perms.get('deny', 0))
                    await channel.set_permissions(target, overwrite=discord.PermissionOverwrite.from_pair(allow, deny))
            # 黑名單
            for uid in settings.get('blacklist', []):
                m = channel.guild.get_member(int(uid))
                if m:
                    await channel.set_permissions(m, connect=False)
            if settings.get('server_reject'):
                await self.enable_server_reject(channel)
            else:
                await self.disable_server_reject(channel)
            logging.info(f"Successfully applied saved settings for user {owner_id}")
        except Exception as e:
            print(f"Error applying saved settings: {e}")

    async def enable_server_reject(self, channel):
        """啟用伺服器端拒聽設定"""
        # 實作伺服器端拒聽的具體邏輯
        pass

    async def disable_server_reject(self, channel):
        """禁用伺服器端拒聽設定"""
        # 實作禁用伺服器端拒聽的具體邏輯
        pass

    async def track_member_activity(self, member, channel, action_type):
        """記錄成員活動 => event_logs。"""
        try:
            log_event('voice_member_activity', str(member.id), channel_id=str(channel.id), action=action_type)
        except Exception as e:  # pragma: no cover
            print(f"Error tracking member activity: {e}")

    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before, after):
        """處理語音狀態變更"""
        try:
            # 成員加入頻道
            if after.channel and not before.channel:
                await self.track_member_activity(member, after.channel, 'join')
                
            # 成員離開頻道
            elif before.channel and not after.channel:
                await self.track_member_activity(member, before.channel, 'leave')
                
            # 成員在頻道間移動
            elif before.channel and after.channel and before.channel != after.channel:
                await self.track_member_activity(member, before.channel, 'leave')
                await self.track_member_activity(member, after.channel, 'join')
                
            # 成員狀態變更（靜音、拒聽等）
            if before.self_mute != after.self_mute or before.self_deaf != after.self_deaf:
                channel = after.channel or before.channel
                if channel:
                    action = 'status_change'
                    await self.track_member_activity(member, channel, action)
                    
        except Exception as e:
            print(f"Error handling voice state update: {e}")

    async def _init_db(self):  # 保留舊接口 (不再需要)
        return

class VoiceRoomManagement(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        # 以下屬性需位於 __init__ 內部
        self.manager = VoiceRoomManager(bot)
        self.base_path = 'Userfile'
        self.logs_path = os.path.join(self.base_path, 'voice_logs')
        os.makedirs(self.logs_path, exist_ok=True)
        self.executor = ThreadPoolExecutor(max_workers=3)
        self.cache_lock = asyncio.Lock()
        self.create_channel_id = 1317132559305543751  # TODO: 改為設定檔載入
        self.default_category_id = 1037247176671240212  # TODO: 改為設定檔載入
        logging.info(f"VoiceRoomManagement initialized create_channel_id={self.create_channel_id} category={self.default_category_id}")

    # ----------------- 小工具 -----------------
    def _get_active_voice_room_doc(self, channel_id: int) -> Optional[Dict[str, Any]]:
        try:
            return voice_rooms_col().find_one({'channel_id': str(channel_id), 'active': True})
        except Exception:
            return None

    def _is_owner(self, user: discord.abc.User, channel_id: int) -> bool:
        doc = self._get_active_voice_room_doc(channel_id)
        return bool(doc and str(doc.get('owner_id')) == str(user.id))

    async def cog_load(self):
        await self.manager.initialize()
        self.check_channels.start()
        self.empty_channel_check.start()
        self.delete_empty_voice_channels.start()

    def _init_db(self):  # 不再需要 (兼容保留)
        return

    async def log_permission_change(self, channel_id, user_id, action, details, operator_id):
        await self.manager.log_permission_change(channel_id, user_id, action, details, operator_id)

    async def save_channel_settings(self, channel_id):
        try:
            channel = self.bot.get_channel(channel_id)
            if not channel:
                return
            settings = {
                'name': channel.name,
                'user_limit': channel.user_limit,
                'bitrate': channel.bitrate,
                'rtc_region': channel.rtc_region,
                'permissions': {
                    str(target.id): {
                        'type': 'role' if isinstance(target, discord.Role) else 'member',
                        'allow': overwrite.allow.value,
                        'deny': overwrite.deny.value
                    }
                    for target, overwrite in channel.overwrites.items()
                }
            }
            upsert_voice_room(str(channel.guild.id), str(channel.id), '0', last_settings=settings)
            log_event('voice_channel_settings_snapshot', None, channel_id=str(channel.id))
        except Exception as e:
            print(f"Error saving channel settings: {e}")

    async def is_channel_owner(self, ctx, channel_id):
        try:
            doc = voice_rooms_col().find_one({'channel_id': str(channel_id), 'active': True})
            return doc and str(doc.get('owner_id')) == str(ctx.user.id)
        except Exception:
            return False

    async def update_channel_permissions(self, channel_id, settings):
        """更新頻道權限設定"""
        channel = self.bot.get_channel(int(channel_id))
        if not channel:
            return False
            
        try:
            # 更新頻道基本設定
            await channel.edit(
                name=settings.get('name', channel.name),
                user_limit=int(settings.get('user_limit', channel.user_limit))
            )
            
            # 更新成員權限
            for member_data in settings.get('members', []):
                member = channel.guild.get_member(int(member_data['id']))
                if member:
                    overwrite = channel.overwrites_for(member)
                    overwrite.connect = member_data.get('connect', None)
                    overwrite.speak = member_data.get('speak', None)
                    await channel.set_permissions(member, overwrite=overwrite)
            
            # 保存最新設定
            await self.save_channel_settings(channel_id)
            return True
            
        except Exception as e:
            print(f"Error updating permissions: {e}")
            return False

    @tasks.loop(seconds=15)  # 更頻繁地更新
    async def check_channels(self):
        """定期更新所有語音頻道的緩存"""
        try:
            async with self.cache_lock:
                for guild in self.bot.guilds:
                    for channel in guild.voice_channels:
                        try:
                            # Fixed: Use self.manager instead of self
                            await self.manager.update_channel_cache(channel)
                            await asyncio.sleep(1)  # 短暫延遲
                        except Exception as e:
                            print(f"Error updating cache for channel {channel.id}: {str(e)}")
        except Exception as e:
            logging.error(f"Error in check_channels: {str(e)}")

    async def save_channel_settings_before_delete(self, channel_id):
        """統一由 VoiceRoomManager 儲存 (含寫入 Mongo)，此方法僅做轉呼叫以維持向後相容。"""
        try:
            await self.manager.save_channel_settings_before_delete(channel_id)
        except Exception as e:
            print(f"Error delegating save_channel_settings_before_delete: {e}")

    async def apply_saved_settings(self, channel, owner_id):
        # 已由 VoiceRoomManager.apply_saved_settings 實作 (使用 Mongo)；此處保留兼容呼叫
        await self.manager.apply_saved_settings(channel, owner_id)

    async def delete_empty_channel(self, channel_id):
        try:
            # 使用 manager 版本確保寫入 Mongo
            await self.manager.save_channel_settings_before_delete(channel_id)
            channel = self.bot.get_channel(channel_id)
            if channel and len(channel.members) == 0:
                await channel.delete(reason="auto-delete empty voice channel")
                close_voice_room(str(channel.guild.id), str(channel.id))
                log_event('voice_channel_auto_delete', None, channel_id=str(channel.id))
                logging.info(f"Successfully deleted empty channel: {channel.name}")
        except Exception as e:
            print(f"Error deleting channel {channel_id}: {e}")

    @tasks.loop(seconds=5)  # 每5秒檢查一次
    async def empty_channel_check(self):
        """檢查並刪除空的語音頻道"""
        try:
            docs = list(voice_rooms_col().find({'active': True}))
            for doc in docs:
                channel_id = int(doc['channel_id'])
                channel = self.bot.get_channel(channel_id)
                if channel and len(channel.members) == 0:
                    await self.delete_empty_channel(channel_id)
        except Exception as e:
            logging.error(f"Error in empty_channel_check: {e}")

    @empty_channel_check.before_loop
    async def before_empty_channel_check(self):
        """等待機器人準備就緒"""
        await self.bot.wait_until_ready()

    @tasks.loop(minutes=5)
    async def delete_empty_voice_channels(self):
        """定期檢查並刪除空的語音頻道"""
        for guild in self.bot.guilds:
            for channel in guild.voice_channels:
                if len(channel.members) == 0 and channel.id != self.create_channel_id:
                    try:
                        doc = voice_rooms_col().find_one({'channel_id': str(channel.id), 'active': True})
                        if doc:
                            # 儲存最後設定
                            await self.manager.save_channel_settings_before_delete(channel.id)
                            await channel.delete(reason="自動刪除空的語音頻道")
                            close_voice_room(str(guild.id), str(channel.id))
                            logging.info(f"Deleted empty voice channel: {channel.name} ({channel.id})")
                    except Exception as e:
                        logging.error(f"Failed to delete channel {channel.name} ({channel.id}): {e}")

    def cog_unload(self):
        self.check_channels.cancel()
        self.executor.shutdown(wait=True)
        self.empty_channel_check.cancel()
        self.delete_empty_voice_channels.cancel()  # Cancel the task

    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before, after):
        """處理使用者加入創建頻道時的邏輯"""
        try:
            # 詳細的偵錯日誌
            logging.debug("VOICE_STATE_UPDATE member=%s before=%s after=%s", member.id, getattr(before.channel, 'id', None), getattr(after.channel, 'id', None))

            # 檢查是否進入創建頻道
            if not after.channel:
                return

            if after.channel.id == self.create_channel_id:
                logging.info(f"User {member} entered create channel")
                
                # 獲取目標類別
                target_category = self.bot.get_channel(self.default_category_id)
                if not target_category:
                    logging.error(f"Could not find category {self.default_category_id}")
                    return

                try:
                    # 創建新頻道
                    overwrites = {
                        member.guild.default_role: discord.PermissionOverwrite(
                            view_channel=True,
                            connect=True,
                            speak=True
                        ),
                        member: discord.PermissionOverwrite(
                            view_channel=True,
                            connect=True,
                            speak=True,
                            stream=True,
                            manage_channels=True,
                            move_members=True,
                            mute_members=True,
                            deafen_members=True
                        ),
                        member.guild.me: discord.PermissionOverwrite(
                            view_channel=True,
                            connect=True,
                            speak=True,
                            manage_channels=True,
                            move_members=True
                        )
                    }

                    new_channel = await target_category.create_voice_channel(
                        name=f"{member.display_name}的房間",
                        overwrites=overwrites,
                        bitrate=96000,
                        user_limit=99
                    )
                    logging.info(f"Created channel: {new_channel.name} ({new_channel.id})")

                    # 套用上次的設置
                    await self.manager.apply_saved_settings(new_channel, member.id)

                    # 移動用戶
                    await member.move_to(new_channel)
                    logging.info(f"Moved {member} to new channel")

                    # 記錄到 Mongo
                    upsert_voice_room(str(member.guild.id), str(new_channel.id), str(member.id),
                                      status='active', active=True, admins=[], settings={}, participants=[str(member.id)])
                    log_event('voice_channel_create', str(member.id), channel_id=str(new_channel.id))
                    logging.debug("Mongo updated for channel %s", new_channel.id)

                except Exception as e:
                    logging.error(f"Error creating channel: {str(e)}")
                    traceback.print_exc()

        except Exception as e:
            logging.error(f"Error in voice_state_update: {str(e)}")
            traceback.print_exc()

    @commands.Cog.listener()
    async def on_message(self, message):
        if isinstance(message.channel, discord.TextChannel):
            # 檢查是否為語音頻道的文字頻道
            if message.channel.category and message.channel.name.endswith('-text'):
                try:
                    log_event('voice_text_log', str(message.author.id), channel_id=str(message.channel.id), content=message.content[:1000])
                except Exception as e:
                    logging.error(f"寫入文字日誌失敗: {e}")

    # (所有斜線指令已移除，集中於 voice_slash.py)


async def setup(bot):
    await bot.add_cog(VoiceRoomManagement(bot))