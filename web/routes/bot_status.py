from flask import Blueprint, jsonify, render_template, request, send_file, redirect, url_for, session
import os
import subprocess
import sys
import time
import threading
import psutil
import json
from datetime import datetime
import re
import logging
from collections import Counter, defaultdict
import platform
from datetime import datetime, timedelta
import asyncio
import importlib
import traceback

# Fix import paths - 添加專案根目錄到 Python 路徑
project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, project_root)
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    from decorators import discord_required  # Changed from web.decorators
except ImportError:
    # 如果無法導入裝飾器，創建一個簡單的替代版本
    def discord_required(f):
        return f

try:
    from config import Config
except ImportError:
    # 如果無法導入配置，創建一個默認配置類
    class Config:
        ADMIN_USER_IDS = ['541501260801769472']

try:
    from shared_config import bot, get_bot
except ImportError:
    # 如果無法導入共享配置，設置為 None
    bot = None
    def get_bot():
        return None

bp = Blueprint('bot_status', __name__)

# Global variable to track bot process
bot_process = None
bot_start_time = None
bot_status_data = {
    "status": "offline",
    "message": "Bot is not running",
    "last_updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    "is_running": False,
    "is_ready": False
}
try:
    # 使用 Mongo 替代 SQLite，提供快取與使用者查詢工具
    from web.db_mongo import (
        get_cache, set_cache,
        get_user_by_account, get_user_by_discord_id, users_col
    )
except Exception:  # pragma: no cover
    def get_cache(*a, **k): return None
    def set_cache(*a, **k): pass
    def get_user_by_account(*a, **k): return None
    def get_user_by_discord_id(*a, **k): return None
    def users_col(): return None

# Tracking variables for statistics
error_count = 0
last_bot_start = None
command_usage_stats = {}

# ---- Helper: 統一管理員驗證 ----
def _session_is_admin():
    """統一的管理員權限檢查：
    1. session['is_admin'] 已經由 web.app 的 admin_required 或登入流程設定
    2. Config.ADMIN_USER_IDS 列表
    3. Mongo 使用者文件 is_admin 欄位
    """
    try:
        if session.get('is_admin'):
            return True
    except Exception:
        pass
    try:
        user_id = session.get('user_id')
        discord_id = session.get('discord_id')
    except Exception:
        user_id = None
        discord_id = None
    # Config 名單
    admin_user_ids = []
    try:
        from config import Config as _Cfg
        admin_user_ids = getattr(_Cfg, 'ADMIN_USER_IDS', []) or []
    except Exception:
        admin_user_ids = []
    if user_id and str(user_id) in admin_user_ids:
        return True
    if discord_id and str(discord_id) in admin_user_ids:
        return True
    # Mongo 查詢
    try:
        if user_id:
            u = get_user_by_account(str(user_id))
            if u and str(u.get('is_admin')).lower() in ('1','true','yes'):
                session['is_admin'] = True
                return True
        if discord_id:
            u2 = get_user_by_discord_id(str(discord_id))
            if u2 and str(u2.get('is_admin')).lower() in ('1','true','yes'):
                session['is_admin'] = True
                return True
    except Exception:
        pass
    return False

def update_status_data():
    """Update the bot status data"""
    global bot_status_data, bot_start_time
    
    # 嘗試從多個來源獲取 bot 狀態
    try:
        # 直接使用 Mongo 快取 bot_status
        cache_status = get_cache('bot_status') or {}
        file_status = cache_status.get('status')
        timestamp = cache_status.get('timestamp', datetime.now().isoformat())  # 兼容舊欄位（啟動時間）
        start_time = cache_status.get('start_time', timestamp)
        heartbeat = cache_status.get('heartbeat')  # 最新心跳
        message = cache_status.get('message', '機器人狀態未知')
        error = cache_status.get('error')

        # --- 自動提升狀態修正 ---
        # 若已經有 latency/guild_count/voice_connections 等指標，代表 bot 實際上已經 ready，
        # 但某些情況（例如同步過程寫入順序或快取未即時覆蓋）會讓 status 卡在 starting。
        # 這裡做一次防呆：具運行指標 + 狀態仍在啟動序列 -> 轉為 ready。
        try:
            has_runtime_metrics = any([
                cache_status.get('latency') is not None,
                cache_status.get('latency_ms') is not None,
                cache_status.get('guild_count'),
                cache_status.get('voice_connections') is not None
            ])
            if file_status in {'loading_cogs','connecting','connected','syncing_commands','starting'} and has_runtime_metrics:
                file_status = 'ready'
                if not message or '啟動' in message or '載入' in message or '同步' in message:
                    message = '機器人正常運行中'
        except Exception:
            pass

        # 兼容欄位名稱（bot.py 可能寫入 latency_ms / guild_count / voice_connections）
        if 'latency' not in cache_status and 'latency_ms' in cache_status:
            cache_status['latency'] = cache_status.get('latency_ms')

        # 將 bot.py 內部狀態轉換為儀表板標準狀態
        # 標準狀態集合: online, offline, starting, stopping, error, stale
        status_map = {
            'loading_cogs': ('starting', '機器人正在載入模組...'),
            'connecting': ('starting', '機器人正在連接中'),
            'connected': ('starting', '已連上 Gateway，正在初始化...'),
            'syncing_commands': ('starting', '正在同步斜線指令...'),
            'starting': ('starting', message or '機器人正在啟動中'),
            'ready': ('ready', message or '機器人正常運行中'),  # 先暫存，後面會再轉 online
            'disconnected': ('offline', message or '連線已中斷'),
            'offline': ('offline', message or '機器人已離線'),
            'stopping': ('stopping', message or '機器人正在下線中...'),
            'stopped': ('offline', message or '機器人已停止'),
            'shutdown': ('offline', message or '機器人已關閉'),
            'login_failed': ('error', message or 'Discord Token 無效'),
            'error': ('error', message or '機器人運行發生錯誤')
        }

        normalized_status = None
        if file_status in status_map:
            normalized_status, mapped_msg = status_map[file_status]
            # 若原快取沒有 message 則使用映射訊息
            if not message or message == '機器人狀態未知':
                message = mapped_msg

        if file_status == 'not_started':
            bot_status_data = {
                "status": "offline",
                "message": "機器人尚未啟動",
                "last_updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "is_running": False,
                "is_ready": False
            }
            return
        elif normalized_status == 'starting':
            bot_status_data = {
                "status": "starting",
                "message": message or "機器人正在啟動中",
                "last_updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "is_running": True,
                "is_ready": False
            }
            return
        elif file_status == 'ready' or normalized_status == 'ready':
            # 判斷 stale：若有 heartbeat 且逾時 >120 秒才視為 stale；
            # 若完全沒有 heartbeat 但最近 10 分鐘內啟動過則視為仍在線（容忍缺心跳情況，如權限不足未寫入）。
            stale = False
            try:
                if heartbeat:
                    hb_dt = datetime.fromisoformat(heartbeat.replace('Z', '+00:00'))
                    if (datetime.now() - hb_dt).total_seconds() > 120:
                        stale = True
                else:
                    # 無 heartbeat：根據 start_time 評估是否允許（啟動 < 10 分鐘 視為正常）。
                    try:
                        start_dt_guess = datetime.fromisoformat(start_time.replace('Z', '+00:00'))
                        if (datetime.now() - start_dt_guess).total_seconds() > 600:
                            stale = True
                    except Exception:
                        # 無法解析 start_time 時不直接判定為 stale，以免誤判顯示離線
                        stale = False
            except Exception:
                # 解析失敗時不立即判定為 stale，以維持友善顯示
                stale = False
            # uptime 計算基於 start_time
            try:
                start_dt = datetime.fromisoformat(start_time.replace('Z', '+00:00'))
                uptime_seconds = int((datetime.now() - start_dt).total_seconds())
                hours, remainder = divmod(uptime_seconds, 3600)
                minutes, seconds = divmod(remainder, 60)
                uptime_str = f"{hours}h {minutes}m {seconds}s"
            except Exception:
                uptime_str = "計算錯誤"
            if stale:
                # 降級顯示：顯示為『線上 (心跳遺失)』讓管理員察覺異常而非直接離線
                bot_status_data = {
                    "status": "online",  # 保持 online 方便前端顯示綠燈
                    "message": "心跳遺失或逾時，請檢查 bot 心跳任務",  # 說明原因
                    "uptime": uptime_str,
                    "last_updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "version": "1.0.0",
                    "last_restart": start_time,
                    "is_running": True,
                    "is_ready": True,
                    "heartbeat": heartbeat
                }
                return
            bot_status_data = {
                "status": "online",
                "message": message or "機器人正常運行中",
                "uptime": uptime_str,
                "last_updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "version": "1.0.0",
                "last_restart": start_time,
                "is_running": True,
                "is_ready": True
            }
            if heartbeat:
                bot_status_data['heartbeat'] = heartbeat
            try:
                from shared_config import bot, get_bot
                local_bot = get_bot()
                bot_instance = bot if bot else local_bot
                if bot_instance and hasattr(bot_instance, 'is_ready') and bot_instance.is_ready():
                    if hasattr(bot_instance, 'latency'):
                        bot_status_data["latency"] = round(bot_instance.latency * 1000, 2)
                    if hasattr(bot_instance, 'guilds'):
                        bot_status_data["guild_count"] = len(bot_instance.guilds)
                    if hasattr(bot_instance, 'voice_clients'):
                        bot_status_data["voice_connections"] = len(bot_instance.voice_clients)
            except Exception as e:
                print(f"獲取機器人詳細資訊時發生錯誤: {e}")
            return
        elif normalized_status == 'error':
            bot_status_data = {
                "status": "error",
                "message": message,
                "error": error,
                "last_updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "is_running": False,
                "is_ready": False
            }
            return
        elif normalized_status == 'stopping':
            # 新增: 正在關閉中的過渡狀態
            bot_status_data = {
                "status": "stopping",
                "message": message or "機器人正在下線中...",
                "last_updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "is_running": True,  # 保持為運行中以便前端顯示停止按鈕
                "is_ready": False
            }
            return
        elif normalized_status == 'offline':
            bot_status_data = {
                "status": "offline",
                "message": message,
                "last_updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "is_running": False,
                "is_ready": False
            }
            return

        # 若快取沒有狀態，檢查共享實例
        try:
            from shared_config import bot, get_bot, is_bot_ready
            local_bot = get_bot()
            bot_instance = bot if bot else local_bot
            
            if bot_instance and hasattr(bot_instance, 'is_ready'):
                if callable(getattr(bot_instance, 'is_ready', None)) and bot_instance.is_ready():
                    uptime = int(time.time() - bot_start_time) if bot_start_time else 0
                    hours, remainder = divmod(uptime, 3600)
                    minutes, seconds = divmod(remainder, 60)
                    uptime_str = f"{hours}h {minutes}m {seconds}s"
                    
                    bot_status_data = {
                        "status": "online",
                        "message": "機器人正常運行中",
                        "uptime": uptime_str,
                        "latency": round(bot_instance.latency * 1000, 2) if hasattr(bot_instance, 'latency') else None,
                        "guild_count": len(bot_instance.guilds) if hasattr(bot_instance, 'guilds') else 0,
                        "voice_connections": len(bot_instance.voice_clients) if hasattr(bot_instance, 'voice_clients') else 0,
                        "last_updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        "version": "1.0.0",
                        "last_restart": datetime.now().strftime("%Y-%m-%d %H:%M:%S") if bot_start_time else None,
                        "is_running": True,
                        "is_ready": True
                    }
                    return
                elif bot_instance:
                    # 機器人存在但未就緒
                    bot_status_data = {
                        "status": "starting",
                        "message": "機器人正在連接中",
                        "last_updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        "is_running": True,
                        "is_ready": False
                    }
                    return
        except Exception as e:
            print(f"檢查機器人實例狀態時發生錯誤: {e}")
        
        # 檢查進程是否運行（最後手段）
        if bot_process and bot_process.poll() is None:
            bot_status_data = {
                "status": "starting",
                "message": "機器人進程正在運行但尚未就緒",
                "last_updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "is_running": True,
                "is_ready": False
            }
        else:
            # 默認狀態：離線
            bot_status_data = {
                "status": "offline",
                "message": "機器人未運行",
                "last_updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "is_running": False,
                "is_ready": False
            }
    except Exception as e:
        print(f"更新機器人狀態時發生錯誤: {e}")
        bot_status_data = {
            "status": "error",
            "message": f"無法獲取機器人狀態: {str(e)}",
            "last_updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "is_running": False,
            "is_ready": False
        }

@bp.route('/admin/bot')
def admin_bot_status():
    """Render the bot admin page with improved error handling"""
    try:
        # 檢查基本登入狀態
        if 'user_id' not in session:
            print("Debug: 用戶未登入，session 中沒有 user_id")
            return redirect(url_for('auth.login', message='請先登入以繼續操作'))
        
        # 獲取用戶資訊
        user_id = session.get('user_id')
        discord_id = session.get('discord_id')
        
        # 詳細的調試資訊
        print(f"=== /admin/bot 路由調試資訊 ===")
        print(f"Session 內容: {dict(session)}")
        print(f"user_id: {user_id} (type: {type(user_id)})")
        print(f"discord_id: {discord_id} (type: {type(discord_id)})")
        print(f"session.get('is_admin'): {session.get('is_admin')}")
        print(f"session.get('logged_in'): {session.get('logged_in')}")
        print(f"session.get('username'): {session.get('username')}")
        
        # 從 Config 獲取管理員 ID 列表
        try:
            from config import Config
            admin_user_ids = getattr(Config, 'ADMIN_USER_IDS', ['541501260801769472'])
            print(f"Debug: admin_user_ids={admin_user_ids}")  # 調試資訊
        except ImportError:
            admin_user_ids = ['541501260801769472']  # 預設管理員ID
        
        # 檢查管理員權限 - 多種方式檢查
        is_admin = False
        
        # 方式1: 檢查 user_id 是否在管理員列表中
        if str(user_id) in admin_user_ids:
            is_admin = True
            print(f"Debug: 通過 user_id 確認為管理員")
        
        # 方式2: 檢查 discord_id 是否在管理員列表中
        if not is_admin and discord_id and str(discord_id) in admin_user_ids:
            is_admin = True
            print(f"Debug: 通過 discord_id 確認為管理員")
        
        # 方式3: 檢查 Mongo users 集合中的 is_admin 欄位
        if not is_admin:
            try:
                user_doc = None
                if user_id:
                    user_doc = get_user_by_account(str(user_id))
                if (not user_doc) and discord_id:
                    user_doc = get_user_by_discord_id(str(discord_id))
                if user_doc and user_doc.get('is_admin'):
                    is_admin = True
                    print("Debug: 通過 Mongo users.is_admin 確認為管理員")
            except Exception as e:
                print(f"Debug: Mongo 查詢錯誤: {e}")
        
        # 方式4: 檢查 session 中的管理員標記
        if not is_admin and session.get('is_admin'):
            is_admin = True
            print(f"Debug: 通過 session 確認為管理員")
        
        print(f"Debug: 最終管理員狀態: {is_admin}")
        
        # 如果確認不是管理員，但用戶是特定的管理員帳號，強制設為管理員
        if not is_admin and (user_id == 'shenlee377' or discord_id == '541501260801769472'):
            is_admin = True
            session['is_admin'] = True
            print(f"Debug: 強制設定為管理員（特定帳號）")
        
        if not is_admin:
            return redirect(url_for('auth.profile', message='您需要管理員權限才能訪問機器人管理頁面'))
        
        # 設定 session 中的管理員狀態
        session['is_admin'] = True
        
        return render_template('admin/bot_status.html')
    except Exception as e:
        # 記錄錯誤並返回錯誤頁面
        print(f"Error in admin_bot_status: {str(e)}")
        return render_template('error.html', 
                             error_message='訪問機器人管理頁面時發生錯誤', 
                             error_details=str(e)), 500

@bp.route('/bot/status')
@discord_required
def bot_status_page():
    """Render the bot status page - same as admin bot page"""
    return render_template('admin/bot_status.html')

# Direct output routes for admin dashboard metrics
@bp.route('/bot-status')
def bot_status_route():
    """Get the current bot status for dashboard"""
    try:
        # 以 Mongo 快取為主，確保跨進程一致
        cache_status = get_cache('bot_status') or {}
        status = cache_status.get('status')
        heartbeat = cache_status.get('heartbeat') or cache_status.get('last_heartbeat')
        label_map = {
            'ready': '線上', 'online': '線上',
            'loading_cogs': '啟動中', 'connecting': '啟動中', 'connected': '啟動中', 'syncing_commands': '啟動中', 'starting': '啟動中',
            'stopping': '關閉中',
            'stopped': '離線', 'offline': '離線', 'disconnected': '離線', 'shutdown': '離線', 'not_started': '離線',
            'login_failed': '錯誤', 'error': '錯誤'
        }
        # 心跳逾時判斷（>90 秒）
        if status in ('ready', 'online') and heartbeat:
            try:
                hb_dt = datetime.fromisoformat(heartbeat.replace('Z', '+00:00'))
                if (datetime.now() - hb_dt).total_seconds() > 90:
                    return '逾時'
            except Exception:
                pass
        if status in label_map:
            return label_map[status]
        # 回退到記憶體 bot 實例
        if bot and bot.is_ready():
            return '線上'
        if bot:
            return '啟動中'
        return '離線'
    except Exception:
        return "錯誤"

@bp.route('/memory-usage')
def memory_usage_route():
    """Get memory usage for dashboard"""
    try:
        if bot:
            process = psutil.Process()
            memory_info = process.memory_info()
            memory_mb = memory_info.rss // (1024 * 1024)
            return f"{memory_mb} MB"
        return "N/A"
    except Exception:
        return "無法獲取"

@bp.route('/uptime')
def uptime_route():
    """Get uptime for dashboard"""
    try:
        # 1) 直接使用 bot.start_time (bot.py 在 on_ready 設定為 datetime)
        start_dt = None
        if bot and bot.is_ready():
            if hasattr(bot, 'start_time') and getattr(bot, 'start_time'):
                if isinstance(getattr(bot, 'start_time'), datetime):
                    start_dt = getattr(bot, 'start_time')
                else:
                    # 若為字串，嘗試解析
                    try:
                        start_dt = datetime.fromisoformat(str(getattr(bot, 'start_time')).replace('Z', '+00:00'))
                    except Exception:
                        start_dt = None
            # 2) 回退使用本模組的 bot_start_time (epoch 秒)
            if not start_dt and bot_start_time:
                try:
                    start_dt = datetime.fromtimestamp(bot_start_time)
                except Exception:
                    start_dt = None
            # 3) 再回退 Mongo 快取中的 start_time / timestamp
            if not start_dt:
                try:
                    cache_status = get_cache('bot_status') or {}
                    cache_start = cache_status.get('start_time') or cache_status.get('timestamp')
                    if cache_start:
                        start_dt = datetime.fromisoformat(str(cache_start).replace('Z', '+00:00'))
                except Exception:
                    start_dt = None
            if start_dt:
                elapsed = int((datetime.now(start_dt.tzinfo) - start_dt).total_seconds()) if start_dt.tzinfo else int((datetime.now() - start_dt).total_seconds())
                if elapsed < 0:
                    elapsed = 0
                h, r = divmod(elapsed, 3600)
                m, s = divmod(r, 60)
                return f"{h}小時 {m}分鐘 {s}秒"
        return "未運行"
    except Exception:
        return "無法獲取"

@bp.route('/api/bot/uptime')
def api_uptime_route():
    """JSON 版 uptime，供前端 admin.html-page.js 使用"""
    try:
        text = uptime_route()
        # 若 text 是 Response 物件（理論上不是），嘗試取得資料
        if hasattr(text, 'get_data'):
            try:
                text = text.get_data(as_text=True)
            except Exception:
                text = '未運行'
        # 解析秒數（若需要圖表等用途）
        seconds = None
        if text and '小時' in text and '分鐘' in text and '秒' in text:
            try:
                import re
                m = re.match(r'(\d+)小時 (\d+)分鐘 (\d+)秒', text)
                if m:
                    h_val, m_val, s_val = map(int, m.groups())
                    seconds = h_val*3600 + m_val*60 + s_val
            except Exception:
                seconds = None
        return jsonify({'uptime': seconds, 'human': text})
    except Exception as e:
        return jsonify({'uptime': None, 'human': '無法獲取', 'error': str(e)}), 500

# ================== Cog 管理 API（前端 bot_status.js 期望） ==================
@bp.route('/api/bot/cogs', methods=['GET'])
def list_cogs():
    try:
        if 'user_id' not in session:
            return jsonify({'error': '未登入'}), 401
        if not _session_is_admin():
            return jsonify({'error': '需要管理員權限'}), 403
        # 嘗試從共享 bot 擷取已載入模組
        loaded = set()
        bot_instance = bot if bot else get_bot()
        if bot_instance and hasattr(bot_instance, 'extensions'):
            loaded = set(bot_instance.extensions.keys())
        # 掃描檔案系統中的 cogs 目錄
        cogs_dir = os.path.join(project_root, 'bot', 'cogs')
        entries = []
        if os.path.isdir(cogs_dir):
            for fname in os.listdir(cogs_dir):
                if not fname.endswith('.py') or fname.startswith('__'):
                    continue
                base = fname[:-3]
                full_mod = f'bot.cogs.{base}'
                entries.append({
                    'name': base,
                    'module': full_mod,
                    'loaded': full_mod in loaded
                })
        else:
            return jsonify({'cogs': [], 'message': '找不到 cogs 目錄'}), 200
        return jsonify({'cogs': sorted(entries, key=lambda x: x['name'])})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

def _cog_operation(op: str, base: str):
    """共用載入/卸載/重載操作；子進程模式回傳不支援。"""
    if 'user_id' not in session:
        return jsonify({'status': 'error', 'message': '未登入'}), 401
    if not _session_is_admin():
        return jsonify({'status': 'error', 'message': '需要管理員權限'}), 403
    bot_instance = bot if bot else get_bot()
    full_mod = f'bot.cogs.{base}'
    if not bot_instance or not hasattr(bot_instance, 'loop'):
        # 多進程（subprocess）模式無法直接操作，回傳提示
        return jsonify({'status': 'error', 'message': '目前執行模式不支援即時操作 (子進程)'}), 503
    try:
        loop = asyncio.get_event_loop()
        async def do():
            if op == 'load':
                await bot_instance.load_extension(full_mod)
            elif op == 'unload':
                await bot_instance.unload_extension(full_mod)
            elif op == 'reload':
                await bot_instance.reload_extension(full_mod)
        if loop.is_running():
            fut = asyncio.run_coroutine_threadsafe(do(), loop)
            fut.result(timeout=10)
        else:
            loop.run_until_complete(do())
        return jsonify({'status': 'success', 'message': f'{op} {base} 成功'})
    except Exception as e:
        return jsonify({'status': 'error', 'message': f'{op} {base} 失敗: {e}'}), 500

@bp.route('/api/bot/cogs/<cog>/load', methods=['POST'])
def load_cog_route(cog):
    return _cog_operation('load', cog)

@bp.route('/api/bot/cogs/<cog>/unload', methods=['POST'])
def unload_cog_route(cog):
    return _cog_operation('unload', cog)

@bp.route('/api/bot/cogs/<cog>/reload', methods=['POST'])
def reload_cog_route(cog):
    return _cog_operation('reload', cog)

@bp.route('/api/bot/cogs/reload_all', methods=['POST'])
def reload_all_cogs_route():
    if 'user_id' not in session:
        return jsonify({'status': 'error', 'message': '未登入'}), 401
    if not _session_is_admin():
        return jsonify({'status': 'error', 'message': '需要管理員權限'}), 403
    bot_instance = bot if bot else get_bot()
    if not bot_instance or not hasattr(bot_instance, 'loop'):
        return jsonify({'status': 'error', 'message': '目前執行模式不支援即時操作 (子進程)'}), 503
    try:
        loop = asyncio.get_event_loop()
        exts = list(getattr(bot_instance, 'extensions', {}).keys())
        results = []
        async def reload_one(name):
            try:
                await bot_instance.reload_extension(name)
                return {'name': name, 'ok': True}
            except Exception as ie:
                return {'name': name, 'ok': False, 'error': str(ie)}
        async def do_all():
            out = []
            for e in exts:
                out.append(await reload_one(e))
            return out
        if loop.is_running():
            fut = asyncio.run_coroutine_threadsafe(do_all(), loop)
            results = fut.result(timeout=30)
        else:
            results = loop.run_until_complete(do_all())
        success = sum(1 for r in results if r['ok'])
        failed = [r for r in results if not r['ok']]
        status = 'success' if not failed else 'partial_success'
        return jsonify({'status': status, 'message': f'成功 {success}，失敗 {len(failed)}', 'details': results})
    except Exception as e:
        return jsonify({'status': 'error', 'message': f'重載失敗: {e}'}), 500

@bp.route('/api/bot/raw-log')
def raw_log_route():
    if 'user_id' not in session:
        return jsonify({'error': '未登入'}), 401
    if not _session_is_admin():
        return jsonify({'error': '需要管理員權限'}), 403
    # 支援 Mongo 增量 (log_utils.stream_incremental)；若未啟用回退檔案
    try:
        from log_utils import stream_incremental, is_mongo_enabled
        try:
            pos = int(request.args.get('position', '0'))
        except Exception:
            pos = 0
        if is_mongo_enabled():
            result = stream_incremental(pos)
            return jsonify(result)
        # 未啟用 Mongo，回退原本檔案模式
        log_path = os.path.join(project_root, 'Userfile', 'bot.log')
        if not os.path.exists(log_path):
            return jsonify({'content': '', 'position': pos})
        with open(log_path, 'rb') as f:
            f.seek(0, os.SEEK_END)
            end = f.tell()
            if pos < 0 or pos > end:
                pos = max(0, end - 5000)
            f.seek(pos)
            data = f.read().decode('utf-8', errors='ignore')
            new_pos = pos + len(data.encode('utf-8'))
        return jsonify({'content': data, 'position': new_pos})
    except Exception as e:
        return jsonify({'error': str(e), 'content': '', 'position': 0}), 500

@bp.route('/latency')
def latency_route():
    """Get latency for dashboard"""
    try:
        if bot and bot.is_ready() and hasattr(bot, 'latency'):
            return f"{round(bot.latency * 1000, 2)} ms"
        return "N/A"
    except Exception:
        return "無法獲取"

@bp.route('/guild-count')
def guild_count_route():
    """Get guild count for dashboard"""
    try:
        if bot and bot.is_ready() and hasattr(bot, 'guilds'):
            return str(len(bot.guilds))
        return "0"
    except Exception:
        return "無法獲取"

@bp.route('/voice-connections')
def voice_connections_route():
    """Get voice connections count for dashboard"""
    try:
        if bot and bot.is_ready() and hasattr(bot, 'voice_clients'):
            return str(len(bot.voice_clients))
        return "0"
    except Exception:
        return "無法獲取"

@bp.route('/error-count')
def error_count_route():
    """Get error count for dashboard"""
    global error_count
    return str(error_count)

@bp.route('/feature-status')
def feature_status_route():
    """Get feature status for dashboard"""
    try:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        voice_status = "未知"
        db_status = "未知"
        api_status = "未知"
        command_status = "未知"
        
        # Check voice status
        if bot and bot.is_ready():
            voice_status = "正常"
            
            # Check DB (Mongo) status by快速測試 users 集合
            try:
                col = users_col()
                if col is not None:
                    col.find_one({}, projection={'_id': 1})  # 輕量 ping
                    db_status = "正常"
                else:
                    db_status = "錯誤"
            except Exception:
                db_status = "錯誤"
                
            # Check Discord API status
            if hasattr(bot, 'latency') and bot.latency < 1.0:
                api_status = "正常"
            else:
                api_status = "延遲過高"
                
            # Assume command status is OK if bot is running
            command_status = "正常"
        
        return jsonify({
            "voice": {"status": voice_status, "lastUpdated": now},
            "database": {"status": db_status, "lastUpdated": now},
            "api": {"status": api_status, "lastUpdated": now},
            "command": {"status": command_status, "lastUpdated": now}
        })
    except Exception as e:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        return jsonify({
            "voice": {"status": "錯誤", "lastUpdated": now},
            "database": {"status": "錯誤", "lastUpdated": now},
            "api": {"status": "錯誤", "lastUpdated": now},
            "command": {"status": "錯誤", "lastUpdated": now}
        })

# 測試路由 - 機器人控制測試頁面
@bp.route('/test/bot-control')
def test_bot_control():
    """機器人控制測試頁面（無認證）"""
    return render_template('test_bot_control.html')

# 測試路由（無認證）
@bp.route('/api/bot/test-start', methods=['POST'])
def test_start_bot():
    """測試啟動機器人 (無認證)"""
    return start_bot()

@bp.route('/api/bot/test-stop', methods=['POST'])
def test_stop_bot():
    """測試停止機器人 (無認證)"""
    return stop_bot()

@bp.route('/api/bot/test-restart', methods=['POST'])
def test_restart_bot():
    """測試重啟機器人 (無認證)"""
    return restart_bot()

# 改善認證的路由版本
@bp.route('/admin/bot-simple')
def admin_bot_status_simple():
    """簡化版機器人管理頁面（僅需基本登入）"""
    # 檢查基本登入狀態
    if 'user_id' not in session:
        return redirect(url_for('auth.login', message='請先登入以繼續操作'))
    
    # 檢查管理員權限
    user_id = session.get('user_id')
    discord_id = session.get('discord_id')
    
    # 從 Config 獲取管理員 ID 列表
    try:
        from config import Config
        admin_user_ids = getattr(Config, 'ADMIN_USER_IDS', [])
    except ImportError:
        admin_user_ids = ['541501260801769472']  # 預設管理員ID
    
    is_admin = (str(user_id) in admin_user_ids) or (discord_id and str(discord_id) in admin_user_ids)
    
    if not is_admin:
        return redirect(url_for('auth.profile', message='您需要管理員權限才能訪問此頁面'))
    
    return render_template('admin/bot_status.html')

# 臨時測試路由 - 模擬登入狀態
@bp.route('/test/admin-auth')
def test_admin_auth():
    """測試管理員認證邏輯（臨時測試用）"""
    try:
        from flask import session
        
        # 模擬設定 session（僅測試用）
        session['user_id'] = 'shenlee377'
        session['discord_id'] = '541501260801769472'
        
        # 測試認證邏輯
        user_id = session.get('user_id')
        discord_id = session.get('discord_id')
        
        # 從 Config 獲取管理員 ID 列表
        try:
            from config import Config
            admin_user_ids = getattr(Config, 'ADMIN_USER_IDS', ['541501260801769472'])
        except ImportError:
            admin_user_ids = ['541501260801769472']
        
        # 檢查各種認證方式
        auth_checks = {
            'user_id_in_config': str(user_id) in admin_user_ids,
            'discord_id_in_config': str(discord_id) in admin_user_ids,
            'config_admin_list': admin_user_ids,
            'session_user_id': user_id,
            'session_discord_id': discord_id
        }
        
        # Mongo 使用者集合檢查
        try:
            mongo_user = get_user_by_account(str(user_id)) if user_id else None
            mongo_user_discord = get_user_by_discord_id(str(discord_id)) if discord_id else None
            if mongo_user:
                auth_checks['mongo_admin_by_account'] = mongo_user.get('is_admin')
            if mongo_user_discord:
                auth_checks['mongo_admin_by_discord_id'] = mongo_user_discord.get('is_admin')
        except Exception as e:
            auth_checks['mongo_error'] = str(e)
        
        # 設定管理員狀態
        session['is_admin'] = True
        
        return jsonify({
            'status': 'success',
            'message': '認證測試完成',
            'auth_checks': auth_checks,
            'redirect_url': '/admin/bot'
        })
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

# 調試路由 - 檢查認證狀態
@bp.route('/debug/auth')
def debug_auth():
    """調試認證狀態"""
    try:
        from flask import session
        
        user_id = session.get('user_id')
        discord_id = session.get('discord_id')
        is_admin_session = session.get('is_admin')
        
        # 從 Config 獲取管理員 ID 列表
        try:
            from config import Config
            admin_user_ids = getattr(Config, 'ADMIN_USER_IDS', [])
        except ImportError:
            admin_user_ids = ['541501260801769472']
        
        # Mongo admin 狀態
        db_admin_status = None
        try:
            doc = None
            if user_id:
                doc = get_user_by_account(str(user_id))
            if (not doc) and discord_id:
                doc = get_user_by_discord_id(str(discord_id))
            if doc:
                db_admin_status = doc.get('is_admin')
        except Exception as e:
            db_admin_status = f"MongoError: {e}"
        
        debug_info = {
            'user_id': user_id,
            'discord_id': discord_id,
            'is_admin_session': is_admin_session,
            'admin_user_ids': admin_user_ids,
            'db_admin_status': db_admin_status,
            'user_id_in_admin_list': str(user_id) in admin_user_ids if user_id else False,
            'discord_id_in_admin_list': str(discord_id) in admin_user_ids if discord_id else False
        }
        
        return jsonify(debug_info)
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# API endpoint routes for new bot monitor
@bp.route('/api/bot/status')
def get_bot_status():
    """Get current bot status"""
    update_status_data()
    return jsonify(bot_status_data)

@bp.route('/api/bot/quick_status')
def api_quick_status():
    """輕量快速狀態：合併 Mongo 快取與推導結果，供前端輪詢避免卡在啟動中文案"""
    try:
        cache_status = get_cache('bot_status') or {}
    except Exception:
        cache_status = {}
    update_status_data()
    merged = {**cache_status, **bot_status_data}
    # 正規化: 若顯示 ready/online 統一回傳 online
    st = merged.get('status')
    if st in ('ready', 'online'):
        st = 'online'
    # 心跳逾時提示（不直接降為離線）
    hb = merged.get('heartbeat') or merged.get('last_heartbeat')
    if hb:
        try:
            hb_dt = datetime.fromisoformat(str(hb).replace('Z', '+00:00'))
            if (datetime.now() - hb_dt).total_seconds() > 120 and st == 'online':
                merged_message = '心跳逾時，請檢查背景任務'
            else:
                merged_message = merged.get('message')
        except Exception:
            merged_message = merged.get('message')
    else:
        merged_message = merged.get('message')
    return jsonify({
        'status': st,
        'message': merged_message,
        'guild_count': merged.get('guild_count'),
        'latency': merged.get('latency') or merged.get('latency_ms'),
        'voice_connections': merged.get('voice_connections'),
        'heartbeat': hb,
        'uptime': merged.get('uptime'),
        'last_restart': merged.get('last_restart') or merged.get('start_time')
    })

@bp.route('/api/bot/top-commands')
def api_top_commands():
    """解析快取的 command_usage_stats 或 bot.log 取得熱門指令 (供前端使用)."""
    try:
        # 先從 Mongo 快取讀取彙總統計（效能較佳）
        stats_cache = get_cache('command_usage_stats') or {}
        results = []
        for cmd_name, meta in stats_cache.items():
            results.append({
                'command': cmd_name,
                'usage_count': meta.get('count', 0),
                'last_used': meta.get('last_used')
            })
        # 若快取為空，嘗試從 bot.log 粗略解析 (fallback)
        if not results:
            try:
                project_root_local = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
                log_path = os.path.join(project_root_local, 'Userfile', 'bot.log')
                if os.path.exists(log_path):
                    import re
                    usage = {}
                    with open(log_path, 'r', encoding='utf-8', errors='replace') as lf:
                        for line in lf.readlines()[-500:]:  # 只掃尾端 500 行
                            m = re.search(r'(?:Command used:|命令使用:)\s*([!/\.]\S+)', line)
                            if m:
                                cmd = m.group(1)
                                rec = usage.setdefault(cmd, {'count': 0, 'last': None})
                                rec['count'] += 1
                                ts_part = line.split(' - ')[0].strip()
                                rec['last'] = ts_part
                    for cmd, rec in usage.items():
                        results.append({'command': cmd, 'usage_count': rec['count'], 'last_used': rec['last']})
            except Exception:
                pass
        results.sort(key=lambda x: x['usage_count'], reverse=True)
        return jsonify(results[:20])
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# ====== 進階管控 API (後台直接控制 bot 實例) ======

def _require_admin():
    """簡易管理員檢查，失敗時回傳 (json, code)，成功回傳 None"""
    try:
        if 'user_id' not in session:
            return jsonify({'status': 'error', 'message': '未登入'}), 401
        user_id = session.get('user_id'); discord_id = session.get('discord_id')
        try:
            from config import Config
            admin_ids = set(str(i) for i in getattr(Config, 'ADMIN_USER_IDS', []))
        except Exception:
            admin_ids = {'541501260801769472'}
        if (str(user_id) in admin_ids) or (discord_id and str(discord_id) in admin_ids) or session.get('is_admin'):
            return None
        return jsonify({'status': 'error', 'message': '需要管理員權限'}), 403
    except Exception as e:
        return jsonify({'status': 'error', 'message': f'權限檢查失敗: {e}'}), 500

def _get_bot_instance():
    try:
        from shared_config import bot, get_bot
        b = bot if bot else get_bot()
        return b
    except Exception:
        return None

@bp.route('/api/bot/control/raw-status')
def api_raw_status():
    """回傳 Mongo 內原始 bot_status 快取"""
    cache_status = get_cache('bot_status') or {}
    return jsonify(cache_status)

@bp.route('/api/bot/control/refresh', methods=['POST'])
def api_refresh_status():
    """強制重新整理快取與推導狀態"""
    auth = _require_admin();
    if auth: return auth
    update_status_data()
    return jsonify({'status': 'success', 'data': bot_status_data})

@bp.route('/api/bot/control/set-message', methods=['POST'])
def api_set_message():
    auth = _require_admin();
    if auth: return auth
    data = request.get_json(silent=True) or {}
    new_message = data.get('message')
    if not new_message:
        return jsonify({'status': 'error', 'message': '缺少 message'}), 400
    try:
        cache_status = get_cache('bot_status') or {}
        cache_status['message'] = new_message
        cache_status['updated_at'] = datetime.now().isoformat()
        set_cache('bot_status', cache_status, ttl_seconds=3600)
        return jsonify({'status': 'success', 'message': '已更新訊息'})
    except Exception as e:
        return jsonify({'status': 'error', 'message': f'更新失敗: {e}'}), 500

@bp.route('/api/bot/control/force-heartbeat', methods=['POST'])
def api_force_heartbeat():
    auth = _require_admin();
    if auth: return auth
    try:
        # 動態導入以避免循環
        from bot.bot import update_runtime_status
        update_runtime_status('ready', '手動心跳更新', include_dynamic=True)
        return jsonify({'status': 'success', 'message': '已送出心跳並刷新統計'})
    except Exception as e:
        return jsonify({'status': 'error', 'message': f'心跳更新失敗: {e}'}), 500

@bp.route('/api/bot/control/presence', methods=['POST'])
def api_update_presence():
    auth = _require_admin();
    if auth: return auth
    payload = request.get_json(silent=True) or {}
    status_val = (payload.get('status') or 'online').lower()
    activity_type = (payload.get('activity_type') or 'playing').lower()
    name = payload.get('name') or '管理面板更新'
    b = _get_bot_instance()
    if not b or not hasattr(b, 'is_ready') or not b.is_ready():
        return jsonify({'status': 'error', 'message': 'Bot 未就緒'}), 503
    import discord as _d
    status_map = {
        'online': _d.Status.online,
        'idle': _d.Status.idle,
        'dnd': _d.Status.dnd,
        'invisible': _d.Status.invisible,
        'offline': _d.Status.invisible
    }
    act_type_map = {
        'playing': _d.ActivityType.playing,
        'listening': _d.ActivityType.listening,
        'watching': _d.ActivityType.watching,
        'competing': _d.ActivityType.competing,
        'streaming': _d.ActivityType.streaming
    }
    act_type = act_type_map.get(activity_type, _d.ActivityType.playing)
    try:
        async def _apply():
            await b.change_presence(status=status_map.get(status_val, _d.Status.online), activity=_d.Activity(type=act_type, name=name))
        fut = asyncio.run_coroutine_threadsafe(_apply(), b.loop)
        fut.result(timeout=10)
        return jsonify({'status': 'success', 'message': 'Presence 已更新'})
    except Exception as e:
        return jsonify({'status': 'error', 'message': f'更新失敗: {e}'}), 500

@bp.route('/api/bot/control/reload-cogs', methods=['POST'])
def api_reload_cogs():
    auth = _require_admin();
    if auth: return auth
    b = _get_bot_instance()
    if not b or not hasattr(b, 'loop'):
        return jsonify({'status': 'error', 'message': 'Bot 實例不存在'}), 500
    try:
        from bot.cog_loader import load_all_cogs
        async def _reload():
            return await load_all_cogs(b)
        fut = asyncio.run_coroutine_threadsafe(_reload(), b.loop)
        result = fut.result(timeout=60)
        # 寫入狀態
        try:
            cache_status = get_cache('bot_status') or {}
            cache_status['last_cogs_reload'] = datetime.now().isoformat()
            cache_status['cogs_reload_result'] = {'total': result.get('total'), 'loaded': len(result.get('loaded', [])), 'failed': result.get('failed')}
            set_cache('bot_status', cache_status, ttl_seconds=3600)
        except Exception:
            pass
        return jsonify({'status': 'success', 'message': 'Cogs 已重新載入', 'result': result})
    except Exception as e:
        return jsonify({'status': 'error', 'message': f'重新載入失敗: {e}'}), 500

@bp.route('/api/bot/control/sync-commands', methods=['POST'])
def api_sync_commands():
    auth = _require_admin();
    if auth: return auth
    b = _get_bot_instance()
    if not b or not hasattr(b, 'loop'):
        return jsonify({'status': 'error', 'message': 'Bot 實例不存在'}), 500
    try:
        from bot.cog_loader import sync_app_commands
        async def _sync():
            return await sync_app_commands(b, retries=2, delay=3.0)
        fut = asyncio.run_coroutine_threadsafe(_sync(), b.loop)
        result = fut.result(timeout=120)
        try:
            cache_status = get_cache('bot_status') or {}
            cache_status['last_sync'] = datetime.now().isoformat()
            cache_status['last_sync_summary'] = result
            set_cache('bot_status', cache_status, ttl_seconds=3600)
        except Exception:
            pass
        return jsonify({'status': 'success', 'message': '斜線指令已同步', 'result': result})
    except Exception as e:
        return jsonify({'status': 'error', 'message': f'同步失敗: {e}'}), 500


@bp.route('/api/bot/memory')
def get_bot_memory():
    """Get bot memory usage"""
    try:
        if bot:
            process = psutil.Process()
            memory_info = process.memory_info()
            return jsonify({
                "memory_usage_mb": memory_info.rss // (1024 * 1024),
                "cpu_percent": process.cpu_percent()
            })
        return jsonify({"memory_usage_mb": 0, "cpu_percent": 0})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@bp.route('/log-output')
def get_log_route():
    """Get the bot log output including Flask access logs"""
    try:
        # 優先使用 log_utils (Mongo)
        try:
            from log_utils import read_recent_logs
            lines = read_recent_logs(200)
            if lines:
                return ''.join(lines)
        except Exception:
            pass
        # 回退 shared_config buffer
        try:
            if 'shared_config' in sys.modules:
                import shared_config
                if hasattr(shared_config, 'log_handler') and shared_config.log_handler:
                    return shared_config.log_handler.get_logs(max_lines=200)
        except Exception:
            pass
        # 最後回退檔案
        log_file_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'Userfile', 'bot.log')
        if not os.path.exists(log_file_path):
            log_file_path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'Userfile', 'bot.log')
        if os.path.exists(log_file_path):
            try:
                with open(log_file_path, 'r', encoding='utf-8', errors='replace') as log_file:
                    lines = log_file.readlines()
                    return ''.join(lines[-200:])
            except Exception:
                pass
        return '找不到日誌文件'
    except Exception as e:
        return f"讀取日誌時發生錯誤: {str(e)}"

@bp.route('/api/bot/log')
def get_bot_log():
    """Get bot log content as JSON with separated logs by type.

    重寫此函數以降低巢狀 try/except，避免部署版本可能出現的語法解析問題。
    邏輯：
      1. 優先使用 log_utils.read_recent_logs 取得 bot 日誌 (最多 300 行)
      2. 回退讀取 Userfile/bot.log
      3. 讀取 web.log (最多 300 行)
      4. 依時間字串排序（簡單字串排序已足夠）
      5. 分類：bot / web / error
    """
    # 準備資料結構
    all_logs = []  # list[dict{text,time,type}]
    bot_logs_fragments = []
    web_logs_fragments = []
    error_logs_fragments = []

    project_root_local = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    userfile_dir = os.path.join(project_root_local, 'Userfile')

    # 讀取 bot 日誌
    bot_lines: list[str] = []
    # 1) Mongo / log_utils
    try:
        from log_utils import read_recent_logs  # type: ignore
        try:
            bot_lines = read_recent_logs(300) or []
        except Exception:
            bot_lines = []
    except Exception:
        bot_lines = []
    # 2) 回退檔案
    if not bot_lines:
        bot_log_path = os.path.join(userfile_dir, 'bot.log')
        if os.path.exists(bot_log_path):
            try:
                with open(bot_log_path, 'r', encoding='utf-8', errors='replace') as f:
                    bot_lines = f.readlines()
            except Exception as read_err:
                print(f"Error reading bot.log: {read_err}")
    # 裁切
    if len(bot_lines) > 300:
        bot_lines = bot_lines[-300:]

    # 處理 bot 日誌行
    for line in bot_lines:
        if not line.strip():
            continue
        time_token = extract_log_time(line)
        all_logs.append({"text": line, "time": time_token, "type": "bot"})
        if any(k in line for k in ("ERROR", "Exception", "Error")):
            error_logs_fragments.append(f'<span class="log-entry-error">{line}</span>')
        else:
            bot_logs_fragments.append(f'<span class="log-entry-bot">{line}</span>')

    # 讀取 web 日誌 (檔案模式)
    web_log_path = os.path.join(userfile_dir, 'web.log')
    if os.path.exists(web_log_path):
        try:
            with open(web_log_path, 'r', encoding='utf-8', errors='replace') as f:
                web_lines = f.readlines()
            if len(web_lines) > 300:
                web_lines = web_lines[-300:]
            for line in web_lines:
                if not line.strip():
                    continue
                time_token = extract_log_time(line)
                all_logs.append({"text": line, "time": time_token, "type": "web"})
                if any(k in line for k in ("ERROR", "Exception", "Error")):
                    error_logs_fragments.append(f'<span class="log-entry-error">{line}</span>')
                else:
                    web_logs_fragments.append(f'<span class="log-entry-web">{line}</span>')
        except Exception as web_err:
            print(f"Error reading web.log: {web_err}")

    # 排序 (時間字串可能為空，使用空字串作為 fallback)
    try:
        all_logs.sort(key=lambda x: x.get("time") or "")
    except Exception as sort_err:
        # 若排序失敗（極少發生），紀錄錯誤但繼續
        print(f"Sort logs error: {sort_err}")

    all_logs_text = ''.join(l["text"] for l in all_logs)

    return jsonify({
        "all_logs": all_logs_text or "沒有日誌",  # 舊前端期望純文字
        "bot_logs": "\n".join(bot_logs_fragments) if bot_logs_fragments else "沒有機器人日誌",
        "web_logs": "\n".join(web_logs_fragments) if web_logs_fragments else "沒有網頁請求日誌",
        "error_logs": "\n".join(error_logs_fragments) if error_logs_fragments else "沒有錯誤日誌"
    })

def extract_log_time(log_line):
    """Extract timestamp from log line for sorting"""
    try:
        # Try to extract timestamp in format "2024-12-03 10:50:03,856"
        timestamp_part = log_line.split(" - ")[0] if " - " in log_line else log_line.split(":")[0:2]
        if isinstance(timestamp_part, list):
            timestamp_part = " ".join(timestamp_part)
        return timestamp_part
    except:
        return ""

@bp.route('/api/bot/start', methods=['POST'])
def start_bot():
    """Start the Discord bot with improved authentication"""
    # 檢查認證狀態
    try:
        # 檢查基本登入狀態
        if 'user_id' not in session:
            return jsonify({"status": "error", "message": "未登入，請先登入"}), 401
        if not _session_is_admin():
            return jsonify({"status": "error", "message": "需要管理員權限"}), 403
    except Exception as e:
        print(f"Authentication error in start_bot: {str(e)}")
        return jsonify({"status": "error", "message": f"認證檢查失敗: {str(e)}"}), 500
    global bot_process, bot_start_time
    
    # 如果機器人進程已存在且正在運行，返回警告訊息
    if bot_process and bot_process.poll() is None:
        return jsonify({"status": "warning", "message": "機器人已在運行中"})
    
    try:
        python_path = sys.executable
        
        # 決定使用 bot/bot.py 作為唯一啟動入口
        project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        bot_script_path = os.path.join(project_root, 'bot', 'bot.py')
        if not os.path.exists(bot_script_path):
            return jsonify({"status": "error", "message": f"找不到機器人啟動腳本: {bot_script_path}"}), 404
        print(f"啟動機器人，路徑: {bot_script_path} (模式: direct)")
        
        # 建立一個專用的 Userfile 目錄（如果不存在）
        userfile_dir = os.path.join(project_root, 'Userfile')
        os.makedirs(userfile_dir, exist_ok=True)
        
        # 更新 Mongo 快取 bot_status
        try:
            set_cache('bot_status', {
                'status': 'starting',
                'timestamp': datetime.now().isoformat(),
                'message': '機器人正在啟動中...'
            }, ttl_seconds=3600)
        except Exception:
            pass
            
        # 準備環境變量
        env = os.environ.copy()
        env['PYTHONUNBUFFERED'] = '1'  # 確保 Python 輸出不被緩存，便於日誌記錄
        
        # 使用完整路徑啟動機器人進程，並重定向輸出到日誌文件
        log_file_path = os.path.join(userfile_dir, 'bot.log')
        
        # 開啟日誌文件準備附加內容
        log_file = open(log_file_path, 'a', encoding='utf-8')
        
        # 寫入啟動分隔線
        log_file.write("\n\n" + "="*50 + "\n")
        log_file.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] - 從網頁介面啟動機器人\n")
        log_file.write("="*50 + "\n\n")
        log_file.flush()
        
        # 使用 subprocess 啟動機器人並重定向輸出
        bot_process = subprocess.Popen(
            [python_path, bot_script_path],
            stdout=log_file,
            stderr=log_file,
            env=env,
            cwd=project_root  # 設置工作目錄為專案根目錄
        )
        
        bot_start_time = time.time()
        
        # 更新狀態數據
        update_status_data()
        
        # 等待短暫時間，檢查進程是否立即崩潰
        time.sleep(1)
        if bot_process.poll() is not None:
            try:
                # 讀取最後的錯誤訊息
                with open(log_file_path, 'r', encoding='utf-8', errors='ignore') as error_log:
                    last_lines = error_log.readlines()[-20:]  # 獲取最後20行
                    stderr_output = ''.join(last_lines)
            except Exception as log_err:
                stderr_output = f"無法讀取錯誤日誌: {str(log_err)}"
            
            return jsonify({
                "status": "error", 
                "message": f"機器人啟動後立即退出，錯誤信息: {stderr_output}"
            }), 500
            
        # 啟動監控線程檢查機器人狀態
        def monitor_bot_status():
            try:
                process_running = bot_process and bot_process.poll() is None
                if process_running:
                    try:
                        set_cache('bot_status', {
                            'status': 'online' if bot and bot.is_ready() else 'starting',
                            'timestamp': datetime.now().isoformat(),
                            'pid': bot_process.pid,
                            'message': '機器人已連接並正常運行' if bot and bot.is_ready() else '機器人正在啟動中...'
                        }, ttl_seconds=3600)
                    except Exception:
                        pass
            except Exception as e:
                print(f"監控線程錯誤: {str(e)}")
                
        # 創建監控線程
        monitor_thread = threading.Thread(target=monitor_bot_status)
        monitor_thread.daemon = True  # 設置為守護線程，這樣主程序退出時，線程會自動終止
        monitor_thread.start()
        
        return jsonify({
            "status": "success", 
            "message": "機器人正在啟動中，請稍候...",
            "pid": bot_process.pid
        })
    except Exception as e:
        error_traceback = traceback.format_exc()
        print(f"啟動機器人時發生錯誤: {error_traceback}")
        
        try:
            set_cache('bot_status', {
                'status': 'error',
                'timestamp': datetime.now().isoformat(),
                'error': str(e),
                'message': '機器人啟動失敗'
            }, ttl_seconds=3600)
        except Exception:
            pass
            
        return jsonify({
            "status": "error", 
            "message": f"啟動機器人時發生錯誤: {str(e)}",
            "traceback": error_traceback
        }), 500

@bp.route('/api/bot/stop', methods=['POST'])
def stop_bot():
    """Stop the Discord bot with improved authentication"""
    # 檢查認證狀態
    try:
        # 檢查基本登入狀態
        if 'user_id' not in session:
            return jsonify({"status": "error", "message": "未登入，請先登入"}), 401
        if not _session_is_admin():
            return jsonify({"status": "error", "message": "需要管理員權限"}), 403
    except Exception as e:
        print(f"Authentication error in stop_bot: {str(e)}")
        return jsonify({"status": "error", "message": f"認證檢查失敗: {str(e)}"}), 500
    
    global bot_process
    
    try:
        # 1) 立即更新快取為 stopping 狀態（前端可即時顯示）
        try:
            set_cache('bot_status', {
                'status': 'stopping',
                'timestamp': datetime.now().isoformat(),
                'message': '目前正在下線中...'
            }, ttl_seconds=3600)
        except Exception:
            pass

        stopped = False

        # 2) 嘗試優雅通知 (Presence -> 下線中) 並關閉 bot loop
        graceful_attempted = False
        try:
            from shared_config import bot as shared_bot, get_bot
            bot_instance = shared_bot if shared_bot else get_bot()
            if bot_instance and hasattr(bot_instance, 'close'):
                import asyncio, discord
                async def graceful_shutdown():
                    try:
                        # 變更 Presence 為「下線中」
                        try:
                            await bot_instance.change_presence(status=discord.Status.idle, activity=discord.Game(name='目前正在下線中...'))
                        except Exception as pe:
                            print(f"更新 Presence 失敗: {pe}")
                        await asyncio.sleep(1.0)  # 給 Discord 一點時間廣播
                        await bot_instance.close()
                    except Exception as ce:
                        print(f"優雅關閉失敗: {ce}")
                try:
                    loop = asyncio.get_event_loop()
                    if loop.is_running():
                        loop.create_task(graceful_shutdown())
                    else:
                        loop.run_until_complete(graceful_shutdown())
                    graceful_attempted = True
                except Exception:
                    new_loop = asyncio.new_event_loop()
                    try:
                        asyncio.set_event_loop(new_loop)
                        new_loop.run_until_complete(graceful_shutdown())
                        graceful_attempted = True
                    finally:
                        new_loop.close()
                # 等待最多 3 秒觀察是否自行關閉
                time_limit = time.time() + 3
                while time.time() < time_limit:
                    try:
                        if getattr(bot_instance, 'is_closed', lambda: True)():
                            stopped = True
                            break
                    except Exception:
                        break
                    time.sleep(0.3)
        except Exception as e:
            print(f"優雅關閉階段錯誤: {e}")

        # 3) 若仍未停止，嘗試使用現有進程物件終止
        if not stopped and bot_process and bot_process.poll() is None:
            try:
                print(f"正在終止機器人進程 (PID: {bot_process.pid})")
                bot_process.terminate()
                for _ in range(10):
                    if bot_process.poll() is not None:
                        stopped = True
                        break
                    time.sleep(0.5)
                if not stopped and bot_process.poll() is None:
                    print("優雅退出失敗，強制終止進程")
                    bot_process.kill()
                    time.sleep(1)
                    if bot_process.poll() is not None:
                        stopped = True
            except Exception as e:
                print(f"終止進程時發生錯誤: {e}")

        # 4) 若仍未停止，使用 psutil 搜索並終止
        if not stopped:
            try:
                import psutil
                current_pid = os.getpid()
                for proc in psutil.process_iter(['pid','name','cmdline']):
                    try:
                        if proc.info['pid'] == current_pid:
                            continue
                        cmdline = proc.info['cmdline']
                        if cmdline and len(cmdline) >= 2:
                            joined = ' '.join(cmdline)
                            if 'python' in cmdline[0].lower() and (("bot"+os.sep+"bot.py" in joined) or ('bot/bot.py' in joined)):
                                print(f"找到機器人進程 PID: {proc.info['pid']}")
                                proc.terminate()
                                try:
                                    proc.wait(timeout=5)
                                    stopped = True
                                    print(f"成功終止機器人進程 PID: {proc.info['pid']}")
                                except psutil.TimeoutExpired:
                                    proc.kill()
                                    stopped = True
                                    print(f"強制終止機器人進程 PID: {proc.info['pid']}")
                                break
                    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                        continue
            except Exception as e:
                print(f"使用 psutil 終止進程時發生錯誤: {e}")
        
        # 重置全局變數
        bot_process = None
        
        # 更新狀態檔案
        if stopped:
            try:
                set_cache('bot_status', {
                    'status': 'stopped',
                    'timestamp': datetime.now().isoformat(),
                    'message': '機器人已停止運行'
                }, ttl_seconds=3600)
            except Exception:
                pass
            
            # 更新狀態數據
            update_status_data()
            
            return jsonify({
                "status": "success", 
                "message": "機器人已成功停止"
            })
        else:
            # 即使沒有找到運行的進程，也更新狀態為停止
            try:
                set_cache('bot_status', {
                    'status': 'not_started',
                    'timestamp': datetime.now().isoformat(),
                    'message': '機器人未在運行或已停止'
                }, ttl_seconds=3600)
            except Exception:
                pass
            
            update_status_data()
            
            return jsonify({
                "status": "warning", 
                "message": "未找到運行中的機器人進程，狀態已重置"
            })
            
    except Exception as e:
        error_traceback = traceback.format_exc()
        print(f"停止機器人時發生錯誤: {error_traceback}")
        
        # 更新狀態檔案為錯誤
        try:
            set_cache('bot_status', {
                'status': 'error',
                'timestamp': datetime.now().isoformat(),
                'error': str(e),
                'message': '停止機器人時發生錯誤'
            }, ttl_seconds=3600)
        except Exception:
            pass
            
        return jsonify({
            "status": "error", 
            "message": f"停止機器人時發生錯誤: {str(e)}"
        }), 500

@bp.route('/api/bot/restart', methods=['POST'])
def restart_bot():
    """Restart the Discord bot with improved authentication"""
    # 檢查認證狀態
    try:
        # 檢查基本登入狀態
        if 'user_id' not in session:
            return jsonify({"status": "error", "message": "未登入，請先登入"}), 401
        if not _session_is_admin():
            return jsonify({"status": "error", "message": "需要管理員權限"}), 403
    except Exception as e:
        print(f"Authentication error in restart_bot: {str(e)}")
        return jsonify({"status": "error", "message": f"認證檢查失敗: {str(e)}"}), 500
    # 呼叫 stop_bot() 可能回傳 Response 或 (Response, status_code)
    stop_call_result = stop_bot()
    if isinstance(stop_call_result, tuple):
        stop_resp, _code = stop_call_result
    else:
        stop_resp = stop_call_result

    # 嘗試解析 JSON 內容（Flask Response 推薦用 get_json）
    stop_data = None
    try:
        stop_data = stop_resp.get_json(silent=True)
    except Exception:
        stop_data = None

    if stop_data:
        stop_status = stop_data.get('status')
        # 僅當 stop 失敗且不是 warning (例如 already stopped) 時才直接返回
        if stop_status not in ('success', 'warning'):
            return stop_resp
    # 若無法解析 JSON，視為可繼續嘗試啟動

    # 等待短暫時間確保資源釋放
    time.sleep(2)
    return start_bot()

def initialize_bot_monitor():
    """Initialize bot monitoring if bot is already running"""
    global bot_start_time
    
    # Check if bot is already running through the shared bot instance
    if bot and bot.is_ready():
        bot_start_time = time.time()
        update_status_data()

@bp.route('/api/system/stats')
def get_system_stats():
    """Get system resource statistics"""
    try:
        # Get system information
        system_info = {
            "os": platform.system(),
            "os_version": platform.version(),
            "python_version": platform.python_version(),
            "cpu_count": psutil.cpu_count(logical=True),
            "cpu_physical": psutil.cpu_count(logical=False),
            "memory_total": psutil.virtual_memory().total,
            "memory_available": psutil.virtual_memory().available
        }
        
        # Get current resource usage
        cpu_percent = psutil.cpu_percent(interval=0.5)
        memory_usage = psutil.virtual_memory()
        memory_percent = memory_usage.percent
        disk_usage = psutil.disk_usage('/')
        disk_percent = disk_usage.percent
        
        # Get network stats if available
        try:
            net_io = psutil.net_io_counters()
            network = {
                "bytes_sent": net_io.bytes_sent,
                "bytes_recv": net_io.bytes_recv,
                "packets_sent": net_io.packets_sent,
                "packets_recv": net_io.packets_recv
            }
        except Exception:
            network = {
                "bytes_sent": 0,
                "bytes_recv": 0,
                "packets_sent": 0,
                "packets_recv": 0
            }
        
        # Get process stats for the current Python process
        process = psutil.Process()
        process_info = {
            "cpu_percent": process.cpu_percent(interval=0.1),
            "memory_percent": process.memory_percent(),
            "memory_rss": process.memory_info().rss,
            "memory_vms": process.memory_info().vms,
            "threads": process.num_threads(),
            "creation_time": datetime.fromtimestamp(process.create_time()).strftime("%Y-%m-%d %H:%M:%S")
        }
        
        # Combine all information
        stats = {
            "system": system_info,
            "resources": {
                "cpu_percent": cpu_percent,
                "memory_percent": memory_percent,
                "memory_used": memory_usage.used,
                "memory_available": memory_usage.available,
                "disk_percent": disk_percent,
                "disk_used": disk_usage.used,
                "disk_free": disk_usage.free
            },
            "network": network,
            "process": process_info,
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }
        
        return jsonify(stats)
    except Exception as e:
        print(f"Error getting system stats: {str(e)}")
        return jsonify({"error": str(e)}), 500

@bp.route('/api/bot/logs')
def get_bot_logs():
    """Get recent bot logs"""
    try:
        project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        userfile_dir = os.path.join(project_root, 'Userfile')
        
        # Bot log file path
        bot_log_path = os.path.join(userfile_dir, 'bot.log')
        
        lines_to_return = 200  # Number of recent log lines to return
        all_logs = []
        
        if os.path.exists(bot_log_path):
            with open(bot_log_path, 'r', encoding='utf-8', errors='replace') as log_file:
                # Get the last N lines
                all_lines = log_file.readlines()
                recent_lines = all_lines[-lines_to_return:] if len(all_lines) > lines_to_return else all_lines
                
                for line in recent_lines:
                    line = line.strip()
                    if line:
                        # Try to parse log entry
                        try:
                            # Extract timestamp and level if possible
                            match = re.match(r'(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3}) - (\w+) - (.+)', line)
                            if match:
                                timestamp, level, message = match.groups()
                                log_entry = {
                                    "timestamp": timestamp,
                                    "level": level,
                                    "message": message.strip(),
                                    "raw": line
                                }
                            else:
                                log_entry = {
                                    "timestamp": "",
                                    "level": "INFO",
                                    "message": line,
                                    "raw": line
                                }
                            
                            # Add level indicator for UI formatting
                            log_entry["is_error"] = "ERROR" in line or "CRITICAL" in line
                            log_entry["is_warning"] = "WARNING" in line and not log_entry["is_error"]
                            
                            all_logs.append(log_entry)
                        except Exception:
                            # If parsing fails, add the raw line
                            all_logs.append({
                                "timestamp": "",
                                "level": "UNKNOWN",
                                "message": line,
                                "raw": line,
                                "is_error": False,
                                "is_warning": False
                            })
        
        # Group logs by category
        error_logs = [log for log in all_logs if log["is_error"]]
        warning_logs = [log for log in all_logs if log["is_warning"]]
        info_logs = [log for log in all_logs if not log["is_error"] and not log["is_warning"]]
        
        return jsonify({
            "logs": all_logs,
            "error_logs": error_logs,
            "warning_logs": warning_logs,
            "info_logs": info_logs,
            "total_count": len(all_logs),
            "error_count": len(error_logs),
            "warning_count": len(warning_logs),
            "info_count": len(info_logs)
        })
    except Exception as e:
        print(f"Error getting bot logs: {str(e)}")
        return jsonify({"error": str(e)}), 500

@bp.route('/api/bot/usage')
def get_bot_usage():
    """Get bot usage statistics"""
    try:
        from shared_config import bot, get_bot
        bot_instance = bot if bot else get_bot()
        
        if not bot_instance or not hasattr(bot_instance, 'is_ready') or not bot_instance.is_ready():
            return jsonify({
                "guild_count": 0,
                "member_count": 0,
                "channel_count": 0,
                "command_count": 0,
                "voice_connections": 0,
                "message": "機器人未運行或未就緒"
            })
        
        # 計算基本統計
        guild_count = len(bot_instance.guilds) if hasattr(bot_instance, 'guilds') else 0
        voice_connections = len(bot_instance.voice_clients) if hasattr(bot_instance, 'voice_clients') else 0
        
        # 計算成員和頻道總數
        total_members = 0
        total_channels = 0
        
        if hasattr(bot_instance, 'guilds'):
            for guild in bot_instance.guilds:
                if hasattr(guild, 'member_count'):
                    total_members += guild.member_count
                if hasattr(guild, 'channels'):
                    total_channels += len(guild.channels)
        
        # 嘗試從日誌或資料庫獲取命令使用次數
        command_count = 0
        try:
            # 這裡可以從資料庫或其他來源獲取命令使用統計
            # 目前使用簡單的估算
            command_count = guild_count * 10  # 每個伺服器平均 10 個命令使用
        except Exception:
            pass
        
        return jsonify({
            "guild_count": guild_count,
            "member_count": total_members,
            "channel_count": total_channels,
            "command_count": command_count,
            "voice_connections": voice_connections,
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        })
    except Exception as e:
        print(f"Error getting bot usage: {str(e)}")
        return jsonify({
            "guild_count": 0,
            "member_count": 0,
            "channel_count": 0,
            "command_count": 0,
            "voice_connections": 0,
            "error": str(e)
        }), 500

# 注意：此檔案先前有兩個相同端點 get_top_commands，已移除較早的靜態假資料版本，保留下方依日誌統計的版本

@bp.route('/api/bot/cogs')
def get_cogs():
    """Get loaded cogs/extensions"""
    try:
        from shared_config import bot, get_bot
        bot_instance = bot if bot else get_bot()
        
        if not bot_instance:
            return jsonify({
                "cogs": [],
                "message": "機器人未初始化"
            })
        
        # 統一的合法 Cog 名稱清單（邏輯核心）
        valid_cogs = [
            'user_info_cog', 'voice_room_management', 'account_cog', 'announcement_cog',
            'chat_cog', 'error_handler_cog', 'help_cog', 'report_cog', 'update_handler_cog',
            'voice_slash', 'school_note_cog'
        ]

        # 取得目前已載入的 extension key (如 bot.cogs.xxx 或 cogs.xxx)
        loaded_extensions = set()
        if hasattr(bot_instance, 'extensions'):
            loaded_extensions = set(bot_instance.extensions.keys())

        def build_variants(name: str):
            return [name, f'bot.cogs.{name}', f'cogs.{name}']

        cogs_payload = []
        loaded_count = 0
        for name in valid_cogs:
            variants = build_variants(name)
            loaded_key = next((v for v in variants if v in loaded_extensions), None)
            is_loaded = loaded_key is not None
            if is_loaded:
                loaded_count += 1
            cogs_payload.append({
                'name': name,
                'full_name': loaded_key or f'bot.cogs.{name}',
                'status': '已載入' if is_loaded else '未載入',
                'loaded': is_loaded
            })

        # 也將那些不在 valid_cogs 但目前已載入的其他 extensions 顯示出來（避免遺漏）
        for ext in sorted(loaded_extensions):
            base = ext.split('.')[-1]
            if base not in valid_cogs:
                cogs_payload.append({
                    'name': base,
                    'full_name': ext,
                    'status': '已載入',
                    'loaded': True,
                    'extra': True  # 標記為額外
                })
                loaded_count += 1

        return jsonify({
            'cogs': cogs_payload,
            'total_loaded': loaded_count,
            'total_available': len(cogs_payload)
        })
    # 注意：下方曾有重複定義的 get_cogs()，已移除以避免 endpoint 衝突
    except Exception as e:
        print(f"Error getting cogs: {str(e)}")
        traceback.print_exc()
        return jsonify({
            'status': 'error',
            'message': f'獲取 Cog 模組時發生錯誤: {str(e)}'
        }), 500

@bp.route('/api/bot/cogs/<cog_name>/load', methods=['POST'])
@discord_required
def load_cog(cog_name):
    """載入指定的 Cog 模組"""
    try:
        if not bot or not bot.is_ready():
            return jsonify({'error': 'Bot is not ready'}), 503
        
        # 安全檢查 - 確保 cog_name 是合法的
        valid_cogs = [
            'chat_cog', 'account_cog', 'user_info_cog', 'voice_room_management',
            'report_cog', 'help_cog', 'update_handler_cog', 'error_handler_cog',
            'announcement_cog', 'school_note_cog', 'voice_slash'
        ]
        
        if cog_name not in valid_cogs:
            return jsonify({
                'status': 'error',
                'message': f'無效的 Cog 模組名稱: {cog_name}'
            }), 400
        
        # 檢查 Cog 是否已經載入（支援多種模組前綴）
        name_variants = [cog_name, f'bot.cogs.{cog_name}', f'cogs.{cog_name}']
        if any(variant in bot.extensions for variant in name_variants):
            return jsonify({
                'status': 'warning',
                'message': f'Cog 模組 {cog_name} 已經載入'
            })
        
        # 使用 asyncio 執行異步載入
        async def load_extension_async():
            try:
                # 依序嘗試不同名稱變體
                last_err = None
                for mod in name_variants:
                    try:
                        await bot.load_extension(mod)
                        return True, None
                    except Exception as e:
                        last_err = str(e)
                        continue
                return False, last_err or 'Unknown import error'
            except Exception as e:
                return False, str(e)
        
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        success, error = loop.run_until_complete(load_extension_async())
        loop.close()
        
        if success:
            return jsonify({
                'status': 'success',
                'message': f'成功載入 Cog 模組: {cog_name}'
            })
        else:
            return jsonify({
                'status': 'error',
                'message': f'載入 Cog 模組 {cog_name} 時發生錯誤: {error}'
            }), 500
            
    except Exception as e:
        print(f"Error loading cog {cog_name}: {str(e)}")
        traceback.print_exc()
        return jsonify({
            'status': 'error',
            'message': f'載入 Cog 模組 {cog_name} 時發生錯誤: {str(e)}'
        }), 500

