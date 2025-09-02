from .admin_channels_and_categories import bp as admin_channels_and_categories_bp
from .admin_members import bp as admin_members_bp
from .admin_reports import bp as admin_reports_bp
from .admin_roles import bp as admin_roles_bp
from .admin_voiceroom import bp as admin_voiceroom_bp
from .auth import bp as auth_bp
from .auth_admin import bp as auth_admin_bp  # 導入管理員驗證藍圖
from .bot_status import bp as bot_status_bp
from .change_password import bp as change_password_bp
from .forgot_password import bp as forgot_password_bp
from .other_admin import bp as other_admin_bp
from .profile import bp as profile_bp
from .school_note import school_note_bp  # 導入我們的筆記藍圖
from .download import download_bp  # 導入下載藍圖
from .policy_routes import bp as policy_bp  # 導入政策藍圖
from .icashpay import bp as icashpay_bp  # iCashPay 贊助藍圖
from .paypal import bp as paypal_bp  # PayPal 支付藍圖
from .payuni import bp as payuni_bp  # PayUNI 支付藍圖（取代 Newebpay）
from .settings_page import bp as settings_bp  # 使用者帳號設定藍圖
from .settings_advanced import bp as settings_advanced_bp  # 進階管理設定
from .security_settings import bp as security_settings_bp  # 安全設定 (2FA/Passkey/變更密碼)
from .twofa import bp as twofa_bp  # 2FA 設定/驗證藍圖 (原 2FA.py 更名)
from .passkey import bp as passkey_bp  # Passkey (WebAuthn) 藍圖
from .pay_service import bp as pay_service_bp  # 統一支付服務藍圖
from .debug_mongo import bp as debug_mongo_bp
from .user_notify import bp as user_notify_bp  # 使用者通知設定
from .spotify_routes import spotify_bp  # Spotify API 路由 (取代 YouTube)
from .spotify_auth import bp as spotify_auth_bp  # Spotify OAuth / 連結
from .spotify_prefs import bp as spotify_prefs_bp  # Spotify 偏好設定 API
from .server_insight import bp as server_insight_bp  # 伺服器洞察
from .pwa import bp as pwa_bp  # PWA manifest & service worker
from .AI import bp as ai_settings_bp  # AI 設定/偏好頁面與 API

def register_all_routes(app):
    import traceback
    
    blueprints = [
        (admin_channels_and_categories_bp, 'admin_channels_and_categories'),
        (admin_members_bp, 'admin_members'),
        (admin_reports_bp, 'admin_reports'),
        (admin_roles_bp, 'admin_roles'),
        (admin_voiceroom_bp, 'admin_voiceroom'),
        (auth_bp, 'auth'),
        (auth_admin_bp, 'auth_admin'),
        (bot_status_bp, 'bot_status'),
        (change_password_bp, 'change_password'),
        (forgot_password_bp, 'forgot_password'),
        (other_admin_bp, 'other_admin'),
        (profile_bp, 'profile'),
        (school_note_bp, 'school_note'),
        (download_bp, 'download'),
        (policy_bp, 'policy'),
    (icashpay_bp, 'icashpay'),
    (paypal_bp, 'paypal'),
    (payuni_bp, 'payuni'),
    (settings_bp, 'settings'),
    (settings_advanced_bp, 'settings_advanced'),
    (security_settings_bp, 'security_settings'),
    (twofa_bp, 'twofa'),
    (passkey_bp, 'passkey'),
    (pay_service_bp, 'pay_service'),
    (debug_mongo_bp, 'debug_mongo'),
    (user_notify_bp, 'user_notify'),
    (spotify_bp, 'spotify'),  # 新增 Spotify 路由
    (spotify_auth_bp, 'spotify_auth'),  # 新增 Spotify 授權/連結 路由
    (spotify_prefs_bp, 'spotify_prefs'),  # Spotify 偏好設定
    (server_insight_bp, 'server_insight'),  # 伺服器洞察頁面
    (pwa_bp, 'pwa'),
    (ai_settings_bp, 'ai_settings'),
    ]
    
    for blueprint, name in blueprints:
        try:
            app.register_blueprint(blueprint)
            print(f"Successfully registered blueprint: {name}")
        except Exception as e:
            error_traceback = traceback.format_exc()
            print(f"Error registering blueprint {name}: {str(e)}")
            print(f"Traceback: {error_traceback}")
    
    # KKBOX 功能已移除
