from flask import Blueprint, redirect, request, session, url_for, render_template, flash, jsonify
from functools import wraps
import os
import sys
import requests
import json
from urllib.parse import urlencode
import traceback
from datetime import datetime
import hashlib
import secrets  # 用於產生 OAuth state
import re
from typing import Optional

try:
    from zoneinfo import ZoneInfo  # Python 3.9+
except Exception:  # pragma: no cover
    ZoneInfo = None  # type: ignore

# 強制使用 Mongo 驗證；若匯入失敗則拋出錯誤（不再回退 SQLite）
USE_MONGO_AUTH = True
try:
    from web.db_mongo import (
        verify_user_password,
        upsert_user_account,
        update_user_discord_link,
        get_user_by_discord_id,
        get_user_by_account,
        users_col,
        upsert_user_token
    )
except Exception as _mongo_import_err:  # pragma: no cover
    raise RuntimeError(f"Mongo 模組匯入失敗，無法進行認證: {_mongo_import_err}")

# Add parent directory to path to import bot-related modules
current_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(os.path.dirname(current_dir))
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)

# Import shared components
from shared_config import get_config
from config import Config

# Create authentication blueprint
bp = Blueprint('auth', __name__, url_prefix='/auth')

# Discord OAuth2 settings
# 直接使用配置實例而非獲取方法，避免不一致
config = Config()
CLIENT_ID = config.DISCORD_CLIENT_ID
CLIENT_SECRET = config.DISCORD_CLIENT_SECRET

# Validate Discord OAuth configuration
if not CLIENT_ID or CLIENT_ID == 'test_client_id':
    print("警告: DISCORD_CLIENT_ID 未設置或使用測試值，Discord OAuth 將無法正常運作")
if not CLIENT_SECRET or CLIENT_SECRET == 'test_client_secret':
    print("警告: DISCORD_CLIENT_SECRET 未設置或使用測試值，Discord OAuth 將無法正常運作")

# 確保獲取的REDIRECT_URI不含分號
REDIRECT_URI = config.DISCORD_REDIRECT_URI.rstrip(';')

# 擴展 OAuth 授權範圍，包含獲取伺服器資訊所需的範圍
# 若需要再增加（例如 connections / bot / applications.commands.permissions.update 等）
# 可在環境或 Config 中加入 DISCORD_EXTRA_SCOPES="connections bot" 之類字串
base_scopes = ['identify', 'email', 'guilds', 'guilds.members.read']
extra_scopes_raw = getattr(config, 'DISCORD_EXTRA_SCOPES', os.getenv('DISCORD_EXTRA_SCOPES', ''))
if extra_scopes_raw:
    for s in extra_scopes_raw.split():
        if s and s not in base_scopes:
            base_scopes.append(s)
OAUTH_SCOPE = ' '.join(base_scopes)

# Discord Server Insights 的特殊 OAuth 範圍
# 原範圍太廣泛可能導致400錯誤，將其分割以更精確控制
SERVER_INSIGHTS_OAUTH_SCOPE = 'identify guilds guilds.members.read bot'

DISCORD_API_BASE = 'https://discord.com/api'
OAUTH_URL = f'{DISCORD_API_BASE}/oauth2/authorize'
TOKEN_URL = f'{DISCORD_API_BASE}/oauth2/token'
USER_URL = f'{DISCORD_API_BASE}/users/@me'
GUILDS_URL = f'{DISCORD_API_BASE}/users/@me/guilds'

# ================= 登入通知 (Discord DM) 輔助 =================
def _tz_now_tw() -> datetime:
    if ZoneInfo:
        try:
            return datetime.now(ZoneInfo('Asia/Taipei'))
        except Exception:
            pass
    # 回退 +8 手動偏移（不考慮 DST）
    return datetime.utcnow() + __import__('datetime').timedelta(hours=8)

def _extract_client_ip() -> str:
    # 優先 X-Forwarded-For 第一個 IP
    xff = request.headers.get('X-Forwarded-For') or request.headers.get('X-Real-IP')
    if xff:
        return xff.split(',')[0].strip()
    return request.remote_addr or 'unknown'

def _summarize_user_agent(ua: Optional[str]) -> str:
    if not ua:
        return 'Unknown Device'
    ua = ua[:250]
    # 簡易解析 (避免引入外部套件) – 只抓幾個常見關鍵字
    platform = 'UnknownOS'
    if 'Windows' in ua: platform = 'Windows'
    elif 'Mac OS X' in ua or 'Macintosh' in ua: platform = 'macOS'
    elif 'Linux' in ua: platform = 'Linux'
    elif 'Android' in ua: platform = 'Android'
    elif 'iPhone' in ua or 'iOS' in ua: platform = 'iOS'
    browser = 'Browser'
    # 順序避免 Chrome 早於 Edge / Brave 被判定
    if 'Edg/' in ua: browser = 'Edge'
    elif 'OPR/' in ua or 'Opera' in ua: browser = 'Opera'
    elif 'Brave' in ua: browser = 'Brave'
    elif 'Chrome/' in ua: browser = 'Chrome'
    elif 'Safari/' in ua and 'Chrome/' not in ua: browser = 'Safari'
    elif 'Firefox/' in ua: browser = 'Firefox'
    elif 'MSIE' in ua or 'Trident/' in ua: browser = 'IE'
    return f"{browser} on {platform}"

def _should_send_login_dm(user_doc: dict) -> bool:
    try:
        prefs = user_doc.get('notifications') or {}
        if getattr(Config, 'ALWAYS_DM_IGNORE_PREFS', False):
            return True
        if not prefs.get('dm_enabled', True):
            return False
        # 新增細項: login_alerts 控制登入通知
        return prefs.get('login_alerts', True)
    except Exception:
        return True

def _enqueue_login_dm(user_doc: dict, account: str):
    try:
        discord_id = (user_doc.get('discord') or {}).get('id')
        if not discord_id:
            return
        if not _should_send_login_dm(user_doc):
            return
        ip = _extract_client_ip()
        ua_raw = request.headers.get('User-Agent', '')
        device = _summarize_user_agent(ua_raw)
        ts_tw = _tz_now_tw().strftime('%Y-%m-%d %H:%M:%S')
        msg = (
            f"你在 {ts_tw} (台灣時間) 從 {device} (IP: {ip}) 登入咖啡廳服務生帳號 {account}\n"
            f"若非本人操作請立即重設密碼：https://dashboard.coffeeshoptw.com/forgot_password\n"
            f"別擔心，因為你已綁定 Discord 帳號，此通知僅供安全提示。"
        )
        # 入列
        try:
            from web.routes.settings_advanced import enqueue_notify  # 延遲匯入避免循環
            enqueue_notify(str(discord_id), msg, category='login', test=False)
        except Exception as e:
            from flask import current_app
            current_app.logger.warning(f"[LOGIN_DM] enqueue 失敗: {e}")
        # 更新 last_login 資訊
        try:
            col = users_col()
            if col is not None and account:
                col.update_one({'account': account}, {'$set': {
                    'last_login_at': datetime.utcnow().isoformat(),
                    'last_login_ip': ip,
                    'last_login_user_agent': ua_raw
                }})
        except Exception:
            pass
    except Exception:
        pass

def get_oauth_url():
    """產生 Discord OAuth URL，附帶 CSRF 防護 state"""
    # 產生並保存 state
    state = secrets.token_urlsafe(16)
    session['oauth_state'] = state
    params = {
        'client_id': CLIENT_ID,
        'redirect_uri': REDIRECT_URI,
        'response_type': 'code',
        'scope': OAUTH_SCOPE,
        'state': state,
        'integration_type': '0'
    }
    encoded_params = urlencode(params)
    return f"{OAUTH_URL}?{encoded_params}"

def get_server_insights_oauth_url():
    """生成用於 Server Insights 的 Discord OAuth URL (特殊 state 標記)"""
    # 使用固定識別字，仍可附加一次性 token 以防重放
    base_state = 'insights_auth'
    rand_tail = secrets.token_urlsafe(8)
    full_state = f"{base_state}:{rand_tail}"
    session['insights_oauth_state'] = full_state
    params = {
        'client_id': CLIENT_ID,
        'redirect_uri': REDIRECT_URI,
        'response_type': 'code',
        'scope': SERVER_INSIGHTS_OAUTH_SCOPE,
        'state': full_state,
        'integration_type': '0'
    }
    encoded_params = urlencode(params)
    return f"{OAUTH_URL}?{encoded_params}"

@bp.route('/login', methods=['GET'])
def login():
    """Show login page or redirect to Discord OAuth"""
    message = request.args.get('message')
    error = request.args.get('error')
    discord_oauth_url = get_oauth_url()
    return render_template('login.html', discord_oauth_url=discord_oauth_url, message=message, error=error)

@bp.route('/password_login', methods=['POST'])
def password_login():
    """帳號密碼登入（Mongo 專用）"""
    username = request.form.get('username')
    password = request.form.get('password')
    remember = request.form.get('remember') == 'on'

    from flask import current_app
    logger = current_app.logger
    logger.info(f"[AUTH] 密碼登入請求 username={username}")

    if not username or not password:
        return redirect(url_for('auth.login', error='請輸入帳號和密碼'))

    try:
        hashed_password = hash_password(password)
        doc = verify_user_password(username, hashed_password)
        if not doc:
            logger.warning(f"[AUTH] 登入失敗（帳號或密碼錯誤） username={username}")
            return redirect(url_for('auth.login', error='帳號或密碼錯誤'))
        # 阻擋已刪除/封禁
        if doc.get('deleted'):
            return redirect(url_for('auth.login', error='此帳號已被刪除或停用'))
        if doc.get('banned'):
            return redirect(url_for('auth.login', error='此帳號已被封鎖'))
        # 黑名單（利用 Mongo 黑名單集合）
        try:
            from web.db_mongo import is_blacklisted
            if is_blacklisted(account=username):
                return redirect(url_for('auth.login', error='此帳號在黑名單中'))
        except Exception:
            pass

        # 建立 session：若需要 2FA，僅存 pending_*（不建立正式 user_id）
        session.clear()
        session.permanent = remember
        account_name = doc.get('account')

        requires_twofa = False  # 初始假設不需 2FA

        if doc.get('email'):
            session['email'] = doc.get('email')

        discord_info = doc.get('discord') or {}
        if discord_info.get('id'):
            session['discord_id'] = discord_info.get('id')
            session['discord_username'] = discord_info.get('username')
            session['discord_global_name'] = discord_info.get('global_name')
            if discord_info.get('avatar'):
                if discord_info.get('avatar').startswith('a_'):
                    session['avatar_url'] = f"https://cdn.discordapp.com/avatars/{discord_info.get('id')}/{discord_info.get('avatar')}.gif"
                else:
                    session['avatar_url'] = f"https://cdn.discordapp.com/avatars/{discord_info.get('id')}/{discord_info.get('avatar')}.png"
            elif discord_info.get('avatar_url'):
                session['avatar_url'] = discord_info.get('avatar_url')

        # 管理員判斷（僅在完成登入後才真正授予）
        from config import Config
        ADMIN_USER_IDS = getattr(Config, 'ADMIN_USER_IDS', [])
        pending_is_admin = bool(doc.get('is_admin')) or \
            (discord_info.get('id') and str(discord_info.get('id')) in ADMIN_USER_IDS) or \
            (account_name and str(account_name) in ADMIN_USER_IDS)
        logger.info(f"[AUTH] 密碼登入初步驗證通過 account={account_name} admin_candidate={pending_is_admin}")

        # 檢查是否需要 2FA
        try:
            twofa_info = doc.get('twofa', {})
            if twofa_info.get('secret') or twofa_info.get('secret_enc'):
                requires_twofa = True
        except Exception:
            requires_twofa = False

        if requires_twofa:
            # 直接建立基本 user_id 但標記尚未通過 2FA，前端以覆蓋卡片顯示驗證，不再跳轉頁面
            session['user_id'] = account_name
            session['username'] = account_name
            session['account'] = account_name
            session['is_admin'] = pending_is_admin
            session['requires_2fa'] = True
            session['2fa_passed'] = False
            session['logged_in'] = False
            # AJAX / fetch 登入流程：若為 XMLHttpRequest 則回傳 JSON 讓前端顯示覆蓋卡片
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest' or 'fetch' in (request.headers.get('User-Agent') or '').lower():
                return jsonify({'twofa_required': True, 'message': '需要 2FA 驗證', 'username': account_name})
            # 傳統回退：仍可跳轉 2FA 頁（保留相容性）
            return redirect(url_for('twofa.twofa_center', login=1))
        else:
            session['user_id'] = account_name
            session['username'] = account_name
            session['account'] = account_name
            session['is_admin'] = pending_is_admin
            session['2fa_passed'] = True
            session['requires_2fa'] = False
            session['logged_in'] = True
            # 觸發登入 DM 通知
            try:
                _enqueue_login_dm(doc, account_name)
            except Exception:
                pass
            next_url = session.pop('next', None)
            # AJAX 支援
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest' or 'fetch' in (request.headers.get('User-Agent') or '').lower():
                return jsonify({'login_success': True, 'redirect': next_url or url_for('index'), 'username': account_name})
            if next_url:
                return redirect(next_url)
            try:
                return redirect(url_for('index'))
            except Exception:
                return redirect(url_for('auth.login', message=f'登入成功！歡迎，{account_name}'))
    except Exception as e:  # pragma: no cover
        tb = traceback.format_exc()
        logger.error(f"[AUTH] 密碼登入錯誤: {e}\n{tb}")
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest' or 'fetch' in (request.headers.get('User-Agent') or '').lower():
            return jsonify({'error': f'登入時發生錯誤: {e}' }), 500
        return redirect(url_for('auth.login', error=f'登入時發生錯誤: {e}'))

@bp.route('/callback')
@bp.route('/discord/callback')  # 保持向後相容
def discord_callback():
    """Discord OAuth 回調處理 - 統一版本"""
    error = request.args.get('error')
    code = request.args.get('code')
    state = request.args.get('state')

    # 檢查是否為伺服器洞察授權回調（支援含隨機尾碼）
    is_insights_auth = False
    if state and state.startswith('insights_auth'):
        saved_insights_state = session.get('insights_oauth_state')
        # 基本比對前綴 + 完整值一致
        if saved_insights_state and state == saved_insights_state:
            is_insights_auth = True
        else:
            # 失敗時仍標示為 insights flow 方便分流錯誤顯示
            is_insights_auth = True
            from flask import current_app
            current_app.logger.warning(f"[AUTH] Insights state 不匹配 received={state} saved={saved_insights_state}")

    # 普通登入 flow 的 state 驗證
    if state and not is_insights_auth:
        expected_state = session.get('oauth_state')
        if not expected_state or state != expected_state:
            # 立即清除以防重放
            session.pop('oauth_state', None)
            err_msg = 'OAuth state 驗證失敗，請重新登入'
            return redirect(url_for('auth.login', error=err_msg))
        # 驗證成功後移除 state（單次使用）
        session.pop('oauth_state', None)
    elif not state:
        # 沒有 state 仍允許，但記錄（可能是舊連結或瀏覽器快取）
        try:
            from flask import current_app
            current_app.logger.warning('[AUTH] 回調缺少 state 參數 (可能是舊流程)')
        except Exception:
            pass
    
    # 使用與原 callback 函數相同的核心處理邏輯，但對是否為洞察授權作區分
    try:
        from flask import current_app
        logger = current_app.logger
        
        # Validate OAuth configuration before proceeding
        if not CLIENT_ID or CLIENT_ID == 'test_client_id':
            error_msg = 'Discord OAuth 設定錯誤：CLIENT_ID 未正確設置'
            logger.error(error_msg)
            if is_insights_auth:
                return redirect(url_for('auth.discord_insights_auth', error=error_msg))
            else:
                return redirect(url_for('auth.login', error=error_msg))
                
        if not CLIENT_SECRET or CLIENT_SECRET == 'test_client_secret':
            error_msg = 'Discord OAuth 設定錯誤：CLIENT_SECRET 未正確設置'
            logger.error(error_msg)
            if is_insights_auth:
                return redirect(url_for('auth.discord_insights_auth', error=error_msg))
            else:
                return redirect(url_for('auth.login', error=error_msg))
        
        # 記錄詳細的授權資訊以便調試
        logger.info(f"處理授權回調: is_insights_auth={is_insights_auth}, code={code[:5]}...")
        
        # 獲取用於此請求的重定向 URI - 確保沒有尾部分號
        redirect_uri = REDIRECT_URI.rstrip(';')
        
        # Exchange code for token
        token_data = {
            'client_id': CLIENT_ID,
            'client_secret': CLIENT_SECRET,
            'grant_type': 'authorization_code',
            'code': code,
            'redirect_uri': redirect_uri,
            'scope': 'identify guilds bot' if is_insights_auth else OAUTH_SCOPE
        }
        
        logger.info(f"嘗試獲取 token，參數: {token_data}")
        headers = {
            'Content-Type': 'application/x-www-form-urlencoded',
            'Accept': 'application/json'
        }
        
        # 記錄 POST 請求詳情
        logger.info(f"發送 POST 請求到 {TOKEN_URL}")
        response = requests.post(TOKEN_URL, data=token_data, headers=headers, timeout=20)
        
        # 记录响应状态和内容（注意不要记录完整令牌）
        if response.status_code != 200:
            logger.error(f"Token 請求失敗: 狀態碼={response.status_code}, 回應={response.text}")
            error_msg = f'Discord 授權失敗。錯誤: {response.status_code}'
            
            if is_insights_auth:
                return redirect(url_for('auth.discord_insights_auth', error=error_msg))
            else:
                return redirect(url_for('auth.login', error=error_msg))
        else:
            logger.info("Token 請求成功，狀態碼 200")
        
        # 嘗試解析 JSON 回應，並添加錯誤處理
        try:
            token_json = response.json()
            logger.info(f"成功解析 token 響應 (不顯示完整令牌)")
        except Exception as json_error:
            logger.error(f"解析 token 響應失敗: {str(json_error)}, 內容: {response.text}")
            error_msg = 'Discord 回應格式異常'
            
            if is_insights_auth:
                return redirect(url_for('auth.discord_insights_auth', error=error_msg))
            else:
                return redirect(url_for('auth.login', error=error_msg))
            
        access_token = token_json.get('access_token')
        if not access_token:
            logger.error(f"Token 響應中缺少 access_token: {token_json}")
            error_msg = 'Discord 未提供有效令牌'
            
            if is_insights_auth:
                return redirect(url_for('auth.discord_insights_auth', error=error_msg))
            else:
                return redirect(url_for('auth.login', error=error_msg))
        
        # 設置 API 請求的標頭
        api_headers = {
            'Authorization': f'Bearer {access_token}',
            'Content-Type': 'application/json',
            'Accept': 'application/json'
        }
        
        # 獲取用戶基本資訊
        try:
            user_response = requests.get(USER_URL, headers=api_headers, timeout=10)
            
            if user_response.status_code != 200:
                logger.error(f"獲取用戶信息失敗: 狀態碼={user_response.status_code}, 回應={user_response.text}")
                error_msg = f'無法獲取 Discord 用戶資訊。請稍後再試。'
                
                if is_insights_auth:
                    return redirect(url_for('auth.discord_insights_auth', error=error_msg))
                else:
                    return redirect(url_for('auth.login', error=error_msg))
            
            user_info = user_response.json()
            if not user_info.get('id'):
                logger.error(f"用戶信息響應缺少必要字段: {user_info}")
                error_msg = '收到的 Discord 用戶資訊不完整'
                
                if is_insights_auth:
                    return redirect(url_for('auth.discord_insights_auth', error=error_msg))
                else:
                    return redirect(url_for('auth.login', error=error_msg))
        except Exception as user_info_error:
            logger.error(f"獲取用戶信息過程中出錯: {str(user_info_error)}")
            error_msg = '連接 Discord 時發生網絡錯誤'
            
            if is_insights_auth:
                return redirect(url_for('auth.discord_insights_auth', error=error_msg))
            else:
                return redirect(url_for('auth.login', error=error_msg))
        
        # 檢查令牌與當前登入的用戶是否匹配
        discord_id = user_info.get('id')
        # 只有當這是洞察授權請求時才進行檢查
        if is_insights_auth and session.get('discord_id') and session.get('discord_id') != discord_id:
            error_msg = '授權的 Discord 帳號與目前登入的帳號不符，請使用相同的 Discord 帳號'
            return redirect(url_for('auth.discord_insights_auth', error=error_msg))

        # 如果是普通登入流程，處理 Discord 登入 / 綁定（Mongo 版）
        if not is_insights_auth:
            discord_id = str(user_info['id'])
            existing_doc = get_user_by_discord_id(discord_id)

            # 若使用者已登入本地帳號並發起 connect 流程，進行綁定
            if 'user_id' in session and not existing_doc:
                base_acc = session.get('user_id')
                try:
                    avatar_url = None
                    if user_info.get('avatar'):
                        if user_info.get('avatar').startswith('a_'):
                            avatar_url = f"https://cdn.discordapp.com/avatars/{discord_id}/{user_info.get('avatar')}.gif"
                        else:
                            avatar_url = f"https://cdn.discordapp.com/avatars/{discord_id}/{user_info.get('avatar')}.png"
                    update_user_discord_link(base_acc, {
                        'id': discord_id,
                        'username': user_info.get('username'),
                        'global_name': user_info.get('global_name'),
                        'avatar': user_info.get('avatar'),
                        'avatar_url': avatar_url
                    })
                    existing_doc = get_user_by_account(base_acc)
                except Exception as link_err:  # pragma: no cover
                    logger.error(f"綁定 Discord 資訊失敗: {link_err}")

            if existing_doc:
                # 登入現有帳號
                session.clear()
                # 檢查禁用狀態
                if existing_doc.get('deleted'):
                    return redirect(url_for('auth.login', error='帳號已刪除 / 停用'))
                if existing_doc.get('banned'):
                    return redirect(url_for('auth.login', error='帳號已封鎖'))
                try:
                    from web.db_mongo import is_blacklisted
                    if is_blacklisted(discord_id=discord_id):
                        return redirect(url_for('auth.login', error='此 Discord 已被加入黑名單'))
                except Exception:
                    pass
                session_account = existing_doc.get('account') or existing_doc.get('discord', {}).get('id')
                # 暫不立即設 user_id，判斷是否需要 2FA 後再決定
                session['logged_in'] = False
                discord_info_doc = existing_doc.get('discord') or {}
                if discord_info_doc.get('id'):
                    session['discord_id'] = discord_info_doc.get('id')
                    session['discord_username'] = discord_info_doc.get('username')
                    session['discord_global_name'] = discord_info_doc.get('global_name')
                    if discord_info_doc.get('avatar'):
                        if discord_info_doc.get('avatar').startswith('a_'):
                            session['avatar_url'] = f"https://cdn.discordapp.com/avatars/{discord_info_doc.get('id')}/{discord_info_doc.get('avatar')}.gif"
                        else:
                            session['avatar_url'] = f"https://cdn.discordapp.com/avatars/{discord_info_doc.get('id')}/{discord_info_doc.get('avatar')}.png"
                    elif discord_info_doc.get('avatar_url'):
                        session['avatar_url'] = discord_info_doc.get('avatar_url')
                from config import Config
                ADMIN_USER_IDS = getattr(Config, 'ADMIN_USER_IDS', [])
                pending_is_admin = bool(existing_doc.get('is_admin')) or (session.get('discord_id') and str(session.get('discord_id')) in ADMIN_USER_IDS)
                # 2FA gating
                needs_twofa = False
                try:
                    twofa_info = existing_doc.get('twofa', {})
                    if twofa_info.get('secret') or twofa_info.get('secret_enc'):
                        needs_twofa = True
                except Exception:
                    needs_twofa = False
                if needs_twofa:
                    session['pending_user_id'] = session_account
                    session['pending_username'] = session_account
                    session['pending_account'] = session_account
                    session['pending_is_admin'] = pending_is_admin
                    session['requires_2fa'] = True
                    session['2fa_passed'] = False
                    logger.info(f"用戶 {session_account} 需完成 2FA 後才算登入 (Discord OAuth)")
                    return redirect(url_for('twofa.twofa_center', login=1))
                # 無需 2FA 直接登入
                session['user_id'] = session_account
                session['username'] = session_account
                session['account'] = existing_doc.get('account') or session_account
                session['is_admin'] = pending_is_admin
                session['2fa_passed'] = True
                session['requires_2fa'] = False
                session['logged_in'] = True
                logger.info(f"用戶 {session_account} 透過 Discord 登入成功 (已綁定)")
                try:
                    _enqueue_login_dm(existing_doc, session_account)
                except Exception:
                    pass
                return redirect(url_for('index'))
            else:
                # 尚未建立帳號，引導
                return redirect(url_for('auth.login', error=f"您的 Discord 帳號（{user_info.get('username')}）尚未綁定任何帳號。請先在機器人使用 /create_account 或使用帳號密碼登入後再連接。"))

        # 如果是普通登入流程，確保session中保存了用戶信息
        if not is_insights_auth:
            # 設置用戶的基本會話資訊
            session['user_id'] = discord_id
            session['account'] = session.get('account') or session.get('username')  # 若後續建立帳號會再更新
            session['discord_id'] = discord_id
            session['discord_username'] = user_info.get('username')
            session['discord_global_name'] = user_info.get('global_name')
            session['display_name'] = user_info.get('global_name') or user_info.get('username')
            session['avatar'] = user_info.get('avatar')
            session['logged_in'] = True
            
            # 設置頭像URL
            if user_info.get('avatar'):
                if user_info.get('avatar').startswith('a_'):
                    session['avatar_url'] = f"https://cdn.discordapp.com/avatars/{discord_id}/{user_info.get('avatar')}.gif"
                else:
                    session['avatar_url'] = f"https://cdn.discordapp.com/avatars/{discord_id}/{user_info.get('avatar')}.png"
            else:
                # 默認頭像
                default_avatar_id = int(discord_id) % 5
                session['avatar_url'] = f"https://cdn.discordapp.com/embed/avatars/{default_avatar_id}.png"
            
            # 檢查用戶是否是管理員
            from config import Config
            ADMIN_USER_IDS = getattr(Config, 'ADMIN_USER_IDS', [])
            GUILD_ID = getattr(Config, 'GUILD_ID', '')
            ADMIN_ROLE_IDS = getattr(Config, 'ADMIN_ROLE_IDS', [])
            
            is_admin = False
            
            # 檢查 Discord ID 是否在管理員列表中
            if str(discord_id) in ADMIN_USER_IDS:
                is_admin = True

            # 如果配置了伺服器ID和管理員角色ID，嘗試檢查用戶的角色
            if not is_admin and GUILD_ID and ADMIN_ROLE_IDS:
                try:
                    # 獲取用戶的伺服器成員資訊
                    guild_member_url = f"{DISCORD_API_BASE}/users/@me/guilds/{GUILD_ID}/member"
                    member_response = requests.get(guild_member_url, headers=api_headers, timeout=10)
                    
                    if member_response.status_code == 200:
                        member_data = member_response.json()
                        # 檢查是否有管理員角色
                        for role_id in member_data.get('roles', []):
                            if role_id in ADMIN_ROLE_IDS:
                                is_admin = True
                                break
                except Exception as e:
                    logger.error(f"檢查用戶角色時出錯: {e}")
                    # 錯誤時不設置管理員權限，繼續處理

            # 保存管理員狀態
            session['is_admin'] = is_admin
            
            # 查找或建立（Mongo）：若無帳號則建立新的 account（以 discord username 為 base）
            try:
                existing = get_user_by_discord_id(discord_id)
                if not existing:
                    # 生成唯一 account
                    base_account = user_info.get('username') or f'user_{discord_id}'
                    candidate = base_account
                    suffix = 0
                    while get_user_by_account(candidate):
                        suffix += 1
                        candidate = f"{base_account}_{suffix}"
                    # 建立帳號
                    upsert_user_account(candidate, password_hash=None, is_admin=is_admin)
                    update_user_discord_link(candidate, {
                        'id': discord_id,
                        'username': user_info.get('username'),
                        'global_name': user_info.get('global_name'),
                        'avatar': user_info.get('avatar'),
                        'avatar_url': session.get('avatar_url')
                    })
                    session['username'] = candidate
                    session['account'] = candidate
                else:
                    # 更新 Discord 資訊與 last_login
                    update_user_discord_link(existing.get('account'), {
                        'id': discord_id,
                        'username': user_info.get('username'),
                        'global_name': user_info.get('global_name'),
                        'avatar': user_info.get('avatar'),
                        'avatar_url': session.get('avatar_url')
                    })
                    session['account'] = existing.get('account') or session.get('account')
            except Exception as mongo_user_err:  # pragma: no cover
                logger.error(f"Mongo 建立/更新用戶失敗: {mongo_user_err}")
        
        # 如果是伺服器洞察授權，重定向到相應頁面
        if is_insights_auth:
            # 將伺服器洞察令牌儲存到特定檔案中
            try:
                user_tokens_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'Userfile', 'user_tokens')
                if not os.path.exists(user_tokens_dir):
                    os.makedirs(user_tokens_dir)
                    
                # 針對伺服器洞察功能使用特殊的檔案名稱
                user_token_file = os.path.join(user_tokens_dir, f"{discord_id}_insights.json")
                
                # 設置 session 標記
                session['has_insights_scope'] = True
                
                # 保存洞察令牌
                with open(user_token_file, 'w', encoding='utf-8') as f:
                    json.dump({
                        'access_token': access_token,
                        'token_type': token_json.get('token_type', 'Bearer'),
                        'expires_in': token_json.get('expires_in', 604800),  # 默認7天
                        'refresh_token': token_json.get('refresh_token', ''),
                        'scope': token_json.get('scope', SERVER_INSIGHTS_OAUTH_SCOPE),
                        'timestamp': datetime.now().isoformat()
                    }, f, ensure_ascii=False, indent=2)
                
                # 重定向回伺服器洞察頁面
                return redirect(url_for('server_insight.server_insight_home', message='Discord 伺服器洞察授權成功！'))
            except Exception as token_save_error:
                logger.error(f"保存用戶令牌時出錯: {str(token_save_error)}")
                # 非致命錯誤，告知用戶但繼續處理
                error_msg = f'令牌儲存出錯，但您可以繼續使用部分功能'
                
                return redirect(url_for('server_insight.server_insight_home', warning=error_msg))
        
        # 如果是一般登入流程，重定向到首頁
        # 最後檢查 2FA (一般登入流程)
        try:
            # 取得最新使用者資料確認是否需 2FA
            if 'user_id' in session:
                from web.db_mongo import get_user_by_account
                _doc = get_user_by_account(session.get('user_id'))
                twofa_info = (_doc or {}).get('twofa', {}) if _doc else {}
                if twofa_info.get('secret') or twofa_info.get('secret_enc'):
                    # 改為 pending 階段
                    session['pending_user_id'] = session.get('user_id') or session.get('account')
                    session['pending_username'] = session.get('username') or session.get('account')
                    session['pending_account'] = session.get('account') or session.get('user_id')
                    session['pending_is_admin'] = session.get('is_admin', False)
                    session['requires_2fa'] = True
                    session['2fa_passed'] = False
                    session['logged_in'] = False
                    # 移除暫時 user_id 以免被視為登入
                    for k in ['user_id','username','account']:
                        session.pop(k, None)
                    logger.info("Discord OAuth 登入需 2FA，轉為 pending 狀態後導向驗證頁")
                    return redirect(url_for('twofa.twofa_center', login=1))
        except Exception:
            pass
        session['2fa_passed'] = True
        session['requires_2fa'] = False
        session['logged_in'] = True
        logger.info("登入成功，重定向到首頁")
        try:
            # 取得最新 user_doc 以尊重最新通知偏好
            _u_doc = None
            try:
                if 'account' in session:
                    _u_doc = get_user_by_account(session.get('account'))
            except Exception:
                _u_doc = None
            if _u_doc:
                _enqueue_login_dm(_u_doc, _u_doc.get('account') or session.get('account') or session.get('user_id'))
        except Exception:
            pass
        return redirect(url_for('index', login_success=True))
        
    except Exception as e:
        error_traceback = traceback.format_exc()
        logger.error(f"認證回調中發生錯誤: {str(e)}\n{error_traceback}")
        print(f"Error in callback: {str(e)}\n{error_traceback}")
        
        # Provide more specific error messages based on the error type
        if 'CLIENT_ID' in str(e) or 'CLIENT_SECRET' in str(e):
            error_msg = 'Discord OAuth 設定錯誤，請檢查 CLIENT_ID 和 CLIENT_SECRET 是否正確設置'
        elif 'Mongo' in str(e) or 'MongoDB' in str(e) or 'database' in str(e).lower():
            error_msg = '資料庫連接失敗，請稍後再試'
        elif 'network' in str(e).lower() or 'timeout' in str(e).lower() or 'connection' in str(e).lower():
            error_msg = '網路連接錯誤，請檢查網路連線後再試'
        elif 'discord.com/api' in str(e):
            error_msg = 'Discord API 服務暫時不可用，請稍後再試'
        else:
            error_msg = f'認證過程中發生錯誤：{str(e)[:100]}{"..." if len(str(e)) > 100 else ""}'
        
        if is_insights_auth:
            return redirect(url_for('auth.discord_insights_auth', error=error_msg))
        else:
            return redirect(url_for('auth.login', error=error_msg))

@bp.route('/debug/config')
def debug_config():
    """Debug route to check OAuth configuration (只在非生產環境使用)"""
    if config.PRODUCTION:
        return jsonify({'error': '此路由僅在開發環境可用'}), 403
    
    return jsonify({
        'CLIENT_ID_SET': bool(CLIENT_ID and CLIENT_ID != 'test_client_id'),
        'CLIENT_SECRET_SET': bool(CLIENT_SECRET and CLIENT_SECRET != 'test_client_secret'),
        'REDIRECT_URI': REDIRECT_URI,
        'DOMAIN': config.DOMAIN,
        'PRODUCTION': config.PRODUCTION
    })

@bp.route('/health')
def health_check():
    """Health check route for monitoring OAuth configuration"""
    issues = []
    
    if not CLIENT_ID or CLIENT_ID == 'test_client_id':
        issues.append('DISCORD_CLIENT_ID 未設置')
    
    if not CLIENT_SECRET or CLIENT_SECRET == 'test_client_secret':
        issues.append('DISCORD_CLIENT_SECRET 未設置')
    
    try:
        # Test MongoDB connection if available
        from web.db_mongo import users_col
        users_col.find_one({})
    except Exception as e:
        issues.append(f'MongoDB 連接問題: {str(e)[:100]}')
    
    status = 'healthy' if not issues else 'issues_detected'
    
    return jsonify({
        'status': status,
        'issues': issues,
        'domain': config.DOMAIN,
        'production': config.PRODUCTION
    })

@bp.route('/logout')
def logout():
    """Log out user by clearing session"""
    session.clear()
    return redirect(url_for('index', message='您已成功登出'))

@bp.route('/profile')
def profile():
    """Show user profile page"""
    if 'user_id' not in session:
        return redirect(url_for('auth.login', message='請先登入以查看個人資料'))
    
    message = request.args.get('message')
    error = request.args.get('error')
    from flask import current_app
    logger = current_app.logger
    
    try:
        # 取得 session 資訊
        sess_user_id = session.get('user_id')
        sess_discord_id = session.get('discord_id')

        # 以帳號優先搜尋，若缺則以 discord id
        mongo_user = None
        if sess_user_id:
            mongo_user = get_user_by_account(sess_user_id)
        if not mongo_user and sess_discord_id:
            mongo_user = get_user_by_discord_id(sess_discord_id)

        # 基本 user_data
        user_data = {
            'id': sess_user_id,
            'username': sess_user_id,
            'display_name': session.get('display_name') or session.get('username') or sess_user_id,
            'email': session.get('email'),
            'is_admin': session.get('is_admin', False),
            'created_at': datetime.now().strftime('%Y-%m-%d'),
            'avatar_url': session.get('avatar_url')
        }

        discord_id = None
        discord_username = None
        discord_global_name = None
        discord_avatar = None

        if mongo_user:
            user_data['username'] = mongo_user.get('account') or user_data['username']
            if mongo_user.get('email'):
                user_data['email'] = mongo_user.get('email')
            if mongo_user.get('created_at'):
                ca = mongo_user.get('created_at')
                user_data['created_at'] = ca.split('T')[0] if 'T' in ca else ca
            if mongo_user.get('is_admin') is not None:
                user_data['is_admin'] = bool(mongo_user.get('is_admin'))
            d = mongo_user.get('discord') or {}
            discord_id = d.get('id')
            discord_username = d.get('username')
            discord_global_name = d.get('global_name')
            discord_avatar = d.get('avatar')
            if d.get('avatar_url'):
                user_data['avatar_url'] = d.get('avatar_url')

        # session 回補
        if not discord_id and sess_discord_id:
            discord_id = sess_discord_id
        if not discord_username and session.get('discord_username'):
            discord_username = session.get('discord_username')
        if not discord_global_name and session.get('discord_global_name'):
            discord_global_name = session.get('discord_global_name')
        if not discord_avatar and session.get('avatar'):
            discord_avatar = session.get('avatar')

        if discord_global_name:
            user_data['display_name'] = discord_global_name

        user_data['discord_id'] = discord_id
        user_data['discord_info'] = {
            'username': discord_username,
            'global_name': discord_global_name,
            'display_name': discord_global_name or discord_username,
            'avatar': discord_avatar
        }

        if not user_data.get('avatar_url') and discord_id and discord_avatar:
            if discord_avatar.startswith('a_'):
                user_data['avatar_url'] = f"https://cdn.discordapp.com/avatars/{discord_id}/{discord_avatar}.gif"
            else:
                user_data['avatar_url'] = f"https://cdn.discordapp.com/avatars/{discord_id}/{discord_avatar}.png"
        elif not user_data.get('avatar_url') and discord_id:
            default_avatar_id = int(discord_id) % 5
            user_data['avatar_url'] = f"https://cdn.discordapp.com/embed/avatars/{default_avatar_id}.png"

        logger.info(f"顯示用戶資料頁面: {user_data['username']}")
        return render_template('account/profile.html', user=user_data, message=message, error=error)
    except Exception as e:
        error_traceback = traceback.format_exc()
        logger.error(f"讀取用戶個人資料時發生錯誤: {str(e)}\n{error_traceback}")
        return render_template('account/profile.html', user={'username': session.get('username', 'Unknown User')}, error=f"獲取用戶資料時發生錯誤: {str(e)}", message=message)
    finally:
        pass

@bp.route('/connect_discord')
def connect_discord():
    """連接到 Discord 或更新 Discord 連接"""
    from flask import current_app
    logger = current_app.logger
    
    # 檢查用戶是否已登入
    if 'user_id' not in session:
        logger.warning("未登入用戶嘗試連接 Discord")
        return redirect(url_for('auth.login', message='請先登入後再連接 Discord'))
        
    # 保存當前的 URL 以便獲取 Discord 信息後重定向回來
    session['next'] = url_for('auth.profile')
    
    # 如果用戶已有本地帳號，將在連接成功後將 Discord 訊息關聯到此帳號
    logger.info(f"用戶 {session.get('username')} 正在連接 Discord")
    
    # 重定向到 Discord OAuth 認證流程
    return redirect(get_oauth_url())

@bp.route('/debug-login', methods=['GET', 'POST'])
def debug_login():
    """調試登入（Mongo 版）"""
    if request.method == 'GET':
        return render_template('debug_login.html')

    username = request.form.get('username')
    password = request.form.get('password')
    from flask import current_app
    logger = current_app.logger
    try:
        logger.info(f"[DEBUG-LOGIN] username={username}")
        hashed_password = hash_password(password or '')
        doc = verify_user_password(username, hashed_password)
        if doc:
            return jsonify({
                'success': True,
                'message': '登入成功！',
                'debug': {
                    'account': doc.get('account'),
                    'email': doc.get('email'),
                    'discord_id': (doc.get('discord') or {}).get('id'),
                    'hashed_password_matches': True
                }
            })
        else:
            ref_doc = get_user_by_account(username) or users_col().find_one({'email': username})
            correct_hash = ref_doc.get('password_hash') if ref_doc else None
            return jsonify({
                'success': False,
                'error': '密碼不正確或用戶不存在',
                'debug': {
                    'input_password': password,
                    'input_hash': hashed_password,
                    'correct_hash': correct_hash or 'N/A',
                    'hash_matches': correct_hash == hashed_password if correct_hash else False
                }
            })
    except Exception as e:  # pragma: no cover
        return jsonify({'success': False, 'error': str(e)})

@bp.route('/discord_insights_auth')
def discord_insights_auth():
    """顯示 Server Insights 專用的 Discord 授權頁面"""
    message = request.args.get('message')
    error = request.args.get('error')
    
    # 檢查用戶是否已登入
    if 'user_id' not in session:
        # 保存當前URL以便登入後重定向回來
        session['next'] = url_for('auth.discord_insights_auth')
        return redirect(url_for('auth.login', message='請先登入以授權 Discord 伺服器洞察功能'))
    
    # 獲取專門用於伺服器洞察的 OAuth URL
    discord_insights_oauth_url = get_server_insights_oauth_url()
    
    return render_template('account/login_server_insight.html', 
                          discord_insights_oauth_url=discord_insights_oauth_url, 
                          message=message, 
                          error=error)

def hash_password(password):
    """使用 SHA256 雜湊密碼，與 account_cog.py 中的方法完全一致"""
    return hashlib.sha256(password.encode()).hexdigest()

@bp.route('/register', methods=['GET', 'POST'])
def register():
    """使用者註冊頁面 (Mongo)"""
    # GET 顯示表單
    if request.method == 'GET':
        error = request.args.get('error')
        success = request.args.get('success')
        return render_template('account/register.html', error=error, success=success)

    # POST 處理註冊
    account = request.form.get('account', '').strip()
    email = request.form.get('email', '').strip().lower()
    password = request.form.get('password', '')
    confirm_password = request.form.get('confirm_password', '')

    from flask import current_app
    logger = current_app.logger

    # 驗證輸入
    account_pattern = re.compile(r'^[a-zA-Z0-9_]{4,20}$')
    if not account_pattern.match(account):
        return render_template('account/register.html', error='帳號格式不符，僅可使用英文、數字及底線，長度 4-20 字元')
    if not email or '@' not in email:
        return render_template('account/register.html', error='請輸入有效的電子郵件')
    if len(password) < 6:
        return render_template('account/register.html', error='密碼長度至少 6 個字元')
    if password != confirm_password:
        return render_template('account/register.html', error='兩次輸入的密碼不一致')

    try:
        # 檢查帳號 / email 是否已存在
        existing_account = get_user_by_account(account)
        existing_email = users_col().find_one({'email': email}) if email else None
        if existing_account:
            return render_template('account/register.html', error='帳號已被使用')
        if existing_email:
            return render_template('account/register.html', error='電子郵件已被使用')

        # 建立使用者
        pwd_hash = hash_password(password)
        doc = upsert_user_account(account, password_hash=pwd_hash, email=email, is_admin=False)
        logger.info(f"[REGISTER] 新帳號建立成功 account={account} email={email}")

        # 註冊成功顯示成功訊息（不自動登入，避免 CSRF/機器人攻擊）
        return render_template('account/register.html', success='註冊成功！請返回登入頁面進行登入。')
    except Exception as e:  # pragma: no cover
        tb = traceback.format_exc()
        logger.error(f"[REGISTER] 建立帳號失敗: {e}\n{tb}")
        return render_template('account/register.html', error=f'註冊失敗: {e}')

@bp.route('/discord/status')
def discord_status():
    """回傳目前登入者的 Discord 綁定狀態。"""
    try:
        if 'user_id' not in session and 'account' not in session:
            return jsonify({'logged_in': False})
        # 以 account 優先
        account = session.get('account') or session.get('user_id') or session.get('username')
        doc = get_user_by_account(account) if account else None
        # 若無 account，嘗試以 discord_id 查詢
        if not doc and session.get('discord_id'):
            doc = get_user_by_discord_id(str(session.get('discord_id')))
        if not doc:
            return jsonify({'logged_in': True, 'linked': False})
        d = (doc.get('discord') or {})
        linked = bool(d.get('id'))
        payload = {
            'logged_in': True,
            'linked': linked,
        }
        if linked:
            payload['discord'] = {
                'id': d.get('id'),
                'username': d.get('username'),
                'global_name': d.get('global_name'),
                'display_name': d.get('global_name') or d.get('username'),
                'avatar': d.get('avatar'),
                'avatar_url': d.get('avatar_url')
            }
        return jsonify(payload)
    except Exception as e:
        return jsonify({'logged_in': bool(session.get('user_id') or session.get('account')), 'error': str(e)}), 500

@bp.route('/unlink_discord', methods=['POST'])
def unlink_discord():
    """解除目前登入帳號與 Discord 的綁定。"""
    if 'user_id' not in session and 'account' not in session:
        return jsonify({'error': '未登入'}), 401
    try:
        account = session.get('account') or session.get('user_id') or session.get('username')
        if not account:
            return jsonify({'error': '找不到帳號'}), 400
        # 清空 discord 欄位
        users_col().update_one({'account': account}, {'$unset': {'discord': ''}, '$set': {'updated_at': datetime.utcnow().isoformat()}})
        # 清除 session 的 discord 相關資訊（保留登入狀態）
        for k in ('discord_id','discord_username','discord_global_name','avatar','avatar_url'):
            session.pop(k, None)
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'error': str(e)}), 500
