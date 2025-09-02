from flask import Blueprint, redirect, request, session, url_for, render_template, flash, jsonify
from functools import wraps
import os
import sys
import requests
import json
from urllib.parse import urlencode, quote
import traceback
from datetime import datetime

# MongoDB 取代 sqlite 查詢
from web.db_mongo import users_col

# Add parent directory to path to import bot-related modules
current_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(os.path.dirname(current_dir))
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)

# Import shared components
from shared_config import get_config
from config import Config

# Create authentication blueprint for admin routes
bp = Blueprint('auth_admin', __name__, url_prefix='/auth/admin')

# Discord OAuth2 settings with extended permissions for admin validation
config = Config()
CLIENT_ID = config.DISCORD_CLIENT_ID
CLIENT_SECRET = config.DISCORD_CLIENT_SECRET
REDIRECT_URI = config.DISCORD_ADMIN_REDIRECT_URI

# 管理員授權範圍需要包含管理員權限，但只包含 Discord 允許的範圍
ADMIN_OAUTH_SCOPE = 'identify email guilds guilds.members.read'

DISCORD_API_BASE = 'https://discord.com/api'
OAUTH_URL = f'{DISCORD_API_BASE}/oauth2/authorize'
TOKEN_URL = f'{DISCORD_API_BASE}/oauth2/token'
USER_URL = f'{DISCORD_API_BASE}/users/@me'
GUILDS_URL = f'{DISCORD_API_BASE}/users/@me/guilds'

# 定義管理員用戶 ID 列表
ADMIN_USER_IDS = getattr(Config, 'ADMIN_USER_IDS', [])
ADMIN_ROLE_IDS = getattr(Config, 'ADMIN_ROLE_IDS', [])
GUILD_ID = getattr(Config, 'GUILD_ID', '')

def get_admin_oauth_url():
    """Generate Discord OAuth URL for admin validation"""
    params = {
        'client_id': CLIENT_ID,
        'redirect_uri': REDIRECT_URI,
        'response_type': 'code',
        'scope': ADMIN_OAUTH_SCOPE,
        'integration_type': '0'
    }
    # 使用 quote=False 防止 urlencode 再次編碼重定向URI
    return f"{OAUTH_URL}?{urlencode(params, quote=False)}"

def query_user_admin_status(user_id: str | None, discord_id: str | None):
    """從 MongoDB 查詢使用者管理員狀態"""
    if not user_id and not discord_id:
        return False
    query = { '$or': [] }
    if user_id:
        query['$or'].append({'account': str(user_id)})
    if discord_id:
        # Discord ID 儲存在子文件 discord.id
        query['$or'].append({'discord.id': str(discord_id)})
    if not query['$or']:
        return False
    doc = users_col().find_one(query, {'is_admin': 1})
    return bool(doc and doc.get('is_admin'))

# Admin verification decorator
def admin_required(f):
    """檢查用戶是否有管理員權限"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        # 判斷是否為 API 請求 (避免前端 fetch 被 302 轉回登入頁而無法解析並卡在 "正在載入")
        is_api = request.path.startswith('/api/') or \
                  request.headers.get('X-Requested-With') == 'XMLHttpRequest' or \
                  'application/json' in (request.headers.get('Accept') or '')

        if 'user_id' not in session:
            session['next'] = request.url
            if is_api:
                return jsonify({
                    'error': 'not_authenticated',
                    'message': '尚未登入，請登入後再試',
                    'login_url': url_for('auth.login')
                }), 401
            return redirect(url_for('auth.login', message='請先登入以繼續操作'))
            
        # 檢查用戶是否是管理員
        user_id = session.get('user_id')
        discord_id = session.get('discord_id')
        
        # 主動檢查用戶是否在管理員列表中
        admin_status = str(user_id) in ADMIN_USER_IDS
        
        # 如果不是管理員，也嘗試檢查 discord_id
        if not admin_status and discord_id:
            admin_status = str(discord_id) in ADMIN_USER_IDS
        
        # 檢查session中是否已設置管理員狀態
        if session.get('is_admin'):
            admin_status = True
        
        # 如果仍未確認是管理員，嘗試從資料庫檢查
        if not admin_status:
            try:
                if query_user_admin_status(user_id, discord_id):
                    admin_status = True
                    session['is_admin'] = True
            except Exception as e:
                print(f"檢查 MongoDB 中的管理員狀態時出錯: {str(e)}")
        
        # 更新 session 中的管理員狀態
        session['is_admin'] = admin_status
        
        # 檢查用戶是否有管理員權限
        if not admin_status:
            if is_api:
                return jsonify({
                    'error': 'not_admin',
                    'message': '需要管理員權限',
                    'verify_url': url_for('auth_admin.verify_admin')
                }), 403
            return redirect(url_for('auth.profile', message='您需要管理員權限才能訪問此頁面'))
        
        return f(*args, **kwargs)
    return decorated_function

@bp.route('/verify')
def verify_admin():
    """Verify admin status or redirect to Discord OAuth"""
    # 如果用戶未登入，重定向到登入頁面
    if 'user_id' not in session:
        session['next'] = request.url
        return redirect(url_for('auth.login', message='請先登入以繼續操作'))
    
    # 檢查用戶是否已經是管理員
    if session.get('is_admin'):
        # 如果已是管理員，重定向到指定的下一頁或管理員面板
        next_url = session.pop('next', url_for('admin_members.admin_members'))
        return redirect(next_url)
    
    # 如果用戶尚未綁定 Discord，提示先綁定
    if 'discord_id' not in session:
        return redirect(url_for('auth.profile', message='請先綁定 Discord 帳號，然後再進行管理員驗證'))
    
    # 重定向到 Discord OAuth 以獲取更多權限進行管理員驗證
    session['admin_verify'] = True
    session['next'] = request.url  # 保存當前 URL 以便驗證後返回
    return redirect(get_admin_oauth_url())

@bp.route('/callback')
def admin_callback():
    """Handle Discord OAuth callback for admin verification"""
    error = request.args.get('error')
    code = request.args.get('code')
    
    # 添加詳細日誌
    print(f"Admin OAuth Callback 開始處理: code={code[:5] if code and len(code) > 5 else code}, error={error}")
    
    if error:
        print(f"OAuth 錯誤: {error}")
        return redirect(url_for('auth.profile', error=error))
    
    if not code:
        print("OAuth 錯誤: 未提供 code")
        return redirect(url_for('auth.profile', error='授權碼未提供'))
    
    try:
        # Exchange code for token
        token_data = {
            'client_id': CLIENT_ID,
            'client_secret': CLIENT_SECRET,
            'grant_type': 'authorization_code',
            'code': code,
            'redirect_uri': REDIRECT_URI,
            'scope': ADMIN_OAUTH_SCOPE
        }
        
        headers = {
            'Content-Type': 'application/x-www-form-urlencoded',
            'Accept': 'application/json'
        }
        response = requests.post(TOKEN_URL, data=token_data, headers=headers, timeout=10)
        
        if response.status_code != 200:
            print(f"Token 請求失敗: 狀態碼={response.status_code}, 回應={response.text}")
            return redirect(url_for('auth.profile', error=f'Discord 授權失敗。錯誤: {response.status_code}'))
        
        # 解析 JSON 回應
        try:
            token_json = response.json()
        except Exception as json_error:
            print(f"解析 token 響應失敗: {str(json_error)}, 內容: {response.text}")
            return redirect(url_for('auth.profile', error='Discord 回應格式異常'))
            
        access_token = token_json.get('access_token')
        if not access_token:
            print(f"Token 響應中缺少 access_token: {token_json}")
            return redirect(url_for('auth.profile', error='Discord 未提供有效令牌'))
        
        # 設置 API 請求的標頭
        api_headers = {
            'Authorization': f'Bearer {access_token}',
            'Content-Type': 'application/json',
            'Accept': 'application/json'
        }
        
        # 獲取用戶信息
        try:
            user_response = requests.get(USER_URL, headers=api_headers, timeout=10)
            
            if user_response.status_code != 200:
                print(f"獲取用戶信息失敗: 狀態碼={user_response.status_code}, 回應={user_response.text}")
                return redirect(url_for('auth.profile', error=f'無法獲取 Discord 用戶資訊'))
            
            user_info = user_response.json()
            if not user_info.get('id'):
                print(f"用戶信息響應缺少必要字段: {user_info}")
                return redirect(url_for('auth.profile', error='收到的 Discord 用戶資訊不完整'))
                
            print(f"成功獲取用戶信息: id={user_info.get('id')}, username={user_info.get('username')}")
            
            # 檢查用戶 ID 是否在管理員列表中
            discord_id = user_info.get('id')
            is_admin = str(discord_id) in ADMIN_USER_IDS
            
            # 檢查 session 中的用戶 ID 是否匹配
            if session.get('discord_id') != discord_id:
                return redirect(url_for('auth.profile', error='Discord 用戶身份驗證失敗，請嘗試重新登入'))
            
            # 如果不在管理員ID列表中，檢查伺服器和角色
            if not is_admin and GUILD_ID:
                # 獲取用戶的伺服器列表
                guilds_response = requests.get(GUILDS_URL, headers=api_headers, timeout=10)
                
                if guilds_response.status_code == 200:
                    guilds = guilds_response.json()
                    
                    # 檢查用戶是否在目標伺服器中
                    target_guild = next((g for g in guilds if g.get('id') == GUILD_ID), None)
                    if target_guild:
                        # 檢查用戶是否有管理員權限
                        if (int(target_guild.get('permissions', 0)) & 0x8) == 0x8:  # 0x8 = ADMINISTRATOR
                            is_admin = True
                            print(f"用戶 {user_info.get('username')} 在伺服器中具有管理員權限")
                        
                        # 檢查用戶的角色
                        if not is_admin and ADMIN_ROLE_IDS:
                            guild_member_url = f"{DISCORD_API_BASE}/users/@me/guilds/{GUILD_ID}/member"
                            guild_member_response = requests.get(guild_member_url, headers=api_headers, timeout=10)
                            
                            if guild_member_response.status_code == 200:
                                guild_member = guild_member_response.json()
                                member_roles = guild_member.get('roles', [])
                                
                                # 檢查是否有管理員角色
                                for role_id in member_roles:
                                    if role_id in ADMIN_ROLE_IDS:
                                        is_admin = True
                                        print(f"用戶 {user_info.get('username')} 擁有管理員角色 {role_id}")
                                        break
            
            # 更新 / 寫入使用者管理員狀態到 MongoDB
            try:
                users_col().update_one(
                    {'discord.id': str(discord_id)},
                    {'$set': {
                        'is_admin': bool(is_admin),
                        'updated_at': datetime.utcnow().isoformat()
                    }},
                    upsert=True
                )
            except Exception as mongo_write_err:
                print(f"更新 MongoDB 管理員狀態失敗: {mongo_write_err}")
            
            # 更新 session 中的管理員狀態
            session['is_admin'] = is_admin
            
            # 保存用戶令牌以供後續使用
            try:
                user_tokens_dir = os.path.join(parent_dir, 'Userfile', 'user_tokens')
                if not os.path.exists(user_tokens_dir):
                    os.makedirs(user_tokens_dir)
                    
                user_token_file = os.path.join(user_tokens_dir, f"{discord_id}_admin.json")
                with open(user_token_file, 'w') as f:
                    json.dump({
                        'access_token': access_token,
                        'token_type': token_json.get('token_type', 'Bearer'),
                        'expires_in': token_json.get('expires_in', 604800),  # 默認7天
                        'refresh_token': token_json.get('refresh_token', ''),
                        'scope': token_json.get('scope', ADMIN_OAUTH_SCOPE),
                        'timestamp': datetime.now().isoformat()
                    }, f)
            except Exception as token_save_error:
                print(f"保存管理員令牌時出錯: {str(token_save_error)}")
            
            # 重定向到適當的頁面
            if is_admin:
                # 如果是管理員，重定向到原先請求的頁面或管理員面板
                next_url = session.pop('next', url_for('admin_members.admin_members'))
                return redirect(next_url)
            else:
                # 如果不是管理員，重定向到個人資料頁面
                return redirect(url_for('auth.profile', message='您沒有管理員權限'))
                
        except Exception as user_info_error:
            print(f"獲取用戶信息過程中出錯: {str(user_info_error)}")
            return redirect(url_for('auth.profile', error='連接 Discord 時發生錯誤'))
            
    except Exception as e:
        error_traceback = traceback.format_exc()
        print(f"認證回調中發生錯誤: {str(e)}\n{error_traceback}")
        return redirect(url_for('auth.profile', error=f'認證過程中發生錯誤。請稍後再試。'))

@bp.route('/status')
def admin_status():
    """Check admin status of current user"""
    if 'user_id' not in session:
        return jsonify({'authenticated': False, 'admin': False, 'message': '用戶未登入'})
    
    user_id = session.get('user_id')
    discord_id = session.get('discord_id')
    is_admin = session.get('is_admin', False)
    
    # 檢查用戶是否是管理員
    admin_status = {
        'authenticated': True,
        'admin': is_admin,
        'user_id': user_id,
        'discord_id': discord_id,
        'message': '已驗證為管理員' if is_admin else '不是管理員'
    }
    
    return jsonify(admin_status)

# 提供一個管理員設置其他用戶權限的API
@bp.route('/set_admin_status', methods=['POST'])
@admin_required
def set_admin_status():
    """Set admin status for another user (only available to existing admins)"""
    data = request.json
    target_user = data.get('user_id')
    is_admin = data.get('is_admin', False)
    
    if not target_user:
        return jsonify({'success': False, 'message': '未提供目標用戶ID'}), 400
    
    try:
        query = {'$or': [
            {'account': str(target_user)},
            {'discord.id': str(target_user)}
        ]}
        user = users_col().find_one(query)
        if not user:
            return jsonify({'success': False, 'message': '找不到目標用戶'}), 404

        users_col().update_many(
            query,
            {'$set': {
                'is_admin': bool(is_admin),
                'updated_at': datetime.utcnow().isoformat()
            }}
        )
        return jsonify({
            'success': True,
            'message': f"用戶 {target_user} 的管理員狀態已{'設置' if is_admin else '移除'}"
        })
    except Exception as e:
        return jsonify({'success': False, 'message': f'設置管理員狀態(MongoDB)時出錯: {str(e)}'}), 500