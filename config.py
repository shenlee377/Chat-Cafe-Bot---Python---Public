import os
import secrets

class Config:
    # Discord Bot Token - 從環境變數讀取
    DISCORD_TOKEN = os.environ.get('DISCORD_TOKEN')
    
    # 設定資料庫路徑
    DATABASE_PATH = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        'Userfile',
        'users.db'
    )
    
    # 環境變數
    PRODUCTION = os.environ.get('PRODUCTION', 'False').lower() == 'true'
    DOMAIN = os.environ.get('DOMAIN', 'dashboard.coffeeshoptw.com')  # 默認更改為您的網域
    
    # Discord OAuth2 設定 - 從環境變數讀取
    DISCORD_CLIENT_ID = os.environ.get('DISCORD_CLIENT_ID')  # 從環境變數讀取
    DISCORD_CLIENT_SECRET = os.environ.get('DISCORD_CLIENT_SECRET')  # 從環境變數讀取
    
    # (KKBOX & YouTube 已移除) Spotify API 設定（僅使用其 Web API，不做音樂串流播放）
    SPOTIFY_CLIENT_ID = os.environ.get('SPOTIFY_CLIENT_ID')  # 從環境變數讀取
    SPOTIFY_CLIENT_SECRET = os.environ.get('SPOTIFY_CLIENT_SECRET')  # 從環境變數讀取
    # 允許自定義 scopes（以空白分隔）預設讀取常用非播放類 scopes
    SPOTIFY_SCOPES = os.environ.get(
    'SPOTIFY_SCOPES',
    # 加入 user-read-recently-played 以支援 /me/player/recently-played (最近播放)
    'user-read-email user-read-private playlist-read-private playlist-read-collaborative user-library-read user-follow-read user-read-recently-played user-read-playback-state user-modify-playback-state user-read-currently-playing streaming app-remote-control'
    )
    
    # 根據環境設定回調 URI
    def _is_local_domain(self):
        d = self.DOMAIN.lower()
        return (
            d.startswith('localhost') or d.startswith('127.') or d.startswith('192.168.') or d.startswith('10.') or 
            d.endswith('.local') or ':' in d  # 有埠號多半是本機測試
        )

    @property
    def DISCORD_REDIRECT_URI(self):
        # 非本機一律強制 https，避免忘了設 PRODUCTION 造成 OAuth redirect 不匹配
        protocol = 'http' if self._is_local_domain() else 'https'
        return f"{protocol}://{self.DOMAIN}/auth/callback"

    @property
    def DISCORD_ADMIN_REDIRECT_URI(self):
        protocol = 'http' if self._is_local_domain() else 'https'
        return f"{protocol}://{self.DOMAIN}/auth/admin/callback"

    @property
    def SPOTIFY_REDIRECT_URI(self):
        # 環境變數優先
        override = os.environ.get('SPOTIFY_REDIRECT_URI')
        if override:
            return override.strip()
        protocol = 'http' if self._is_local_domain() else 'https'
        return f"{protocol}://{self.DOMAIN}/spotify/callback"
    
    # 不再提供 KKBOX_REDIRECT_URI
    
    # Discord Guild and Admin Role IDs - 從環境變數讀取
    GUILD_ID = os.environ.get('GUILD_ID')  # 從環境變數讀取伺服器 ID
    ADMIN_ROLE_IDS = os.environ.get('ADMIN_ROLE_IDS', '').split(',') if os.environ.get('ADMIN_ROLE_IDS') else []  # 管理員身分組 ID 列表 (逗號分隔)
    ADMIN_USER_IDS = os.environ.get('ADMIN_USER_IDS', '').split(',') if os.environ.get('ADMIN_USER_IDS') else []  # 管理員用戶 ID 列表 (逗號分隔)
    # 若要無視使用者在網站中的 DM 關閉偏好並仍由 Bot 嘗試私訊，設為 true
    ALWAYS_DM_IGNORE_PREFS = os.environ.get('ALWAYS_DM_IGNORE_PREFS', 'false').lower() in ('true','1','yes','on')
    
    # Flask session 設定
    SECRET_KEY = os.environ.get('SECRET_KEY', 'development-key-not-for-production')  # 使用更安全的 secret key
    SESSION_COOKIE_SECURE = True  # 強制使用 HTTPS 
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    PERMANENT_SESSION_LIFETIME = 86400  # session 有效期為 24 小時
    
    # Cloudflare 相關設定
    CLOUDFLARE_ENABLED = True
    PREFERRED_URL_SCHEME = 'https'  # 指定生成 URL 時使用 HTTPS

    # iCashPay 下單端點（若未在環境變數設定，這裡可手動填入；建議使用環境變數 ICASH_PAY_ORDER_URL 覆蓋）
    ICASH_PAY_ORDER_URL = os.environ.get('ICASH_PAY_ORDER_URL', 'https://payment.icashpay.com.tw/api/order')  # 正式環境 API 網址
    
    # iCashPay 模擬模式設定（用於開發和測試）- 預設關閉，使用真實支付
    ICASH_PAY_SIMULATE = os.environ.get('ICASH_PAY_SIMULATE', 'false').lower() in ('true', '1', 'yes', 'on')

    # PayPal 占位（請使用環境變數或 .env，不要把真實金鑰寫進程式碼）
    # 若一定要本機測試可暫時在 .env 設定：PAYPAL_CLIENT_ID / PAYPAL_CLIENT_SECRET / PAYPAL_WEBHOOK_ID
    PAYPAL_CLIENT_ID_PLACEHOLDER = 'REPLACE_WITH_LIVE_CLIENT_ID'
    PAYPAL_WEBHOOK_ID_PLACEHOLDER = 'REPLACE_WITH_WEBHOOK_ID'
    # 不提供 secret placeholder 常數供程式直接引用，避免誤用；請以環境變數方式提供

    # 在 Cloudflare 部署時，這些設定很重要
    @property
    def SESSION_COOKIE_DOMAIN(self):
        # 局域網或開發環境不設置域名，生產環境設置為實際域名
        if self.DOMAIN == 'localhost:5000' or ':' in self.DOMAIN:
            return None
        else:
            # 返回域名（去除可能的子域名部分）
            parts = self.DOMAIN.split('.')
            if len(parts) > 2:  # 有子域名的情況（如 dashboard.coffeeshoptw.com）
                return f".{parts[-2]}.{parts[-1]}"  # 返回 .coffeeshoptw.com
            return self.DOMAIN

    # 啟動時的設定檢查輔助
    def validate_oauth_settings(self):
        problems = []
        
        # 檢查必要的環境變數
        required_env_vars = [
            ('DISCORD_TOKEN', 'Discord Bot Token'),
            ('DISCORD_CLIENT_ID', 'Discord Client ID'),
            ('DISCORD_CLIENT_SECRET', 'Discord Client Secret'),
            ('GUILD_ID', 'Discord Guild ID'),
        ]
        
        for env_var, description in required_env_vars:
            if not os.environ.get(env_var):
                problems.append(f"缺少必要環境變數: {env_var} ({description})")
        
        # Spotify redirect 必須與 dashboard 設定一致（強制 https，除非是本機）
        redir = self.SPOTIFY_REDIRECT_URI
        if not redir.startswith('https://') and not self._is_local_domain():
            problems.append(f"Spotify Redirect URI 建議使用 https: {redir}")
        if 'spotify/callback' not in redir:
            problems.append('Spotify Redirect URI 缺少 /spotify/callback 路徑')
            
        # 檢查 Spotify 設定（如果要使用的話）
        if self.SPOTIFY_CLIENT_ID and not self.SPOTIFY_CLIENT_SECRET:
            problems.append('設定了 SPOTIFY_CLIENT_ID 但缺少 SPOTIFY_CLIENT_SECRET')
        elif self.SPOTIFY_CLIENT_SECRET and not self.SPOTIFY_CLIENT_ID:
            problems.append('設定了 SPOTIFY_CLIENT_SECRET 但缺少 SPOTIFY_CLIENT_ID')
            
        return problems

# 可在應用啟動處呼叫：
# from config import Config
# cfg = Config(); issues = cfg.validate_oauth_settings();
# if issues: for w in issues: print('[CONFIG WARNING]', w)