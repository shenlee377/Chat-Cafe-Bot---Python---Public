from flask import Blueprint, jsonify, request, session
from functools import wraps
import os
import sys
import traceback
import requests
from datetime import datetime

# 統一伺服器統計欄位鍵名常數，避免前端混淆
SERVER_STATS_KEYS = [
    'members_count', 'voice_channels', 'text_channels', 'roles_count', 'online_members'
]

# Add parent directory to path to import bot-related modules
current_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(os.path.dirname(current_dir))
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)

# Import shared components
from shared_config import bot, get_cached_guild_info, get_bot, is_bot_ready
from config import Config

# Create API blueprint
api = Blueprint('api', __name__, url_prefix='/api')

def login_required_api(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            return jsonify({'error': 'login_required', 'message': '請先登入'}), 401
        return f(*args, **kwargs)
    return decorated_function

def _build_empty_stats(status: str = 'unavailable', message: str | None = None, **extra):
    base = {
        'members_count': 0,
        'voice_channels': 0,
        'text_channels': 0,
        'roles_count': 0,
        'online_members': 0,
        'status': status
    }
    if message:
        base['message'] = message
    base.update(extra)
    return base

@api.route('/server/stats')
def server_stats():
    """取得伺服器統計資訊 (多層後援順序: Gateway Bot -> Mongo 快取 -> Discord REST)。

    確保欄位固定回傳，避免前端顯示 'undefined'。
    """
    try:
        guild_id = getattr(Config, 'GUILD_ID', None)
        if not guild_id:
            return jsonify(_build_empty_stats(status='error', message='GUILD_ID 未設定')), 200

        # 1) 嘗試使用目前已連線的 bot gateway 快取
        bot_instance = bot if bot else get_bot()
        if bot_instance and is_bot_ready():
            target_guild = None
            try:
                gid_int = int(guild_id)
                for g in bot_instance.guilds:
                    if g.id == gid_int:
                        target_guild = g
                        break
            except Exception:
                # fallback: 取第一個 guild
                if bot_instance.guilds:
                    target_guild = bot_instance.guilds[0]
            if target_guild:
                try:
                    voice_channels = [c for c in target_guild.channels if str(c.type) == 'voice']
                    text_channels = [c for c in target_guild.channels if str(c.type) == 'text']
                    try:
                        online_members = [m for m in target_guild.members if str(getattr(m, 'status', 'offline')) != 'offline']
                        online_count = len(online_members)
                    except Exception:
                        online_count = 0
                    roles = [r for r in target_guild.roles if r.name != '@everyone']
                    payload = {
                        'members_count': target_guild.member_count if hasattr(target_guild, 'member_count') else len(target_guild.members),
                        'voice_channels': len(voice_channels),
                        'text_channels': len(text_channels),
                        'roles_count': len(roles),
                        'online_members': online_count,
                        'guild_name': target_guild.name,
                        'source': 'gateway',
                        'status': 'available',
                        'last_updated': datetime.utcnow().isoformat()
                    }
                    return jsonify(payload), 200
                except Exception as ge:
                    print(f"[server_stats] gateway 資料處理失敗: {ge}")

        # 2) Mongo 快取 (shared_config.cache_guild_info 寫入)
        try:
            cache = get_cached_guild_info() or {}
            cached_guild = cache.get(str(guild_id)) or cache.get(guild_id)
            if cached_guild:
                payload = {
                    'members_count': cached_guild.get('member_count', 0),
                    'voice_channels': cached_guild.get('voice_channel_count', 0),
                    'text_channels': cached_guild.get('text_channel_count', 0),
                    'roles_count': cached_guild.get('role_count', 0),
                    'online_members': 0,  # 快取目前未存線上狀態
                    'guild_name': cached_guild.get('name'),
                    'source': 'cache',
                    'status': 'partial',
                    'message': '使用快取 (Bot 未就緒)'
                }
                return jsonify(payload), 200
        except Exception as ce:
            print(f"[server_stats] 讀取快取失敗: {ce}")

        # 3) Discord REST 後援
        try:
            headers = {
                'Authorization': f'Bot {Config.DISCORD_TOKEN}',
                'Content-Type': 'application/json'
            }
            # guild with counts
            g_resp = requests.get(f'https://discord.com/api/v9/guilds/{guild_id}?with_counts=true', headers=headers, timeout=10)
            if g_resp.status_code == 200:
                g_json = g_resp.json()
                members_count = g_json.get('approximate_member_count') or g_json.get('member_count') or 0
                # roles
                roles_count = 0
                r_resp = requests.get(f'https://discord.com/api/v9/guilds/{guild_id}/roles', headers=headers, timeout=10)
                if r_resp.status_code == 200:
                    roles = [r for r in r_resp.json() if r.get('name') != '@everyone']
                    roles_count = len(roles)
                # channels
                ch_resp = requests.get(f'https://discord.com/api/v9/guilds/{guild_id}/channels', headers=headers, timeout=10)
                voice_cnt = text_cnt = 0
                if ch_resp.status_code == 200:
                    for ch in ch_resp.json():
                        t = ch.get('type')
                        if t == 2:  # voice
                            voice_cnt += 1
                        elif t == 0:  # text
                            text_cnt += 1
                payload = {
                    'members_count': members_count,
                    'voice_channels': voice_cnt,
                    'text_channels': text_cnt,
                    'roles_count': roles_count,
                    'online_members': 0,  # REST 不提供即時線上數
                    'guild_name': g_json.get('name'),
                    'source': 'rest',
                    'status': 'degraded',
                    'message': 'Bot 未就緒，使用 REST 後援'
                }
                return jsonify(payload), 200
            else:
                return jsonify(_build_empty_stats(status='bot_not_ready', message='Bot 未就緒且 REST 後援失敗', source='none', api_status=g_resp.status_code)), 200
        except Exception as re:
            print(f"[server_stats] REST 後援錯誤: {re}")
            return jsonify(_build_empty_stats(status='error', message='無法透過任何來源取得統計')), 200

    except Exception as e:
        error_traceback = traceback.format_exc()
        print(f"Error in server_stats: {str(e)}\n{error_traceback}")
        return jsonify(_build_empty_stats(status='error', message=str(e))), 200

@api.route('/recent-activities')
def recent_activities():
    """Get recent server activities"""
    try:
        # This is a placeholder - in a real implementation, you would fetch
        # recent activities from a database or other storage
        activities = [
            {
                'id': 1,
                'type': 'voice',
                'description': '使用者 User#1234 創建了新的語音房間',
                'timestamp': '2025-04-20T10:30:00'
            },
            {
                'id': 2,
                'type': 'member',
                'description': '新使用者 NewUser#5678 加入了伺服器',
                'timestamp': '2025-04-20T09:45:00'
            },
            {
                'id': 3,
                'type': 'message',
                'description': '使用者 Admin#9012 在 #公告 發布了新訊息',
                'timestamp': '2025-04-20T08:15:00'
            },
            {
                'id': 4,
                'type': 'admin',
                'description': '管理員更新了伺服器設定',
                'timestamp': '2025-04-19T22:10:00'
            }
        ]
        
        return jsonify(activities), 200
        
    except Exception as e:
        error_traceback = traceback.format_exc()
        print(f"Error in recent_activities: {str(e)}\n{error_traceback}")
        return jsonify([]), 200  # Return empty array on error