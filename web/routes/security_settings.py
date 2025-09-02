from flask import Blueprint, render_template, session
from web.decorators import login_required

try:
    from web.db_mongo import get_user_by_account
except Exception:  # pragma: no cover
    from web.db_mongo import get_user_by_account  # type: ignore

bp = Blueprint('security_settings', __name__)

@bp.route('/settings/security')
@login_required
def security_home():
    """安全設定首頁：列出使用者已啟用的 2FA 與 Passkey，避免重複註冊。"""
    uid = session.get('user_id')
    user_doc = get_user_by_account(str(uid)) if uid else None
    twofa = (user_doc or {}).get('twofa') or {}
    passkeys = (user_doc or {}).get('passkeys') or []
    twofa_enabled = bool(twofa.get('secret') or twofa.get('secret_enc'))
    context = {
        'twofa_enabled': twofa_enabled,
        'twofa_last_verified': twofa.get('last_verified'),
        'twofa_enabled_at': twofa.get('enabled_at'),
        'passkeys': passkeys,
    }
    return render_template('settings/Security/Security_Setting.html', **context)
