from functools import wraps
from flask import session, redirect, url_for, request, jsonify
import logging

# 設置日誌記錄器
logger = logging.getLogger('web_app')

# 導入管理員用戶列表
try:
    from config import Config
    ADMIN_USER_IDS = getattr(Config, 'ADMIN_USER_IDS', [])
except ImportError:
    ADMIN_USER_IDS = ['541501260801769472']  # 預設管理員ID

# 登入檢查裝飾器
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            # 保存當前的 URL 以便登入後重定向
            session['next'] = request.url
            # 檢查是否為 AJAX 請求
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest' or request.accept_mimetypes.best == 'application/json':
                return jsonify({'error': 'login_required', 'message': '請先登入'}), 401
            return redirect(url_for('auth.login', message='請先登入以繼續操作'))
        # 強制 2FA 未完成者轉向 2FA 驗證頁
        if session.get('requires_2fa') and not session.get('2fa_passed'):
            # 不破壞既有 next 流程
            if request.endpoint != 'twofa.twofa_center' and not request.path.startswith('/2fa'):
                session['next'] = request.url
                return redirect(url_for('twofa.twofa_center', login=1))
        return f(*args, **kwargs)
    return decorated_function

# Discord 連接檢查裝飾器 - 只檢查是否連接了Discord帳號，不檢查管理員權限
def discord_required(f):
    """檢查用戶是否已使用 Discord 登入，但不檢查管理員權限"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            session['next'] = request.url
            return redirect(url_for('auth.login', message='請先登入以繼續操作'))
            
        # 檢查用戶是否已連接 Discord
        if 'discord_id' not in session:
            logger.warning(f"用戶 {session.get('user_id')} 嘗試訪問需要 Discord 的頁面，但尚未連接 Discord")
            return redirect(url_for('auth.profile', message='您需要連接 Discord 帳號才能訪問此頁面'))
        
        return f(*args, **kwargs)
    return decorated_function

# 管理員權限檢查裝飾器
def admin_required(f):
    """檢查用戶是否有管理員權限"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            session['next'] = request.url
            return redirect(url_for('auth.login', message='請先登入以繼續操作'))
            
        # 檢查用戶是否是管理員
        user_id = session.get('user_id')
        discord_id = session.get('discord_id')
        
        # 從配置獲取管理員列表
        try:
            from config import Config
            admin_user_ids = getattr(Config, 'ADMIN_USER_IDS', ['541501260801769472'])
        except ImportError:
            admin_user_ids = ['541501260801769472']
        
        # 主動檢查用戶是否在管理員列表中
        admin_status = str(user_id) in admin_user_ids
        
        # 如果不是管理員，也嘗試檢查 discord_id
        if not admin_status and discord_id:
            admin_status = str(discord_id) in admin_user_ids
        
        # 檢查session中是否已設置管理員狀態
        if session.get('is_admin'):
            admin_status = True
        
        # 如果仍未確認是管理員，嘗試從資料庫檢查
        if not admin_status:
            try:
                # 使用 MongoDB 查詢
                from web.db_mongo import users_col
                query = {'$or': []}
                if user_id:
                    query['$or'].append({'account': str(user_id)})
                if discord_id:
                    query['$or'].append({'discord.id': str(discord_id)})
                if query['$or']:
                    doc = users_col().find_one(query, {'is_admin': 1})
                    if doc and doc.get('is_admin'):
                        admin_status = True
                        session['is_admin'] = True
                        logger.info(f"用戶 {user_id} 通過 MongoDB 確認為管理員")
            except Exception as e:
                logger.error(f"檢查 MongoDB 中的管理員狀態時出錯: {str(e)}")
        
        # 特殊處理：如果是特定的管理員帳號，強制設為管理員
        if not admin_status and (user_id == 'shenlee377' or discord_id == '541501260801769472'):
            admin_status = True
            session['is_admin'] = True
            logger.info(f"用戶 {user_id} (Discord ID: {discord_id}) 強制設定為管理員")
        
        # 記錄權限檢查
        logger.info(f"用戶 {user_id} (Discord ID: {discord_id}) 權限檢查 - 管理員狀態: {admin_status}")
        
        # 更新 session 中的管理員狀態
        session['is_admin'] = admin_status
        
        # 檢查用戶是否有管理員權限
        if not admin_status:
            logger.warning(f"用戶 {user_id} 嘗試訪問管理頁面但不是管理員")
            return redirect(url_for('auth.profile', message='您需要管理員權限才能訪問此頁面'))
        
        return f(*args, **kwargs)
    return decorated_function

# 管理員判斷函數
def is_admin(user_id):
    # 首先檢查用戶ID是否在管理員列表中
    if str(user_id) in ADMIN_USER_IDS:
        return True
    
    # 檢查session中是否有管理員標記（如果在flask環境中）
    try:
        # 在 Flask 環境中使用 session
        if 'is_admin' in session and session.get('is_admin'):
            return True
        
        # 如果session中有discord_id，也嘗試檢查它
        discord_id = session.get('discord_id')
        if discord_id and str(discord_id) in ADMIN_USER_IDS:
            return True
    except RuntimeError:
        # 忽略 Flask 環境外的異常
        pass
    
    return False
