from flask import Blueprint, render_template, request, session
from flask import url_for, redirect  # 新增導向工具
import hashlib
from datetime import datetime
from web.decorators import login_required

"""變更密碼路由 (改寫為使用 MongoDB)

過去版本使用 SQLite users 資料表 (欄位 password)。
目前專案已全面改為 MongoDB，欄位名稱為 password_hash。
此路由改為：
1. 讀取 session['user_id'] 做為帳號 (account)
2. 使用 verify_user_password 驗證目前密碼 (與登入/註冊一致的 SHA256 雜湊)
3. 成功後以 users_col().update_one() 更新 password_hash 與 updated_at
"""

try:
    from web.db_mongo import users_col, verify_user_password
except Exception as e:  # pragma: no cover
    raise RuntimeError(f"無法匯入 Mongo 模組: {e}")

bp = Blueprint('change_password', __name__)

def hash_password(pw: str) -> str:
    return hashlib.sha256(pw.encode('utf-8')).hexdigest()

@bp.route('/change_password', methods=['GET', 'POST'])
@login_required
def change_password():
    if request.method == 'POST':
        current_password = (request.form.get('current_password') or '').strip()
        new_password = (request.form.get('new_password') or '').strip()
        confirm_password = (request.form.get('confirm_password') or '').strip()

        # 基本驗證
        if not current_password or not new_password or not confirm_password:
            return render_template('settings/Security/Security_Setting.html', error='請填寫所有欄位')
        if new_password != confirm_password:
            return render_template('settings/Security/Security_Setting.html', error='新密碼與確認密碼不符')
        if len(new_password) < 6:
            return render_template('settings/Security/Security_Setting.html', error='新密碼長度至少需 6 個字元')

        account = session.get('user_id') or session.get('account')
        if not account:
            return render_template('settings/Security/Security_Setting.html', error='尚未登入或 session 遺失')

        try:
            hashed_current = hash_password(current_password)
            user_doc = verify_user_password(account, hashed_current)
            if not user_doc:
                return render_template('settings/Security/Security_Setting.html', error='當前密碼不正確')

            new_hash = hash_password(new_password)
            users_col().update_one(
                {'account': account},
                {'$set': {'password_hash': new_hash, 'updated_at': datetime.utcnow().isoformat()}}
            )
            return render_template('settings/Security/Security_Setting.html', success='密碼已成功更新')
        except Exception as e:  # pragma: no cover
            print(f"[change_password] error: {e}")
            return render_template('settings/Security/Security_Setting.html', error='更新密碼時發生錯誤')

    # GET 時導向到統一的安全設定頁面 (包含變更密碼區塊)
    return redirect(url_for('security_settings.security_home') + '#section-password')