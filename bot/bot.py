"""Discord Bot 主程式（已移除 SQLite，全面使用 MongoDB）。"""
import logging
import asyncio
import discord
import os
import json
import sys
from datetime import datetime
from discord.ext import commands, tasks
try:
    from web.db_mongo import set_cache as mongo_set_cache, get_cache as mongo_get_cache, users_col, get_user_by_account
except Exception:
    def mongo_set_cache(*a, **k):
        pass
    def mongo_get_cache(*a, **k):
        return None
    def users_col(): return None  # type: ignore
    def get_user_by_account(*a, **k): return None  # type: ignore

# 取得專案根目錄
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from config import Config
import shared_config  # 確保導入 shared_config
from bot.cog_loader import load_all_cogs, sync_app_commands, get_last_load_result, get_last_sync_result
from bot.utils.input_handler import init_input_handler

# Configuration
ANNOUNCEMENT_CHANNEL_ID = 834770383323791420

# Logging & legacy path (遺漏補回)
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__))) if 'project_root' not in globals() else project_root
LOG_FILE = os.path.join(project_root, 'Userfile', 'bot.log')
LEGACY_SQLITE_PATH = os.path.join(project_root, 'Userfile', 'userdata.db')

# Voice Channel Configuration
VOICE_CREATE_CHANNEL_ID = 1317132559305543751
VOICE_CATEGORY_ID = 1037247176671240212
VOICE_MANAGED_PREFIX = os.getenv('VOICE_MANAGED_PREFIX', '').strip()

# 受管語音頻道 ID 集合（只刪除這些）
managed_voice_channel_ids = set()

def register_managed_voice_channel(channel_id: int, persist: bool = True):
    """供其他 Cog 呼叫，註冊由機器人建立的語音頻道。"""
    managed_voice_channel_ids.add(int(channel_id))
    if persist:
        try:
            mongo_set_cache('managed_voice_channels', list(managed_voice_channel_ids), ttl_seconds=30*24*3600)
        except Exception:
            pass

def load_managed_voice_channels():
    """啟動時載入已註冊的受管頻道清單。"""
    try:
        data = mongo_get_cache('managed_voice_channels')
        if isinstance(data, list):
            for cid in data:
                try:
                    managed_voice_channel_ids.add(int(cid))
                except Exception:
                    continue
            logging.info(f"載入受管語音頻道 {len(managed_voice_channel_ids)} 個: {sorted(managed_voice_channel_ids)}")
        else:
            logging.info("尚無受管語音頻道快取，首次啟動或尚未建立")
    except Exception as e:
        logging.error(f"載入受管語音頻道失敗: {e}")

def is_managed_voice_channel(channel: discord.VoiceChannel):
    # 僅允許刪除已註冊之頻道，prefix 只作為審核輔助（不再單獨決定刪除）
    return channel.id in managed_voice_channel_ids

class WebSocketHandler(logging.StreamHandler):
    """自訂 Handler：保留記憶體最近日誌，並可選擇寫入本地檔案 + Mongo + R2。

    Mongo / R2 寫入邏輯委派給 log_utils.persist_log_line (若啟用)。
    """
    def __init__(self, log_file=None):
        super().__init__()
        self.log_buffer = []
        self.max_buffer_size = 1000
        self.log_file = log_file
        self.file_handler = None
        try:
            from log_utils import init_log_backends
            init_log_backends()
        except Exception:
            pass
        if log_file:
            self.file_handler = logging.FileHandler(log_file, mode='a', encoding='utf-8')
            self.file_handler.setFormatter(logging.Formatter('%(asctime)s:%(levelname)s:%(message)s'))
    def emit(self, record):
        log_entry = self.format(record)
        self.log_buffer.append(log_entry)
        if len(self.log_buffer) > self.max_buffer_size:
            self.log_buffer = self.log_buffer[-self.max_buffer_size:]
        # 本地檔案
        if self.file_handler:
            self.file_handler.emit(record)
        # Mongo / R2
        try:
            from log_utils import persist_log_line
            persist_log_line(record.levelname, record.getMessage(), log_entry + ('\n' if not log_entry.endswith('\n') else ''))
        except Exception:
            pass
        # 控制台輸出
        print(log_entry)
    def get_logs(self, max_lines=100):
        return '\n'.join(self.log_buffer[-max_lines:])

log_handler = WebSocketHandler(LOG_FILE)
log_handler.setFormatter(logging.Formatter('%(asctime)s:%(levelname)s:%(message)s'))
root_logger = logging.getLogger()
root_logger.setLevel(logging.INFO)
root_logger.addHandler(log_handler)
for ln in ('werkzeug','discord'):
    lg = logging.getLogger(ln)
    lg.setLevel(logging.INFO)
    lg.addHandler(log_handler)
    if ln=='werkzeug':
        lg.propagate = False
shared_config.log_handler = log_handler

def get_logs(max_lines=100):
    return log_handler.get_logs(max_lines)

intents = discord.Intents.default()
intents.message_content = True
intents.members = True
intents.guilds = True
intents.voice_states = True

def _cache_status(payload: dict):
    """統一寫入 Mongo bot_status（保留舊欄位名稱兼容）。"""
    base = {
        'updated_at': datetime.now().isoformat()
    }
    # 兼容舊欄位: 若沒有 timestamp/heartbeat 則填入
    if 'start_time' in payload and 'timestamp' not in payload:
        payload['timestamp'] = payload['start_time']
    if 'last_heartbeat' in payload and 'heartbeat' not in payload:
        payload['heartbeat'] = payload['last_heartbeat']
    data = {**payload, **base}
    try:
        mongo_set_cache('bot_status', data, ttl_seconds=3600)
    except Exception:
        pass

def update_runtime_status(status: str, message: str = None, include_dynamic: bool = False):
    """高階狀態更新：status, 可選 message；include_dynamic=True 時附加即時統計。"""
    payload = {
        'status': status,
        'start_time': getattr(bot, 'start_time', None) or datetime.now().isoformat(),
    }
    if message:
        payload['message'] = message
    if hasattr(bot, 'user') and bot.user:
        payload['bot_name'] = bot.user.name
        payload['bot_id'] = str(bot.user.id)
    if include_dynamic and hasattr(bot, 'is_ready') and bot.is_ready():
        try:
            payload.update({
                'latency_ms': round(getattr(bot, 'latency', 0) * 1000, 2) if getattr(bot, 'latency', None) is not None else None,
                'guild_count': len(bot.guilds) if hasattr(bot, 'guilds') else None,
                'voice_connections': len(bot.voice_clients) if hasattr(bot, 'voice_clients') else None,
                'last_heartbeat': datetime.now().isoformat()
            })
        except Exception:
            pass
    _cache_status(payload)
    shared_config.bot_status = status

@tasks.loop(minutes=10)
async def guild_snapshot_task():
    """每 10 分鐘擷取一次 Guild 快照統計，保存最近約 7 天 (保留 1000 筆上限)。"""
    try:
        if not shared_config.bot or not getattr(shared_config.bot, 'is_ready', lambda: False)():
            return
        b = shared_config.bot
        for g in b.guilds:
            try:
                voice_channels = [c for c in g.channels if str(c.type) == 'voice']
                text_channels = [c for c in g.channels if str(c.type) == 'text']
                bots = sum(1 for m in g.members if getattr(m, 'bot', False))
                online = sum(1 for m in g.members if str(getattr(m, 'status', 'offline')) != 'offline')
                snap = {
                    'guild_id': str(g.id),
                    'timestamp': datetime.utcnow().isoformat(),
                    'member_count': getattr(g, 'member_count', len(g.members)),
                    'online_members': online,
                    'bot_count': bots,
                    'human_count': getattr(g, 'member_count', len(g.members)) - bots,
                    'voice_channels': len(voice_channels),
                    'text_channels': len(text_channels),
                    'roles': len(g.roles)
                }
                key = 'guild_snapshots'
                cache = mongo_get_cache(key) or []
                if not isinstance(cache, list):
                    cache = []
                cache.append(snap)
                if len(cache) > 1000:
                    cache = cache[-1000:]
                mongo_set_cache(key, cache, ttl_seconds=14*24*3600)
            except Exception as ig:
                logging.error(f"寫入 guild 快照失敗: {ig}")
    except Exception as e:
        logging.error(f"guild_snapshot_task 例外: {e}")

class CustomBot(commands.Bot):
    async def setup_hook(self):
        update_runtime_status('loading_cogs', '正在載入模組...')
        self.loop.create_task(process_updates())
        update_voice_channels.start()
        # 啟動 guild 快照任務
        if not guild_snapshot_task.is_running():
            guild_snapshot_task.start()
        logging.info("Bot setup hook completed, background tasks started")
    async def on_connect(self):
        shared_config.bot = self
        update_runtime_status('connected', '已連上 Discord Gateway')
        logging.info("Bot connected, updated shared_config.bot")
    async def on_disconnect(self):
        update_runtime_status('disconnected', '連線中斷')
        logging.info("Bot disconnected, updated shared_config.bot_status")
    async def close(self):
        # 標記為 stopping 並更新 Presence
        try:
            update_runtime_status('stopping', '目前正在下線中...')
            if hasattr(self, 'change_presence'):
                try:
                    await self.change_presence(status=discord.Status.idle, activity=discord.Game(name='目前正在下線中...'))
                except Exception as pe:
                    logging.warning(f"更新 Presence 失敗: {pe}")
        except Exception:
            pass
        await super().close()
        try:
            update_runtime_status('offline', '機器人已停止')
        except Exception:
            pass

bot = CustomBot(command_prefix='!', intents=intents)
shared_config.bot = bot
shared_config.bot_status = "initializing"

async def load_cogs():
    # 使用集中式 loader
    result = await load_all_cogs(bot)
    logging.info(f"[Cogs] 載入統計: 總數={result['total']} 成功={len(result['loaded'])} 失敗={len(result['failed'])}")
    if result['failed']:
        logging.warning(f"[Cogs] 失敗清單: {result['failed']}")

async def update_channel_cache():
    while True:
        channels = {}
        for guild in bot.guilds:
            for channel in guild.voice_channels:
                channels[str(channel.id)] = {'name': channel.name,'guild_id': str(channel.guild.id)}
        try:
            mongo_set_cache('channel_cache', channels, ttl_seconds=120)
        except Exception:
            pass
        await asyncio.sleep(60)

@bot.event
async def on_ready():
    print(f'{bot.user} 已經上線！')
    logging.info(f'{bot.user} 已經上線！')
    logging.info(f'Voice Create Channel ID: {VOICE_CREATE_CHANNEL_ID}')
    logging.info(f'Voice Category ID: {VOICE_CATEGORY_ID}')
    bot.start_time = datetime.now()
    shared_config.bot = bot
    shared_config.bot_status = "ready"
    bot.start_time = getattr(bot, 'start_time', datetime.now())
    
    # Initialize the centralized input handler
    try:
        init_input_handler(bot)
        logging.info("Input handler initialized successfully")
    except Exception as e:
        logging.error(f"Failed to initialize input handler: {e}")
    
    # === 立即寫入 guild_info_cache 與首筆 guild 快照，供 /server-insight/ 介面立即使用 ===
    try:
        guild_info_cache = {}
        for g in bot.guilds:
            try:
                guild_info_cache[str(g.id)] = {
                    'id': str(g.id),
                    'name': g.name,
                    'member_count': getattr(g, 'member_count', len(getattr(g, 'members', []))),
                    'created_at': g.created_at.isoformat() if getattr(g, 'created_at', None) else None,
                    'icon_url': str(g.icon.url) if getattr(g, 'icon', None) else None,
                    'description': g.description or '無描述',
                    'channel_count': len(g.channels),
                    'text_channel_count': len(getattr(g, 'text_channels', [])),
                    'voice_channel_count': len(getattr(g, 'voice_channels', [])),
                    'role_count': len(getattr(g, 'roles', [])),
                    'emoji_count': len(getattr(g, 'emojis', [])),
                    'updated_at': datetime.utcnow().isoformat()
                }
            except Exception as _ge:
                logging.warning(f'建立 guild_info_cache 條目失敗: {g} {_ge}')
        if guild_info_cache:
            try:
                mongo_set_cache('guild_info_cache', guild_info_cache, ttl_seconds=3600)
                logging.info(f'[InsightsInit] 已快取 {len(guild_info_cache)} 個 guild 資訊 (guild_info_cache)')
            except Exception as _ce:
                logging.warning(f'寫入 guild_info_cache 失敗: {_ce}')
        # 建立首筆快照（避免需等待 10 分鐘排程）
        try:
            snapshots = mongo_get_cache('guild_snapshots') or []
            if not isinstance(snapshots, list):
                snapshots = []
            for g in bot.guilds:
                try:
                    voice_channels = [c for c in g.channels if str(c.type) == 'voice']
                    text_channels = [c for c in g.channels if str(c.type) == 'text']
                    bots_cnt = sum(1 for m in g.members if getattr(m, 'bot', False))
                    online = sum(1 for m in g.members if str(getattr(m, 'status', 'offline')) != 'offline')
                    snapshots.append({
                        'guild_id': str(g.id),
                        'timestamp': datetime.utcnow().isoformat(),
                        'member_count': getattr(g, 'member_count', len(g.members)),
                        'online_members': online,
                        'bot_count': bots_cnt,
                        'human_count': getattr(g, 'member_count', len(g.members)) - bots_cnt,
                        'voice_channels': len(voice_channels),
                        'text_channels': len(text_channels),
                        'roles': len(g.roles)
                    })
                except Exception as _se:
                    logging.warning(f'建立初始 snapshot 失敗: {g} {_se}')
            if snapshots:
                if len(snapshots) > 1000:
                    snapshots = snapshots[-1000:]
                try:
                    mongo_set_cache('guild_snapshots', snapshots, ttl_seconds=14*24*3600)
                    logging.info(f'[InsightsInit] 已建立初始 guild 快照，目前共 {len(snapshots)} 筆')
                except Exception as _ss:
                    logging.warning(f'寫入初始 guild_snapshots 失敗: {_ss}')
        except Exception as _ie:
            logging.warning(f'初始化 insights 快取失敗: {_ie}')
    except Exception as _init_ie:
        logging.warning(f'初始化 server-insight 快取流程整體失敗: {_init_ie}')
    update_runtime_status('syncing_commands', '正在同步斜線指令...')
    try:
        logging.info("開始同步斜線命令...")
        sync_summary = await sync_app_commands(bot, retries=3, delay=5.0)
        logging.info(f"斜線指令同步摘要: {sync_summary}")
        if sync_summary.get('final_status') != 'success':
            logging.warning("斜線指令同步結果為空，可檢查 OAuth2 權限或使用 /reloadslash 重試")
        for guild in bot.guilds:
            try:
                gcmds = await bot.tree.sync(guild=guild)
                logging.info(f"已同步 {len(gcmds)} 個命令到 {guild.name}")
            except Exception as e:
                logging.error(f"同步 {guild.name} 的命令時發生錯誤: {e}")
        await bot.change_presence(status=discord.Status.online,activity=discord.Activity(type=discord.ActivityType.playing,name="輸入 /指令 可以查詢本機器人的指令喔！"))
        logging.info("機器人狀態已設置為在線")
        update_runtime_status('ready', '機器人正常運行中', include_dynamic=True)
    except Exception as e:
        logging.error(f"同步命令時發生錯誤: {e}")
        return
    logging.info("所有命令同步完成！")
    delete_empty_voice_channels.start()
    logging.info("空語音頻道刪除任務已啟動")
    # 啟動後載入受管頻道列表（放在最後避免阻塞）
    try:
        load_managed_voice_channels()
    except Exception:
        pass
    # 啟動心跳任務
    try:
        if not heartbeat_status.is_running():
            heartbeat_status.start()
            logging.info("Heartbeat 任務已啟動")
    except Exception as e:
        logging.error(f"啟動 Heartbeat 任務失敗: {e}")

# ===== Command usage tracking =====
def _increment_command_usage(name: str):
    try:
        cache = mongo_get_cache('command_usage_stats') or {}
        entry = cache.get(name, {'count': 0, 'last_used': None})
        entry['count'] = entry.get('count', 0) + 1
        entry['last_used'] = datetime.now().isoformat()
        cache[name] = entry
        # 保存 24 小時
        mongo_set_cache('command_usage_stats', cache, ttl_seconds=24*3600)
    except Exception:
        pass

@bot.event
async def on_command_completion(ctx):  # prefix 指令成功
    try:
        _increment_command_usage('/' + ctx.command.qualified_name if ctx and ctx.command else 'unknown')
    except Exception:
        pass

@bot.event
async def on_app_command_completion(interaction, command):  # slash 指令完成事件 (CommandTree 沒有 listener API)
    try:
        name = '/' + getattr(command, 'qualified_name', getattr(command, 'name', 'unknown'))
        _increment_command_usage(name)
    except Exception:
        pass

async def process_updates():
    while True:
        try:
            try:
                from web.db_mongo import pull_pending_updates, mark_update_done
                docs = pull_pending_updates(limit=50)
                if docs:
                    for d in docs:
                        try:
                            ok = await handle_update(d)
                            mark_update_done(d['_id'], success=bool(ok))
                        except Exception as ie:
                            mark_update_done(d['_id'], success=False, error=str(ie))
            except Exception:
                pass
            await asyncio.sleep(5)
        except Exception as e:
            logging.error(f"Error in process_updates: {e}")
            await asyncio.sleep(5)

async def handle_update(update):
    try:
        update_type = update.get('type')
        if update_type in ['immediate_channel_update','update_channel']:
            channel_id = int(update['channel_id'])
            settings = update['settings']
            channel = bot.get_channel(channel_id)
            if not channel:
                logging.info(f"Channel {channel_id} not found")
                return False
            try:
                kwargs = {'name': str(settings['name']),'user_limit': int(settings.get('user_limit', 0))}
                if 'bitrate' in settings: kwargs['bitrate'] = int(settings['bitrate'])
                if 'rtc_region' in settings: kwargs['rtc_region'] = None if settings['rtc_region']=='auto' else settings['rtc_region']
                await channel.edit(**kwargs)
                logging.info(f"Channel {channel_id} updated successfully")
                return True
            except discord.Forbidden as e:
                logging.error(f"Permission error: {e}")
                raise
            except Exception as e:
                logging.error(f"Error updating channel: {e}")
                raise
        if update_type == 'delete_channel':
            channel_id = update['channel_id']
            channel = bot.get_channel(channel_id)
            if channel: await channel.delete()
        if update_type in ['icashpay_payment','paypal_payment']:
            event_name = 'icashpay_payment' if update_type=='icashpay_payment' else 'paypal_payment'
            try:
                bot.dispatch(event_name, update)
                logging.info(f"已發送付款事件 {event_name} 給 Cogs: {update}")
                return True
            except Exception as e:
                logging.error(f"派發付款事件失敗 {event_name}: {e}")
                return False
    except Exception as e:
        logging.error(f"Error in handle_update: {e}")
        return False

async def _mongo_health_check():
    try:
        col = users_col()
        if not col:
            logging.warning('[Mongo] users_col() 不可用，跳過健康檢查')
            return
        col.find_one({}, projection={'_id': 1})
        for f in ('account','email'):
            try: col.create_index(f, unique=True)
            except Exception: pass
        logging.info('[Mongo] 連線正常 (users collection)')
    except Exception as e:
        logging.error(f'[Mongo] 健康檢查失敗: {e}')

def _warn_if_legacy_sqlite():
    try:
        if os.path.exists(LEGACY_SQLITE_PATH):
            logging.warning(f'偵測到舊 SQLite 檔案 {LEGACY_SQLITE_PATH}，已改用 Mongo；確認遷移後可刪除。')
    except Exception:
        pass

async def main():
    # 檢查必要的環境變數
    if not Config.DISCORD_TOKEN:
        logging.error('DISCORD_TOKEN 環境變數未設置，無法啟動機器人')
        update_runtime_status('config_error', 'DISCORD_TOKEN 未設置')
        return
    
    # 驗證其他設定
    config_issues = Config().validate_oauth_settings()
    if config_issues:
        logging.warning('發現設定問題：')
        for issue in config_issues:
            logging.warning(f'  - {issue}')
    
    try:
        logging.info('正在加載 cogs (Mongo 模式)...')
        await load_cogs()
        _warn_if_legacy_sqlite()
        await _mongo_health_check()
        update_runtime_status('connecting', '正在連接 Discord Gateway...')
        logging.info('正在嘗試連接 Discord...')
        await bot.start(Config.DISCORD_TOKEN)
    except discord.LoginFailure:
        logging.error('Discord Token 無效')
        update_runtime_status('login_failed', 'Discord Token 無效')
    except Exception as e:
        logging.error(f'啟動時發生錯誤: {e}')
        update_runtime_status('error', f'啟動錯誤: {e}')
    finally:
        if hasattr(bot,'is_closed') and bot.is_closed():
            update_runtime_status('offline', '機器人已關閉')

@bot.command(name='shutdown')
@commands.is_owner()
async def shutdown(ctx):
    logging.info('正在透過指令關閉機器人...')
    await ctx.send('機器人正在關機 (下線中)...')
    update_runtime_status('stopping', '目前正在下線中...')
    try:
        await bot.change_presence(status=discord.Status.idle, activity=discord.Game(name='目前正在下線中...'))
    except Exception:
        pass
    logging.info('機器人已收到關機指令，正在關閉...')
    await bot.close()

def auto_restart(func):
    max_retries = 3
    retry_count = 0
    async def wrapper(*args, **kwargs):
        nonlocal retry_count
        try:
            return await func(*args, **kwargs)
        except Exception as e:
            retry_count += 1
            if retry_count < max_retries:
                logging.error(f"{func.__name__} failed with {e}, retrying ({retry_count}/{max_retries})...")
                await wrapper(*args, **kwargs)
            else:
                logging.error(f"{func.__name__} failed after {max_retries} attempts.")
    return wrapper

async def start_bot():
    try:
        await main()
    except Exception as e:
        logging.error(f'Bot startup error: {e}')

def run_bot():
    try:
        update_runtime_status('starting', '啟動程序初始化中...')
        _warn_if_legacy_sqlite()
        logging.info('正在啟動機器人主程序...')
        asyncio.run(main())
    except KeyboardInterrupt:
        logging.info('收到鍵盤中斷，機器人關閉中...')
        update_runtime_status('shutdown', '收到中斷訊號，正在關閉...')
    except Exception as e:
        logging.error(f'Unexpected error: {e}')
        logging.exception('發生異常錯誤')
        update_runtime_status('error', f'未捕獲異常: {e}')

@bot.event
async def on_voice_state_update(member, before, after):
    try:
        await record_voice_activity(member, before, after)
    except Exception as e:
        logging.error(f'Error in voice state update: {e}')

try:
    from web.db_mongo import mirror_voice_history
except Exception:
    def mirror_voice_history(*a, **k): pass

async def record_voice_activity(member, before, after):
    try:
        now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        event_payload = None
        if (not before.channel) and after.channel:
            logging.info(f"用戶 {member.name} (ID: {member.id}) 加入語音頻道 {after.channel.name}")
            event_payload = {'event':'join','user_id':str(member.id),'guild_id':str(after.channel.guild.id),'channel_id':str(after.channel.id),'channel_name':after.channel.name,'timestamp':now}
        elif before.channel and (not after.channel):
            logging.info(f"用戶 {member.name} (ID: {member.id}) 離開語音頻道 {before.channel.name}")
            event_payload = {'event':'leave','user_id':str(member.id),'guild_id':str(before.channel.guild.id),'channel_id':str(before.channel.id),'channel_name':before.channel.name,'timestamp':now}
        elif before.channel and after.channel and before.channel.id != after.channel.id:
            logging.info(f"用戶 {member.name} (ID: {member.id}) 從 {before.channel.name} 移動到 {after.channel.name}")
            event_payload = {'event':'move','user_id':str(member.id),'guild_id':str(before.channel.guild.id),'from_channel_id':str(before.channel.id),'from_channel_name':before.channel.name,'to_channel_id':str(after.channel.id),'to_channel_name':after.channel.name,'timestamp':now}
        if event_payload:
            try: mirror_voice_history(event_payload)
            except Exception: pass
    except Exception as e:
        logging.error(f'記錄語音活動時出錯: {e}')
        import traceback; logging.error(traceback.format_exc())

@tasks.loop(seconds=30)
async def update_voice_channels():
    try:
        channels = {}
        for guild in bot.guilds:
            for channel in guild.voice_channels:
                channels[str(channel.id)] = {'name': channel.name,'guild_id': str(channel.guild.id),'member_count': len(channel.members)}
        try: mongo_set_cache('channel_cache', channels, ttl_seconds=120)
        except Exception: pass
    except Exception as e:
        logging.error(f'Error updating voice channels cache: {e}')

@tasks.loop(seconds=5)
async def delete_empty_voice_channels():
    for guild in bot.guilds:
        for channel in guild.voice_channels:
            try:
                if channel.category_id != VOICE_CATEGORY_ID:
                    continue
                if channel.id == VOICE_CREATE_CHANNEL_ID:
                    continue
                if channel.members:
                    continue
                # 僅刪除已註冊的受管頻道
                if not is_managed_voice_channel(channel):
                    continue
                await channel.delete(reason='自動刪除空的受管語音頻道')
                logging.info(f"[VoiceCleanup] Deleted registered managed empty voice channel: {channel.name} ({channel.id})")
                # 刪除後同步集合
                if channel.id in managed_voice_channel_ids:
                    managed_voice_channel_ids.discard(channel.id)
                    try:
                        mongo_set_cache('managed_voice_channels', list(managed_voice_channel_ids), ttl_seconds=30*24*3600)
                    except Exception:
                        pass
            except Exception as e:
                logging.error(f"[VoiceCleanup] Failed to delete channel {getattr(channel,'name','<unknown>')} ({getattr(channel,'id','?')}): {e}")

@tasks.loop(seconds=30)
async def heartbeat_status():
    """定期回報機器人心跳狀態與統計資訊，供後端判斷是否離線"""
    try:
        if not shared_config.bot:
            return
        b = shared_config.bot
        if not getattr(b, 'user', None):
            return
        # 保留初始 start_time
        start_time = None
        try:
            from web.db_mongo import get_cache as _gc
            cached = _gc('bot_status') or {}
            start_time = cached.get('start_time') or cached.get('timestamp')
        except Exception:
            pass
        if not start_time:
            start_time = datetime.now().isoformat()
        update_runtime_status('ready', '機器人正常運行中', include_dynamic=True)
    except Exception as e:
        logging.error(f"Heartbeat 更新失敗: {e}")


if __name__ == '__main__':
    run_bot()
