import discord
from discord.ext import commands
from typing import Optional, Dict, Any
import asyncio
import json
import os
from flask import Flask
from datetime import datetime  # 添加這行
from config import Config
import logging
import traceback  # 新增匯入 traceback 模組
try:
    from web.db_mongo import set_cache, get_cache
except Exception:
    def set_cache(*a, **k):
        pass
    def get_cache(*a, **k):
        return None

# 取得專案根目錄路徑
project_root = os.path.dirname(os.path.abspath(__file__))

# 初始化共享變量
bot: Optional[commands.Bot] = None
app: Optional[Flask] = None
pending_updates: Dict[str, Any] = {}
log_handler = None  # 添加日誌處理器變量

# 新增 bot 狀態變數
bot_status = "not_started"  # 可能的值: not_started, initializing, connecting, connected, ready, disconnected, error

# Function to retrieve configuration
def get_config():
    """Return a dictionary-like object for configuration access"""
    class ConfigWrapper:
        def __init__(self, config_class):
            self.config = config_class

        def get(self, key, default=None):
            return getattr(self.config, key, default)
    
    return ConfigWrapper(Config)

# 確認 Bot 狀態的函數
def is_bot_ready():
    """僅以記憶體變數與 Mongo 快取判斷 Bot 是否 ready（已移除本地 JSON 判斷）。"""
    global bot, bot_status
    if bot_status == "ready":
        return True
    try:
        cache_status = get_cache('bot_status')
        if cache_status and cache_status.get('status') == 'ready':
            return True
    except Exception:
        pass
    if bot and hasattr(bot, 'is_ready'):
        try:
            return bot.is_ready()
        except Exception:
            pass
    return bot is not None and getattr(bot, 'user', None) is not None

# Initialize Flask app
app = Flask(__name__)

def update_bot_status(status: str, error_message: str = None) -> None:
    """更新機器人狀態（僅寫 Mongo，不再寫本地 JSON）。"""
    global bot_status
    bot_status = status
    status_data = {
        'status': status,
        'updated_at': datetime.now().isoformat(),
        'error': error_message
    }
    try:
        set_cache('bot_status', status_data, ttl_seconds=3600)
    except Exception as me:  # pragma: no cover
        print(f"[Cache] 無法寫入 bot_status 至 Mongo: {me}")
    print(f"Bot status updated: {status}")

# 初始化 Discord bot
def init_bot(token: str) -> commands.Bot:
    global bot, bot_status
    if bot is None or not hasattr(bot, 'user') or bot.user is None:
        update_bot_status("initializing")
        
        intents = discord.Intents.default()
        intents.message_content = True
        intents.members = True
        intents.guilds = True
        intents.voice_states = True
        
        bot = commands.Bot(command_prefix='!', intents=intents)
        
        # 添加就緒事件處理器
        @bot.event
        async def on_ready():
            update_bot_status("ready")
            print(f"Bot is ready! Logged in as {bot.user.name} ({bot.user.id})")
            
            # 將伺服器信息寫入快取文件以供網頁使用
            await cache_guild_info()
            
        @bot.event
        async def on_disconnect():
            update_bot_status("disconnected")
            print("Bot disconnected from Discord")
            
        @bot.event
        async def on_error(event, *args, **kwargs):
            error_msg = f"Error in {event}: {args}, {kwargs}"
            update_bot_status("error", error_msg)
            print(error_msg)
            
    return bot

async def cache_guild_info():
    """快取伺服器資訊到 Mongo (不再寫入本地 JSON)。"""
    if not bot or not hasattr(bot, 'guilds'):
        return
    guild_info = {}
    try:
        for guild in bot.guilds:
            guild_data = {
                "id": str(guild.id),
                "name": guild.name,
                "member_count": guild.member_count,
                "created_at": guild.created_at.isoformat(),
                "icon_url": str(guild.icon.url) if guild.icon else None,
                "description": guild.description or "無描述",
                "channel_count": len(guild.channels),
                "text_channel_count": len(guild.text_channels),
                "voice_channel_count": len(guild.voice_channels),
                "role_count": len(guild.roles),
                "emoji_count": len(guild.emojis),
                "channels": [
                    {"id": str(ch.id), "name": ch.name, "type": str(ch.type)}
                    for ch in guild.channels
                ]
            }
            guild_info[str(guild.id)] = guild_data
        try:
            set_cache('guild_info_cache', guild_info, ttl_seconds=3600)
        except Exception as me:  # pragma: no cover
            print(f"[Cache] 寫入 guild_info_cache 失敗: {me}")
        print(f"Guild info cached for {len(guild_info)} guilds (Mongo)")
    except Exception as e:
        print(f"Error caching guild info: {e}")

def get_bot() -> Optional[commands.Bot]:
    """獲取 bot 實例，並嘗試透過多種方式確認其有效性"""
    global bot, bot_status
    
    # 檢查 bot 是否已存在
    if bot is not None:
        # 如果 bot 存在但狀態不是 ready，檢查 bot 的實際狀態
        try:
            if hasattr(bot, 'is_ready') and bot.is_ready():
                update_bot_status("ready")
                return bot
            elif hasattr(bot, 'user') and bot.user is not None:
                return bot
        except Exception as e:
            print(f"Error checking bot status: {e}")
    
    # 如果 bot 不存在或未就緒，嘗試從主程序匯入
    try:
        import sys
        import importlib
        
        # 如果我們在 web 目錄中，需要調整路徑
        current_dir = os.path.dirname(__file__)
        if os.path.basename(current_dir) == 'web':
            sys.path.append(os.path.dirname(current_dir))
        else:
            sys.path.append(os.path.dirname(os.path.dirname(__file__)))
            
        # 嘗試從 bot.py 中獲取 bot 實例
        try:
            # 首先嘗試直接導入
            from bot import bot as imported_bot
            if imported_bot is not None:
                bot = imported_bot
                if hasattr(bot, 'is_ready') and bot.is_ready():
                    update_bot_status("ready")
                return bot
        except ImportError:
            # 如果直接導入失敗，嘗試動態導入
            try:
                bot_module = importlib.import_module('bot')
                if hasattr(bot_module, 'bot'):
                    bot = bot_module.bot
                    if hasattr(bot, 'is_ready') and bot.is_ready():
                        update_bot_status("ready")
                    return bot
            except Exception as e2:
                print(f"動態導入 bot 失敗: {e2}")
    except Exception as e:
        print(f"從 bot.py 獲取 bot 實例失敗: {e}")
    
    # 如果無法獲取 bot 實例，確認是否存在可用的 token
    if bot is None and hasattr(Config, 'DISCORD_TOKEN') and Config.DISCORD_TOKEN:
        # 創建新的 bot 實例
        bot = init_bot(Config.DISCORD_TOKEN)
        print("Created new bot instance but it is not connected to Discord yet")
    
    # 如果還是無法獲取，返回 None
    return bot

def get_cached_guild_info():
    """從 Mongo 快取獲取伺服器資訊（不再讀取本地檔案）。"""
    try:
        data = get_cache('guild_info_cache')
        if isinstance(data, dict):
            return data
        return {}
    except Exception as e:
        print(f"讀取 Mongo guild_info_cache 時出錯: {e}")
        return {}

def queue_update(update_data: Dict[str, Any]) -> None:
    """排入待處理更新。優先寫入 Mongo（pending_updates collection），失敗則回退至檔案。"""
    try:
        from web.db_mongo import enqueue_update
        enqueue_update(update_data)
    except Exception as e:  # pragma: no cover
        print(f"Error enqueue_update (Mongo) : {e}")

async def broadcast_voice_update(channel_id: int, data: Dict[str, Any]) -> None:
    """廣播語音頻道更新"""
    update_data = {
        'type': 'voice_update',
        'channel_id': channel_id,
        'data': data,
        'timestamp': datetime.now().isoformat()
    }
    
    # 寫入更新檔案
    queue_update(update_data)