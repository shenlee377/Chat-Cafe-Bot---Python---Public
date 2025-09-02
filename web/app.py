import os.path
import sys
import threading
import psutil
import logging
from logging.handlers import RotatingFileHandler
import re
import time
import json
from datetime import datetime, timedelta
from flask_session import Session  # 引入 Flask-Session
from flask_login import LoginManager  # 添加 Flask-Login
import traceback
import subprocess
import asyncio
import importlib
import inspect  # 添加這行，確保 inspect 模組被導入
import secrets  # 用於生成安全的 SECRET_KEY

# Load environment variables from .env file
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    print("Warning: python-dotenv not available, skipping .env file loading")

current_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(current_dir)
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)

# Import Config before other imports to avoid undefined issues
from config import Config

from flask import Flask, render_template, jsonify, request, session, redirect, url_for, send_file, g
import json
from discord.ext import commands
import discord
from werkzeug.exceptions import HTTPException
from functools import wraps
import requests
from flask_cors import CORS
import qrcode
from io import BytesIO
import shared_config  # Ensure shared_config is imported
shared_config.bot_status = "not_started"
try:
    from web.db_mongo import set_cache, get_cache
except Exception:  # Mongo 未就緒時降級
    def set_cache(*a, **k):
        pass
    def get_cache(*a, **k):
        return None

# Global web log handler
web_log_handler = None
web_logger = None

# Set up separate logging for web and bot
def setup_web_logging():
    """Set up separate logging for web requests and activities"""
    global web_log_handler, web_logger
    
    # Create Userfile directory if it doesn't exist
    userfile_dir = os.path.join(os.path.dirname(__file__), 'Userfile')
    if not os.path.exists(userfile_dir):
        userfile_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'Userfile')
    
    if not os.path.exists(userfile_dir):
        os.makedirs(userfile_dir)
    
    # Create web.log file for Flask logging
    web_log_path = os.path.join(userfile_dir, 'web.log')
    
    # Set up file handler for web.log
    web_log_handler = RotatingFileHandler(
        web_log_path, 
        maxBytes=10*1024*1024,  # 10MB
        backupCount=5,
        encoding='utf-8'
    )
    web_log_handler.setLevel(logging.INFO)
    web_log_handler.setFormatter(logging.Formatter(
        '%(asctime)s - %(levelname)s - [WEB] %(message)s'
    ))
    
    # Create web logger
    web_logger = logging.getLogger('web_app')
    web_logger.setLevel(logging.INFO)
    
    # Remove existing handlers
    if web_logger.handlers:
        for handler in web_logger.handlers:
            web_logger.removeHandler(handler)
    
    # Add our custom handler
    web_logger.addHandler(web_log_handler)
    web_logger.propagate = False
    
    # Configure Flask werkzeug logger
    werkzeug_logger = logging.getLogger('werkzeug')
    werkzeug_logger.setLevel(logging.INFO)
    
    # Remove existing handlers
    if werkzeug_logger.handlers:
        for handler in werkzeug_logger.handlers:
            web_logger.removeHandler(handler)
    
    # Add our custom handler to werkzeug logger
    werkzeug_logger.addHandler(web_log_handler)
    werkzeug_logger.propagate = False
    
    # Add handler for the generic Flask logger
    flask_logger = logging.getLogger('flask')
    flask_logger.setLevel(logging.INFO)
    if flask_logger.handlers:
        for handler in flask_logger.handlers:
            flask_logger.removeHandler(handler)
    flask_logger.addHandler(web_log_handler)
    flask_logger.propagate = False
    
    # Log initialization
    web_logger.info("Web logging initialized")
    
    return web_logger

# Initialize web logging
web_logger = setup_web_logging()

# Import bot and shared_config components
from bot.cogs.user_info_cog import UserInfoCog
from bot.cogs.voice_room_management import VoiceRoomManager
# Import shared_config components after ensuring Config is available
from shared_config import bot, queue_update, get_bot, get_cached_guild_info

# 使用 register_all_routes 自動載入所有 routes
from web.routes import register_all_routes

# 創建 ThreadPoolExecutor 用於處理異步操作
from concurrent.futures import ThreadPoolExecutor
executor = ThreadPoolExecutor(max_workers=3)

def run_async(coro):
    """執行異步代碼的輔助函數"""
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()

# Initialize Flask app
template_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), 'templates'))
static_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), 'static'))
app = Flask(__name__, 
            template_folder=template_dir,
            static_folder=static_dir)

# 定義管理員用戶 ID
ADMIN_USER_IDS = getattr(Config, 'ADMIN_USER_IDS', [])

# 使用 Config 類的配置
app.config.from_object(Config)

# 確保 session 配置正確
app.config['SESSION_TYPE'] = 'filesystem'  # 使用檔案系統儲存 session
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(hours=24)
app.config['SESSION_FILE_DIR'] = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'Userfile', 'flask_session')
app.config['SESSION_USE_SIGNER'] = True
app.config['SESSION_COOKIE_DOMAIN'] = None  # 重要：明確設置為 None，防止 domain 為 property 對象
app.config['SESSION_COOKIE_SECURE'] = False  # 根據需要在生產環境中設置為 True
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'

# 強化 SECRET_KEY：若環境變數為空字串 / None / 過短 或仍是開發預設值，動態生成安全值
try:
    current_key = app.config.get('SECRET_KEY')
    if not current_key or len(str(current_key)) < 16 or str(current_key).startswith('development-key-not-for-production'):
        new_key = secrets.token_hex(32)
        app.config['SECRET_KEY'] = new_key
        app.secret_key = new_key
        web_logger.warning("SECRET_KEY 缺失或不安全，已在執行期間自動生成新的隨機值。請在部署環境設定持久化的 SECRET_KEY 以避免每次重啟使 session 失效。")
    else:
        # 同步到 app.secret_key 以確保 Flask-Session 能取得
        app.secret_key = current_key
except Exception as _sec_err:
    web_logger.error(f"處理 SECRET_KEY 時發生錯誤: {_sec_err}")

# 確保 session 目錄存在
if not os.path.exists(app.config['SESSION_FILE_DIR']):
    os.makedirs(app.config['SESSION_FILE_DIR'])

# 初始化 Flask-Session
Session(app)

# 初始化 Flask-Login
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'auth.login'  # 設定登入視圖
login_manager.login_message = '請先登入以訪問此頁面'
login_manager.login_message_category = 'warning'

# 設定 secret_key（如 session 需要）
if not app.secret_key:
    app.secret_key = Config.SECRET_KEY if hasattr(Config, 'SECRET_KEY') else os.urandom(24)

# 添加 isdigit 自定義過濾器
@app.template_filter('isdigit')
def isdigit_filter(s):
    """檢查字串是否只包含數字的模板過濾器"""
    if s is None:
        return False
    return str(s).isdigit()

# 確保 register_all_routes 在定義自己的路由之前調用
# 這樣可以確保手動定義的路由優先級更高
try:
    # 在導入路由之前，修正Python的模塊搜索路徑
    import sys
    # 確保web/routes目錄在模塊搜索路徑中
    routes_path = os.path.join(current_dir, 'routes')
    if routes_path not in sys.path:
        sys.path.append(routes_path)
    
    # 嘗試註冊所有路由
    register_all_routes(app)
    web_logger.info("所有路由已成功註冊")
except Exception as e:
    error_traceback = traceback.format_exc()
    web_logger.error(f"註冊路由時發生錯誤: {str(e)}\n{error_traceback}")
    print(f"Error registering routes: {e}")
    print(f"Traceback: {error_traceback}")
    # 即使註冊失敗，也要繼續執行，避免完全無法啟動

# (YouTube 已移除) Spotify 路由由 register_all_routes 自動註冊

bot_process = None

# 初始化管理器
voice_manager = None

def init_voice_manager():
    global voice_manager
    if not voice_manager and bot and bot.is_ready():
        voice_manager = VoiceRoomManager(bot)

# 替换 @app.before_first_request 为 before_request
@app.before_request
def before_request():
    try:
        init_voice_manager()
    except Exception as e:
        web_logger.error(f"初始化語音管理器時出錯: {str(e)}")

# 处理可能的初始化错误
@app.errorhandler(500)
def handle_init_error(e):
    # 確定是否是認證相關請求
    auth_paths = ['/auth/login', '/auth/callback', '/auth/password_login', '/callback']
    is_auth_request = any(request.path.startswith(path) for path in auth_paths)
    
    # 從 shared_config 中獲取 Bot 狀態檢查函數
    from shared_config import is_bot_ready
    
    # 檢查請求路徑，對認證相關請求不檢查 Bot 狀態
    if is_auth_request:
        web_logger.info(f"認證相關請求 {request.path} 跳過 Bot 狀態檢查")
        return handle_error(e)
        
    # 直接依賴 shared_config 狀態（已移除 bot_status.json 檢查）
    if is_bot_ready():
        return handle_error(e)
        
    # 常規方式檢查 Bot 狀態
    if not bot or not bot.is_ready():
        return jsonify({
            'error': 'Bot is not ready',
            'message': 'Please wait for the bot to initialize',
            'status_code': 503
        }), 503
        
    # 如果所有條件都不符合，回到標準錯誤處理
    return handle_error(e)

# 錯誤處理
@app.errorhandler(Exception)
def handle_error(e):
    # 取得完整的錯誤追蹤
    error_traceback = traceback.format_exc()
    
    # 如果是 HTTP 異常，直接返回
    if isinstance(e, HTTPException):
        response = jsonify({
            'error': str(e),
            'message': e.description,
            'status_code': e.code
        })
        return response, e.code
    
    # 處理檔案找不到的錯誤：嘗試自動修正檔案路徑
    if isinstance(e, FileNotFoundError) and 'Userfile' in str(e):
        error_path = str(e)
        try:
            web_logger.error(f"檔案找不到錯誤: {error_path}")
            
            # 從錯誤訊息中提取檔案路徑
            import re
            match = re.search(r"'([^']*)'", error_path)
            if match:
                original_path = match.group(1)
                
                # 嘗試進行路徑修正 - 移除多餘的 web 目錄
                if '\\web\\Userfile\\' in original_path:
                    corrected_path = original_path.replace('\\web\\Userfile\\', '\\Userfile\\')
                    web_logger.info(f"嘗試修正檔案路徑: {original_path} -> {corrected_path}")
                    
                    # 檢查修正後的路徑是否存在
                    if os.path.exists(corrected_path):
                        # 如果是從下載路由發起的請求，嘗試使用修正後的路徑重新處理
                        referer = request.headers.get('Referer', '')
                        if '/files/download/' in referer or request.path.startswith('/files/download/'):
                            web_logger.info(f"正在使用修正後的路徑 {corrected_path} 發送檔案")
                            
                            # 獲取原始檔案名
                            original_filename = os.path.basename(original_path)
                            
                            # 使用修正後的路徑呼叫 send_file
                            return send_file(corrected_path, as_attachment=True, download_name=original_filename)
        except Exception as fix_error:
            web_logger.error(f"嘗試修正檔案路徑時出錯: {str(fix_error)}")
    
    # 其他異常，返回 500 錯誤
    print(f"Unhandled Error: {error_traceback}")
    web_logger.error(f"未處理的錯誤: {str(e)}\n{error_traceback}")
    
    response = jsonify({
        'error': str(e),
        'message': 'An unexpected error occurred',
        'status_code': 500
    })
    return response, 500

# 更新現有的 login_required 裝飾器
from flask_login import login_required

# 修改 Discord 檢查裝飾器，分為兩種：discord_required 和 admin_required
def discord_required(f):
    """檢查用戶是否已使用 Discord 登入，但不檢查管理員權限"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            session['next'] = request.url
            return redirect(url_for('auth.login', message='請先登入以繼續操作'))
            
        # 檢查用戶是否已連接 Discord
        if 'discord_id' not in session:
            web_logger.warning(f"用戶 {session.get('user_id')} 嘗試訪問需要 Discord 的頁面，但尚未連接 Discord")
            return redirect(url_for('auth.profile', message='您需要連接 Discord 帳號才能訪問此頁面'))
        
        return f(*args, **kwargs)
    return decorated_function

# 新增管理員檢查裝飾器 - 移除與路由中 admin_required 衝突的部分
def admin_required(f):
    """檢查用戶是否有管理員權限 (已改用 MongoDB)"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            session['next'] = request.url
            return redirect(url_for('auth.login', message='請先登入以繼續操作'))

        user_id = session.get('user_id')
        discord_id = session.get('discord_id')

        # 先看 session 及 Config 管理員名單
        admin_status = bool(session.get('is_admin')) or str(user_id) in ADMIN_USER_IDS or (discord_id and str(discord_id) in ADMIN_USER_IDS)

        # 若尚未確定，從 MongoDB 查詢
        if not admin_status:
            try:
                from web.db_mongo import get_user_by_account, get_user_by_discord_id
                mongo_user = get_user_by_account(str(user_id)) or (get_user_by_discord_id(str(discord_id)) if discord_id else None)
                if mongo_user and mongo_user.get('is_admin') in (True, 1, '1'):
                    admin_status = True
                    session['is_admin'] = True
                    web_logger.info(f"用戶 {user_id} 透過 MongoDB 確認為管理員")
            except Exception as e:
                web_logger.error(f"從 MongoDB 檢查管理員狀態失敗: {e}")

        web_logger.info(f"用戶 {user_id} (Discord ID: {discord_id}) 管理員檢查結果: {admin_status}")

        if not admin_status:
            web_logger.warning(f"用戶 {user_id} 嘗試訪問管理頁面但不是管理員")
            return redirect(url_for('auth.profile', message='您需要管理員權限才能訪問此頁面'))

        g.is_admin = True
        return f(*args, **kwargs)
    return decorated_function

def is_admin(user_id):
    # 首先檢查 session 中是否已經有管理員標記
    from flask import session
    if 'is_admin' in session and session.get('is_admin'):
        return True
    
    # 如果 session 中沒有管理員標記，則檢查是否在管理員用戶 ID 列表中
    return str(user_id) in ADMIN_USER_IDS

@login_manager.user_loader
def load_user(user_id):
    """用於 Flask-Login 的用戶加載函數 (MongoDB 版本)"""
    from flask_login import UserMixin

    class User(UserMixin):
        def __init__(self, id):
            self.id = id

    try:
        from web.db_mongo import get_user_by_account, get_user_by_discord_id
        mongo_user = get_user_by_account(str(user_id))
        if not mongo_user and str(user_id).isdigit():
            mongo_user = get_user_by_discord_id(str(user_id))
        if mongo_user:
            return User(user_id)
    except Exception as e:
        web_logger.error(f"MongoDB 加載用戶時出錯: {e}")

    if 'user_id' in session and session['user_id'] == user_id:
        return User(user_id)
    return None

@app.route('/api/environment-info')
def environment_info():
    """調試端點：顯示環境資訊（使用 Mongo 快取，不再讀取本地 JSON）"""
    env_info = {
        'railway_environment': os.environ.get('RAILWAY_ENVIRONMENT'),
        'railway_project_id': os.environ.get('RAILWAY_PROJECT_ID'),
        'is_railway': os.environ.get('RAILWAY_ENVIRONMENT') is not None or os.environ.get('RAILWAY_PROJECT_ID') is not None,
        'port': os.environ.get('PORT'),
        'python_path': sys.executable,
        'working_directory': os.getcwd(),
        'environment_variables': {k: v for k, v in os.environ.items() if 'RAILWAY' in k or k in ['PORT', 'PYTHONPATH']},
    }
    try:
        cache_status = get_cache('bot_status') or {}
        if cache_status:
            env_info['bot_status'] = cache_status
    except Exception as e:
        env_info['bot_status_error'] = str(e)
    return jsonify(env_info)

@app.route('/api/session-config')
def session_config_info():
    """診斷端點：檢視目前 session 相關設定與 SECRET_KEY 狀態 (不回傳真實金鑰)。"""
    try:
        key_present = bool(app.config.get('SECRET_KEY'))
        key_length = len(app.config.get('SECRET_KEY')) if key_present else 0
        suspected_auto = key_length == 64 and 'development-key-not-for-production' not in str(app.config.get('SECRET_KEY'))
        return jsonify({
            'SESSION_TYPE': app.config.get('SESSION_TYPE'),
            'SESSION_FILE_DIR_exists': os.path.exists(app.config.get('SESSION_FILE_DIR')),
            'SESSION_USE_SIGNER': app.config.get('SESSION_USE_SIGNER'),
            'SESSION_COOKIE_DOMAIN': app.config.get('SESSION_COOKIE_DOMAIN'),
            'secret_key_present': key_present,
            'secret_key_length': key_length,
            'secret_key_auto_generated_guess': suspected_auto,
            'warning': '請在部署環境設定固定 SECRET_KEY 以避免重啟後登入狀態失效' if suspected_auto else None
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/')
@app.route('/index')
def index():
    try:
        # 檢查是否是測試模式或用戶已登入（必須同時通過 2FA 或不需要 2FA）
        is_test = request.args.get('test') == 'dashboard'
        is_logged_in = session.get('user_id') is not None and (not session.get('requires_2fa') or session.get('2fa_passed'))

        # 如果用戶已登入或是測試模式，提供儀表板功能
        if is_logged_in or is_test:
            # 獲取伺服器與系統統計資料（改為實際資料來源）
            try:
                from shared_config import bot as shared_bot
                local_bot = get_bot()
                bot_instance = shared_bot if shared_bot else local_bot

                # 初始統計結構
                stats = {
                    'user_count': 0,            # 平台使用者或伺服器成員數
                    'user_growth': 0,
                    'voice_rooms': 0,           # 活躍語音房
                    'voice_rooms_growth': 0,
                    'command_count': 0,         # 已載入命令數
                    'command_growth': 0,
                    'pending_reports': 0,       # 待處理檢舉
                    'reports_decrease': 0
                }

                # 1. 使用者總數 (優先 Mongo，用不到則 fallback Discord guild member_count)
                user_source = 'guild'
                try:
                    # 延遲導入，避免 Mongo 未安裝時崩潰
                    from web.db_mongo import users_col
                    stats['user_count'] = users_col().count_documents({})
                    user_source = 'mongo'
                except Exception:
                    guilds_attr = getattr(bot_instance, 'guilds', None) if bot_instance else None
                    if guilds_attr is not None and len(guilds_attr) > 0:
                        guild = guilds_attr[0]
                        stats['user_count'] = getattr(guild, 'member_count', len(getattr(guild, 'members', [])))

                # 2. 語音房數量 (優先 Mongo voice_rooms 集合 -> active 未關閉)
                try:
                    from web.db_mongo import voice_rooms_col
                    # active 欄位不是 False 或尚未關閉
                    stats['voice_rooms'] = voice_rooms_col().count_documents({'$or': [
                        {'active': {'$ne': False}},
                        {'closed_at': {'$exists': False}}
                    ]})
                except Exception:
                    # fallback: 直接從 guild 取 voice channel 數
                    try:
                        guilds_attr = getattr(bot_instance, 'guilds', None) if bot_instance else None
                        if guilds_attr is not None and len(guilds_attr) > 0:
                            guild = guilds_attr[0]
                            voice_channels = [ch for ch in getattr(guild, 'channels', []) if str(getattr(ch, 'type', '')) == 'voice']
                            stats['voice_rooms'] = len(voice_channels)
                    except Exception:
                        pass

                # 3. 命令數 (遍歷 bot 的已載入命令)
                try:
                    if bot_instance and getattr(bot_instance, 'walk_commands', None):
                        stats['command_count'] = len(list(bot_instance.walk_commands()))
                except Exception:
                    pass

                # 4. 待處理檢舉數 (MongoDB reports 集合)
                try:
                    from web.db_mongo import get_note_db
                    reports_col = get_note_db()['reports']
                    stats['pending_reports'] = reports_col.count_documents({'status': 'pending'})
                except Exception:
                    stats['pending_reports'] = 0

                # 5. 歷史統計與成長率 (以檔案儲存每日 snapshot)
                history_path = os.path.join('Userfile', 'dashboard_stats.json')
                history = {}
                today_key = datetime.now().strftime('%Y-%m-%d')
                try:
                    import json
                    if os.path.exists(history_path):
                        with open(history_path, 'r', encoding='utf-8') as hf:
                            history = json.load(hf)
                    if 'dates' not in history:
                        history['dates'] = {}
                    # 寫入今日 snapshot
                    history['dates'][today_key] = {
                        'user_count': stats['user_count'],
                        'voice_rooms': stats['voice_rooms'],
                        'command_count': stats['command_count'],
                        'pending_reports': stats['pending_reports']
                    }
                    # 找昨天資料
                    from datetime import timedelta
                    yesterday_key = (datetime.now() - timedelta(days=1)).strftime('%Y-%m-%d')
                    yesterday = history['dates'].get(yesterday_key)
                    if yesterday:
                        def growth(now_v, old_v):
                            if old_v is None:
                                return 0
                            old_v = max(old_v, 1)
                            return round((now_v - old_v) / old_v * 100, 2)
                        stats['user_growth'] = growth(stats['user_count'], yesterday.get('user_count'))
                        stats['voice_rooms_growth'] = growth(stats['voice_rooms'], yesterday.get('voice_rooms'))
                        stats['command_growth'] = growth(stats['command_count'], yesterday.get('command_count'))
                        # reports_decrease: 待處理檢舉下降率 (昨天 pending - 今天 pending)
                        if 'pending_reports' in yesterday:
                            old_pr = max(yesterday['pending_reports'], 1)
                            diff = yesterday['pending_reports'] - stats['pending_reports']
                            stats['reports_decrease'] = round(diff / old_pr * 100, 2)
                    # 保留最近 30 天
                    if len(history['dates']) > 40:
                        # 按日期排序刪除最舊
                        for d in sorted(history['dates'].keys())[:-40]:
                            history['dates'].pop(d, None)
                    history['last_update'] = datetime.now().isoformat()
                    with open(history_path, 'w', encoding='utf-8') as hf:
                        json.dump(history, hf, ensure_ascii=False, indent=2)
                except Exception as he:
                    web_logger.warning(f"儀表板歷史統計處理失敗: {he}")

                # 6. 圖表資料 (最近 7 天)
                from datetime import timedelta
                labels = []
                online_users = []
                voice_usage = []
                try:
                    for i in range(6, -1, -1):  # 6..0
                        day = (datetime.now() - timedelta(days=i)).strftime('%Y-%m-%d')
                        labels.append(day[5:])  # MM-DD
                        snap = history.get('dates', {}).get(day, {})
                        online_users.append(snap.get('user_count', 0))
                        voice_usage.append(snap.get('voice_rooms', 0))
                except Exception:
                    # fallback 單點
                    labels = [today_key]
                    online_users = [stats['user_count']]
                    voice_usage = [stats['voice_rooms']]

                # 7. 命令使用分佈 (暫無細項 -> 依命令所在 cogs 粗略分組)
                command_labels = []
                command_data = []
                try:
                    if bot_instance and getattr(bot_instance, 'walk_commands', None):
                        from collections import Counter
                        counter = Counter()
                        for cmd in bot_instance.walk_commands():
                            qual = getattr(cmd, 'qualified_name', 'unknown')
                            # cog 名稱
                            cog_name = getattr(cmd.cog, 'qualified_name', None) if getattr(cmd, 'cog', None) else '其他'
                            counter[cog_name] += 1
                        for name, cnt in counter.most_common():
                            command_labels.append(name)
                            command_data.append(cnt)
                    if not command_labels:
                        command_labels = ['指令']
                        command_data = [stats['command_count']]
                except Exception:
                    command_labels = ['指令']
                    command_data = [stats['command_count']]

                # 8. 最近活動 (簡易：基於最新快照資料來源)
                recent_activities = []
                try:
                    recent_activities.append({
                        'icon': 'fa-database',
                        'title': f"來源: {'Mongo' if user_source=='mongo' else 'Discord Guild'} 使用者統計已更新",
                        'time': '剛剛',
                        'action_url': '/admin/members'
                    })
                    recent_activities.append({
                        'icon': 'fa-microphone',
                        'title': f"目前活躍語音房: {stats['voice_rooms']}",
                        'time': '剛剛',
                        'action_url': '/voice-rooms'
                    })
                    recent_activities.append({
                        'icon': 'fa-flag',
                        'title': f"待處理檢舉: {stats['pending_reports']}",
                        'time': '剛剛',
                        'action_url': '/admin/reports'
                    })
                except Exception:
                    pass

                # 使用者資訊 & 日期
                user = {'username': session.get('username', '測試管理員' if is_test else '管理員')}
                current_date = datetime.now().strftime('%Y年%m月%d日')

                return render_template('dashboard.html',
                                      user=user,
                                      current_date=current_date,
                                      stats=stats,
                                      recent_activities=recent_activities,
                                      activity_labels=labels,
                                      online_users=online_users,
                                      voice_usage=voice_usage,
                                      command_labels=command_labels,
                                      command_data=command_data)

            except Exception as e:
                web_logger.error(f"準備儀表板資料時發生錯誤: {str(e)}")
                return render_template('index.html')
        else:
            # 用戶未登入或尚未通過 2FA
            return render_template('index.html')
    except Exception as e:
        print(f"Error in index route: {e}")
        return handle_error(e)

@app.route('/api/permissions')
@login_required
def get_permissions():
    try:
        # 確保 bot 不為 None 且已經初始化
        if not bot or not hasattr(bot, 'guilds') or not bot.guilds:
            return jsonify({
                'error': 'Bot is not ready or has no guilds',
                'roles': {},
                'channels': {}
            }), 503  # Service Unavailable
            
        guild = bot.guilds[0]
        permissions_data = {
            'roles': {},
            'channels': {}
        }
        # Add permissions data logic here
        return jsonify(permissions_data)
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# Enable CORS if necessary
CORS(app)

#Add endpoint to get all roles

@app.after_request
def log_request_info(response):
    """Log request information after each request"""
    # Skip logging for static resources to avoid cluttering logs
    if not request.path.startswith('/static/'):
        # Log request details
        web_logger.info(
            f"Request: {request.method} {request.path} | "
            f"Status: {response.status_code} | "
            f"IP: {request.remote_addr} | "
            f"User-Agent: {request.user_agent}"
        )
    return response

# 添加對 Cloudflare 的支援
@app.after_request
def add_header(response):
    """添加必要的 headers 以支援 Cloudflare 代理"""
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'SAMEORIGIN'
    response.headers['X-XSS-Protection'] = '1; mode=block'
    response.headers['Server'] = 'Chat-Cafe-Bot'  # 隱藏實際伺服器類型
    
    # 檢查請求來源是否是 Cloudflare
    if request.headers.get('CF-Ray'):
        # 對於來自 Cloudflare 的請求，添加額外的 CORS 標頭
        if request.headers.get('Origin'):
            allowed_origin = request.headers.get('Origin')
            response.headers['Access-Control-Allow-Origin'] = allowed_origin
            response.headers['Access-Control-Allow-Methods'] = 'GET, POST, PUT, DELETE, OPTIONS'
            response.headers['Access-Control-Allow-Headers'] = 'Content-Type, Authorization'
            response.headers['Access-Control-Allow-Credentials'] = 'true'
    
    return response

# 添加機器人控制的API端點，連接到bot_status模組的實現
@app.route('/api/bot/start', methods=['POST'])
@discord_required
def api_start_bot():
    """API端點：啟動Discord機器人"""
    try:
        # 導入bot_status模組中的start_bot函數
        from web.routes.bot_status import start_bot
        return start_bot()
    except Exception as e:
        web_logger.error(f"啟動機器人時發生錯誤: {str(e)}")
        return jsonify({
            "status": "error",
            "message": f"啟動機器人時發生錯誤: {str(e)}"
        }), 500

@app.route('/api/bot/stop', methods=['POST'])
@discord_required
def api_stop_bot():
    # 保留入口但直接委派最新藍圖實作
    from web.routes.bot_status import stop_bot as _sb
    return _sb()

@app.route('/api/bot/restart', methods=['POST'])
@discord_required
def api_restart_bot():
    from web.routes.bot_status import restart_bot as _rb
    return _rb()

@app.route('/start-bot', methods=['POST'])
@discord_required
def start_bot_shortcut():
    """後向兼容的啟動機器人API"""
    return api_start_bot()

@app.route('/stop-bot', methods=['POST'])
@discord_required
def stop_bot_shortcut():
    """後向兼容的停止機器人API"""
    return api_stop_bot()

@app.route('/restart-bot', methods=['POST'])
@discord_required
def restart_bot_shortcut():
    """後向兼容的重啟機器人API"""
    return api_restart_bot()

## /api/server/stats 端點已移至 web.routes.api.server_stats，避免重複定義衝突

@app.route('/api/recent-activities')
def get_recent_activities():
    """返回最近的活動記錄供首頁顯示"""
    try:
        # 創建一些示例活動資料
        activities = []
        
        # 嘗試從 bot.log 讀取最近事件
        try:
            from log_utils import read_recent_logs
            recent_lines = read_recent_logs(40)
        except Exception:
            recent_lines = []
        if not recent_lines:
            log_file_path = os.path.join('Userfile', 'bot.log')
            if os.path.exists(log_file_path):
                try:
                    with open(log_file_path, 'r', encoding='utf-8', errors='replace') as f:
                        recent_lines = f.readlines()[-40:]
                except Exception:
                    recent_lines = []
        for line in recent_lines[-20:]:
            if "Command used:" in line or "命令使用:" in line:
                activities.append({
                    "type": "message",
                    "description": "使用者使用了命令",
                    "timestamp": line.split(" - ")[0] if " - " in line else datetime.now().isoformat()
                })
            elif "voice channel" in line.lower() or "語音頻道" in line:
                activities.append({
                    "type": "voice",
                    "description": "語音頻道活動",
                    "timestamp": line.split(" - ")[0] if " - " in line else datetime.now().isoformat()
                })
            elif "user joined" in line.lower() or "用戶加入" in line:
                activities.append({
                    "type": "member",
                    "description": "新使用者加入了伺服器",
                    "timestamp": line.split(" - ")[0] if " - " in line else datetime.now().isoformat()
                })
        
        # 如果沒有從日誌中找到活動，提供一些預設的活動
        if not activities:
            # 生成一些預設活動
            current_time = datetime.now()
            activities = [
                {
                    "type": "voice",
                    "description": "機器人連接到語音頻道",
                    "timestamp": (current_time - timedelta(minutes=5)).isoformat()
                },
                {
                    "type": "member",
                    "description": "機器人已準備就緒",
                    "timestamp": (current_time - timedelta(minutes=10)).isoformat()
                },
                {
                    "type": "admin",
                    "description": "系統更新完成",
                    "timestamp": (current_time - timedelta(hours=1)).isoformat()
                }
            ]
        
        # 排序活動（最新的先顯示）
        activities.sort(key=lambda x: x.get("timestamp", ""), reverse=True)
        
        return jsonify(activities[:10])  # 只返回最近的 10 個活動
    except Exception as e:
        web_logger.error(f"獲取最近活動時發生錯誤: {str(e)}")
        return jsonify([
            {
                "type": "admin",
                "description": "無法加載活動記錄",
                "timestamp": datetime.now().isoformat()
            }
        ])

@app.route('/api/bot/raw-log')
def get_bot_raw_log():
    """獲取原始機器人日誌，支援增量更新"""
    try:
        # 獲取請求中的位置參數（上次讀取的位置）
        position = request.args.get('position', type=int, default=0)
        
        # 讀取機器人日誌文件
        # 支援 Mongo 增量
        try:
            from log_utils import stream_incremental, is_mongo_enabled
            if is_mongo_enabled():
                result = stream_incremental(position)
                return jsonify(result)
        except Exception:
            pass
        # 回退檔案模式
        log_file_path = os.path.join('Userfile', 'bot.log')
        if not os.path.exists(log_file_path):
            return jsonify({'content': '日誌文件不存在', 'position': 0})
        file_size = os.path.getsize(log_file_path)
        if position > file_size:
            position = 0
        with open(log_file_path, 'r', encoding='utf-8', errors='replace') as f:
            if position > 0:
                f.seek(position)
            content = f.read()
        return jsonify({'content': content, 'position': file_size})
        
    except Exception as e:
        web_logger.error(f"獲取原始機器人日誌時發生錯誤: {str(e)}")
        return jsonify({
            'error': str(e),
            'content': f'獲取日誌時發生錯誤: {str(e)}',
            'position': 0
        }), 500

@app.route('/api/bot/download-log')
def download_bot_log():
    """下載完整的機器人日誌文件"""
    try:
        log_file_path = os.path.join('Userfile', 'bot.log')
        
        if not os.path.exists(log_file_path):
            return jsonify({
                'error': '日誌文件不存在'
            }), 404
        
        # 產生一個帶時間戳的檔案名稱
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f'bot_log_{timestamp}.log'
        
        # 返回文件供下載
        return send_file(
            log_file_path,
            as_attachment=True,
            download_name=filename,
            mimetype='text/plain'
        )
        
    except Exception as e:
        web_logger.error(f"下載機器人日誌時發生錯誤: {str(e)}")
        return jsonify({
            'error': str(e)
        }), 500

@app.route('/api/legacy/bot/cogs')
def list_cogs():
    """列出所有可用的 Cog 模組及其狀態"""
    try:
        from shared_config import bot, is_bot_ready
        
        # 搜尋可能的 Cog 檔案（不管機器人是否就緒）
        cog_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        available_cogs = []
        
        # 列印調試信息到日誌
        web_logger.info(f"正在獲取 Cog 模組列表，掃描目錄: {cog_path}")
        
        try:
            files = os.listdir(cog_path)
            web_logger.info(f"找到 {len(files)} 個檔案在目錄中")
            
            for file in files:
                if file.endswith('_cog.py') or file.endswith('_slash.py'):
                    cog_name = file[:-3]  # 去除 .py
                    module_name = cog_name  # 直接使用檔名作為模組名
                    
                    is_loaded = False
                    # 友善顯示：移除常見結尾並保留常見縮寫的大寫
                    base_name = cog_name
                    try:
                        base_name = re.sub(r'(_cog|_slash)$', '', base_name, flags=re.IGNORECASE)
                    except Exception:
                        pass
                    words = base_name.replace('_', ' ').split()
                    acronyms = { 'API','URL','ID','DB','UI','AWS','S3','HTTP','HTTPS','SQL','CSV' }
                    display_name = ' '.join(w.upper() if w.upper() in acronyms else (w.capitalize()) for w in words)
                    
                    # 如果機器人已就緒，檢查模組是否已加載
                    if is_bot_ready():
                        try:
                            # 獲取已加載的 Cog 列表
                            loaded_cogs = list(bot.cogs.keys())
                            loaded_cog_files = []
                            
                            # 獲取所有已加載 Cog 的檔案路徑
                            for name, cog in bot.cogs.items():
                                try:
                                    module = inspect.getmodule(cog)
                                    if module:
                                        filename = module.__name__
                                        loaded_cog_files.append(filename.replace('.', '_').lower())
                                except Exception as e:
                                    web_logger.error(f"檢查 cog {name} 時出錯: {e}")
                            
                            # 嘗試猜測對應的 cog 名稱（通常是首字母大寫）
                            possible_cog_names = [
                                cog_name.split('_')[0].capitalize() + "Cog",
                                ''.join(word.capitalize() for word in cog_name.split('_')),
                                cog_name.replace('_', '').capitalize(),
                            ]
                            
                            # 檢查是否已加載
                            cog_key = module_name.replace('.', '_').lower()
                            if any(loaded == cog_key for loaded in loaded_cog_files) or any(loaded == name for name in possible_cog_names for loaded in loaded_cogs):
                                is_loaded = True
                        except Exception as e:
                            web_logger.error(f"檢查 cog {cog_name} 載入狀態時出錯: {e}")
                    
                    available_cogs.append({
                        'name': module_name,
                        'short_name': display_name,
                        'loaded': is_loaded
                    })
                    web_logger.info(f"新增 Cog: {module_name} (loaded: {is_loaded})")
        except Exception as e:
            web_logger.error(f"列出文件時出錯: {e}")
            available_cogs = [
                {'name': '獲取模組列表失敗', 'short_name': '錯誤', 'loaded': False}
            ]
        
        # 確認伺服器狀態
        bot_ready = is_bot_ready()
        web_logger.info(f"Bot 狀態: {bot_ready}, 找到 {len(available_cogs)} 個 Cog 模組")
        
        return jsonify({
            'status': 'success',
            'message': None if bot_ready else '機器人未啟動，僅顯示可用模組',
            'bot_ready': bot_ready,
            'cogs': available_cogs
        })
        
    except Exception as e:
        web_logger.error(f"獲取 Cog 模組列表時發生錯誤: {e}")
        traceback.print_exc()
        return jsonify({
            'status': 'error',
            'message': str(e),
            'cogs': []
        })

@app.route('/api/legacy/bot/cogs/load', methods=['POST'])
def load_cog():
    """載入指定的 Cog 模組"""
    try:
        from shared_config import bot, is_bot_ready
        
        if not is_bot_ready():
            return jsonify({
                'status': 'error',
                'message': '機器人尚未啟動'
            }), 503
        
        data = request.json
        cog_name = data.get('name')
        
        if not cog_name:
            return jsonify({
                'status': 'error',
                'message': '未提供模組名稱'
            }), 400
        
        # 檢查是否已經加載
        if cog_name in bot.cogs:
            return jsonify({
                'status': 'success',
                'message': f'模組 {cog_name} 已經是加載狀態'
            })
        
        # 創建一個事件循環以執行異步操作
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        
        try:
            # 嘗試載入 Cog
            result = loop.run_until_complete(bot.load_extension(cog_name))
            return jsonify({
                'status': 'success',
                'message': f'成功載入模組 {cog_name}'
            })
        except Exception as e:
            return jsonify({
                'status': 'error',
                'message': f'載入模組時發生錯誤: {str(e)}'
            }), 500
        finally:
            loop.close()
            
    except Exception as e:
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500

@app.route('/api/legacy/bot/cogs/unload', methods=['POST'])
def unload_cog():
    """卸載指定的 Cog 模組"""
    try:
        from shared_config import bot, is_bot_ready
        
        if not is_bot_ready():
            return jsonify({
                'status': 'error',
                'message': '機器人尚未啟動'
            }), 503
        
        data = request.json
        cog_name = data.get('name')
        
        if not cog_name:
            return jsonify({
                'status': 'error',
                'message': '未提供模組名稱'
            }), 400
        
        # 檢查是否已經加載
        if cog_name not in bot.extensions:
            return jsonify({
                'status': 'error',
                'message': f'模組 {cog_name} 未加載'
            }), 400
        
        # 創建一個事件循環以執行異步操作
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        
        try:
            # 嘗試卸載 Cog
            result = loop.run_until_complete(bot.unload_extension(cog_name))
            return jsonify({
                'status': 'success',
                'message': f'成功卸載模組 {cog_name}'
            })
        except Exception as e:
            return jsonify({
                'status': 'error',
                'message': f'卸載模組時發生錯誤: {str(e)}'
            }), 500
        finally:
            loop.close()
            
    except Exception as e:
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500

@app.route('/api/legacy/bot/cogs/reload', methods=['POST'])
def reload_cog():
    """重新載入指定的 Cog 模組"""
    try:
        from shared_config import bot, is_bot_ready
        
        if not is_bot_ready():
            return jsonify({
                'status': 'error',
                'message': '機器人尚未啟動'
            }), 503
        
        data = request.json
        cog_name = data.get('name')
        
        if not cog_name:
            return jsonify({
                'status': 'error',
                'message': '未提供模組名稱'
            }), 400
        
        # 創建一個事件循環以執行異步操作
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        
        try:
            # 嘗試重新載入 Cog
            result = loop.run_until_complete(bot.reload_extension(cog_name))
            return jsonify({
                'status': 'success',
                'message': f'成功重新載入模組 {cog_name}'
            })
        except Exception as e:
            return jsonify({
                'status': 'error',
                'message': f'重新載入模組時發生錯誤: {str(e)}'
            }), 500
        finally:
            loop.close()
            
    except Exception as e:
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500

@app.route('/api/legacy/bot/cogs/reload_all', methods=['POST'])
def reload_all_cogs():
    """重新載入所有 Cog 模組"""
    try:
        from shared_config import bot, is_bot_ready
        
        if not is_bot_ready():
            return jsonify({
                'status': 'error',
                'message': '機器人尚未啟動'
            }), 503
        
        # 取得所有已載入的擴展
        extensions = list(bot.extensions.keys())
        
        # 創建一個事件循環以執行異步操作
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        
        success_count = 0
        failed_cogs = []
        
        try:
            for extension in extensions:
                try:
                    # 嘗試重新載入擴展
                    loop.run_until_complete(bot.reload_extension(extension))
                    success_count += 1
                except Exception as e:
                    failed_cogs.append({
                        'name': extension,
                        'error': str(e)
                    })
            
            if failed_cogs:
                return jsonify({
                    'status': 'partial_success',
                    'message': f'已成功重新載入 {success_count} 個模組，{len(failed_cogs)} 個模組失敗。',
                    'failed_cogs': failed_cogs
                })
            else:
                return jsonify({
                    'status': 'success',
                    'message': f'已成功重新載入所有 {success_count} 個模組。'
                })
        finally:
            loop.close()
            
    except Exception as e:
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500

@app.route('/api/bot/start', methods=['POST'])
def start_bot():
    """啟動 Discord Bot"""
    try:
        from shared_config import is_bot_ready
        
        # 檢查機器人是否已在運行
        if is_bot_ready():
            return jsonify({
                'status': 'success',
                'message': '機器人已經在運行中'
            })
        
        # 獲取當前腳本的路徑
        script_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        bot_script = os.path.join(script_dir, 'run.py')
        
        # 使用 subprocess 啟動機器人
        subprocess.Popen([sys.executable, bot_script], 
                          stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE,
                          text=True,
                          cwd=script_dir)
        
        return jsonify({
            'status': 'success',
            'message': '機器人啟動指令已發送'
        })
        
    except Exception as e:
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


## /api/bot/status 由 bot_status 藍圖提供，這裡移除重複路由以避免混淆

def run_flask():
    try:
        app.run(debug=False, use_reloader=False, port=5000)
    except Exception as e:
        print(f"Error starting Flask: {e}")

def start_bot_thread():
    """在新線程中以子進程啟動 bot/bot.py"""
    try:
        import sys
        import subprocess
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        bot_script_path = os.path.join(project_root, 'bot', 'bot.py')
        if not os.path.exists(bot_script_path):
            web_logger.error(f"找不到機器人啟動腳本: {bot_script_path}")
            return
        web_logger.info(f"Starting Discord bot using: {bot_script_path}")
        env = os.environ.copy()
        env['PYTHONUNBUFFERED'] = '1'
        process = subprocess.Popen(
            [sys.executable, bot_script_path],
            env=env,
            cwd=project_root,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            universal_newlines=True
        )
        web_logger.info(f"Discord bot process started with PID: {process.pid}")
        try:
            for line in iter(process.stdout.readline, ''):
                if line:
                    web_logger.info(f"[BOT] {line.strip()}")
        except Exception as e:
            web_logger.error(f"Error reading bot output: {str(e)}")
        return_code = process.wait()
        web_logger.info(f"Discord bot process ended with return code: {return_code}")
    except Exception as e:
        error_traceback = traceback.format_exc()
        web_logger.error(f"Failed to start bot thread: {str(e)}\n{error_traceback}")
        try:
            set_cache('bot_status', {
                'status': 'error',
                'timestamp': datetime.now().isoformat(),
                'error': str(e),
                'message': '機器人啟動失敗'
            }, ttl_seconds=3600)
        except Exception:
            pass

# 更新 run_app 函數以支援 Cloudflare
def run_app():
    """運行 Flask 應用和 Discord 機器人"""
    global app
    
    # 檢查是否在 Railway 環境中（通過環境變數判斷）
    is_railway = os.environ.get('RAILWAY_ENVIRONMENT') is not None or os.environ.get('RAILWAY_PROJECT_ID') is not None
    
    # 更新共享配置中的狀態
    import shared_config as sc  # 在函數內重新導入模組
    
    # 使用 Mongo 快取初始化機器人狀態
    if is_railway:
        web_logger.info("檢測到 Railway 環境，正在自動啟動 Discord 機器人...")
        sc.bot_status = "starting"
        try:
            set_cache('bot_status', {'status': 'starting', 'timestamp': datetime.now().isoformat(), 'message': 'Railway 環境自動啟動機器人'}, ttl_seconds=3600)
        except Exception:
            pass
        bot_thread = threading.Thread(target=start_bot_thread, daemon=True)
        bot_thread.start()
        web_logger.info("Discord 機器人線程已啟動")
        time.sleep(2)
    else:
        # 本地環境：可透過 AUTO_START_BOT=1 啟用自動啟動
        auto_start = str(os.environ.get('AUTO_START_BOT', '')).strip().lower() in ('1', 'true', 'yes', 'y')
        if auto_start:
            web_logger.info("偵測到 AUTO_START_BOT，正在本地自動啟動 Discord 機器人...")
            sc.bot_status = "starting"
            try:
                set_cache('bot_status', {'status': 'starting', 'timestamp': datetime.now().isoformat(), 'message': '本地自動啟動機器人 (AUTO_START_BOT)'}, ttl_seconds=3600)
            except Exception:
                pass
            bot_thread = threading.Thread(target=start_bot_thread, daemon=True)
            bot_thread.start()
            web_logger.info("Discord 機器人線程已啟動（本地）")
            time.sleep(2)
        else:
            sc.bot_status = "not_started"
            try:
                set_cache('bot_status', {'status': 'not_started', 'timestamp': datetime.now().isoformat(), 'message': '機器人尚未啟動，等待手動啟動'}, ttl_seconds=3600)
            except Exception:
                pass
    
    # 啟動 Flask 應用
    try:
        web_logger.info("Starting Flask web application")
        if is_railway:
            web_logger.info("Running in Railway environment")
        
        # 獲取環境變數中的端口 (Railway 使用)
        port = int(os.environ.get('PORT', 5000))
        
        # 使用 0.0.0.0 以允許外部連接，這對於 Railway 是必要的
        app.run(host='0.0.0.0', debug=False, use_reloader=False, port=port, threaded=True)
    except Exception as e:
        error_traceback = traceback.format_exc()
        web_logger.error(f"Failed to start Flask app: {str(e)}\n{error_traceback}")
        print(f"Error starting Flask: {e}")

def check_bot_status():
    """檢查 bot 狀態並返回相關信息"""
    bot_status = {
        'is_running': False,
        'is_ready': False,
        'uptime': None,
        'latency': None,
        'guilds_count': 0,
        'memory_usage': None
    }
    
    # 先讀取 Mongo 快取中的 bot_status（已移除 bot_status.json）
    try:
        cache_status = get_cache('bot_status') or {}
        status_value = cache_status.get('status')
        if status_value:
            if status_value == 'not_started':
                bot_status['is_running'] = False
                bot_status['is_ready'] = False
                bot_status['status_message'] = '機器人尚未啟動'
                return bot_status
            elif status_value in ['starting', 'connecting']:
                bot_status['is_running'] = True
                bot_status['is_ready'] = False
                bot_status['status_message'] = '機器人正在啟動中'
                bot_status['timestamp'] = cache_status.get('timestamp')
                return bot_status
            elif status_value in ['shutdown', 'error']:
                bot_status['is_running'] = False
                bot_status['is_ready'] = False
                bot_status['status_message'] = '機器人已關閉' if status_value == 'shutdown' else '機器人發生錯誤'
                bot_status['timestamp'] = cache_status.get('timestamp')
                if status_value == 'error' and cache_status.get('error'):
                    bot_status['error'] = cache_status.get('error')
                return bot_status
    except Exception:
        pass
    
    try:
        # 從 shared_config 獲取 bot 實例
        from shared_config import bot as shared_bot, bot_status as status_var
        local_bot = get_bot()  # 從本地函數獲取
        
        # 選擇可用的 bot 實例
        bot_instance = shared_bot if shared_bot else local_bot
        
        # 檢查 shared_config 中的狀態變數
        if status_var == "not_started":
            bot_status['is_running'] = False
            bot_status['is_ready'] = False
            bot_status['status_message'] = '機器人尚未啟動'
            return bot_status
        elif status_var in ["initializing", "connecting"]:
            bot_status['is_running'] = True
            bot_status['is_ready'] = False
            bot_status['status_message'] = '機器人正在啟動中'
            return bot_status
        elif status_var == "disconnected" or status_var == "error":
            bot_status['is_running'] = False
            bot_status['is_ready'] = False
            bot_status['status_message'] = '機器人已斷開連接' if status_var == "disconnected" else '機器人發生錯誤'
            return bot_status
        
        if bot_instance:
            bot_status['is_running'] = True
            
            # 嘗試更精確地檢查 bot 是否已準備好
            try:
                # 添加額外的安全檢查
                if not hasattr(bot_instance, 'is_ready') or not callable(getattr(bot_instance, 'is_ready', None)):
                    bot_status['is_ready'] = hasattr(bot_instance, 'user') and (bot_instance.user is not None)
                else:
                    # 檢查 bot.guilds 是否存在並且有內容（避免對集合做布林運算）
                    has_guilds = False
                    try:
                        if hasattr(bot_instance, 'guilds'):
                            guilds_attr = bot_instance.guilds
                            has_guilds = (guilds_attr is not None) and (len(guilds_attr) > 0)
                    except Exception:
                        # 若屬性非標準可長度集合，放寬為僅以 is_ready 判定
                        has_guilds = True
                    bot_status['is_ready'] = bool(bot_instance.is_ready()) and bool(has_guilds)
            except Exception:
                # 如果無法調用 is_ready()，使用備用方法
                bot_status['is_ready'] = hasattr(bot_instance, 'user') and (bot_instance.user is not None)
            
            # 如果 bot 已準備好，獲取更多信息
            if bot_status['is_ready']:
                # 設置狀態消息
                bot_status['status_message'] = '機器人已連接並正常運行'
                
                # 獲取啟動時間
                if hasattr(bot_instance, 'start_time'):
                    uptime = datetime.now() - bot_instance.start_time
                    # 格式化為更友好的格式
                    days, seconds = uptime.days, uptime.seconds
                    hours = seconds // 3600
                    minutes = (seconds % 3600) // 60
                    seconds = seconds % 60
                    bot_status['uptime'] = f"{days}天 {hours}小時 {minutes}分 {seconds}秒"
                else:
                    bot_status['uptime'] = "未知"
                
                # 獲取延遲
                try:
                    bot_status['latency'] = f"{round(bot_instance.latency * 1000)}ms"
                except Exception:
                    bot_status['latency'] = "未知"
                
                # 獲取服務器數量
                try:
                    if hasattr(bot_instance, 'guilds'):
                        bot_status['guilds_count'] = len(bot_instance.guilds) if bot_instance.guilds is not None else 0
                    else:
                        bot_status['guilds_count'] = 0
                except Exception:
                    bot_status['guilds_count'] = 0
                
                # 獲取內存使用情況
                try:
                    process = psutil.Process(os.getpid())
                    memory_info = process.memory_info()
                    bot_status['memory_usage'] = f"{memory_info.rss / (1024 * 1024):.2f} MB"
                except Exception:
                    bot_status['memory_usage'] = "未知"
                
                # 添加 Discord 用戶名
                try:
                    if bot_instance.user:
                        # Discord已經移除了discriminator系統，改用全域用戶名
                        bot_status['username'] = bot_instance.user.name
                        if hasattr(bot_instance.user, 'global_name') and bot_instance.user.global_name:
                            bot_status['display_name'] = bot_instance.user.global_name
                except Exception:
                    bot_status['username'] = "未知"
                    bot_status['display_name'] = "未知"
            else:
                bot_status['status_message'] = '機器人正在連接中'
    except Exception as e:
        web_logger.error(f"Error checking bot status: {str(e)}")
        bot_status['status_message'] = f'檢查機器人狀態時發生錯誤: {str(e)}'
    
    return bot_status

# 添加健康檢查端點
@app.route('/api/health')
def health_check():
    """健康檢查端點，返回應用和 bot 的狀態"""
    try:
        status = {
            'app_status': 'running',
            'timestamp': datetime.now().isoformat(),
            'bot_status': check_bot_status()
        }
        return jsonify(status), 200
    except Exception as e:
        return jsonify({'app_status': 'error', 'error': str(e)}), 500

# Add custom context processor to make bot status available to all templates
@app.context_processor
def inject_bot_status():
    """Make bot status available to all templates"""
    return {
        'bot_status': check_bot_status()
    }

# Add global route for checking if bot is ready
@app.route('/api/bot-status')
def get_bot_status():
    """API endpoint to check bot status"""
    status = check_bot_status()
    if status['is_ready']:
        return jsonify(status), 200
    else:
        return jsonify({
            'error': 'Bot is not ready',
            'status': status
        }), 503  # Service Unavailable

# 添加重定向路由，將 /callback 重定向到 /auth/callback
@app.route('/callback')
def oauth_callback_redirect():
    """重定向從 /callback 到 /auth/callback"""
    # 保留所有查詢參數
    query_string = request.query_string.decode('utf-8')
    if query_string:
        redirect_url = f"/auth/callback?{query_string}"
    else:
        redirect_url = "/auth/callback"
    
    web_logger.info(f"正在重定向 OAuth2 回調: {request.url} -> {redirect_url}")
    return redirect(redirect_url)

# 主程序入口點
if __name__ == '__main__':
    # 改為確保 MongoDB 索引存在
    try:
        from web.db_mongo import get_note_db
        get_note_db()  # 觸發 ensure_indexes
        web_logger.info("MongoDB 索引已確認/建立")
    except Exception as e:
        web_logger.error(f"初始化 MongoDB 失敗: {e}")
    run_app()


