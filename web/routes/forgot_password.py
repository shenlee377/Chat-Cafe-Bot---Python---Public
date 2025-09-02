from flask import Blueprint, request, render_template, url_for, jsonify, session
import hashlib, secrets
from datetime import datetime, timedelta
import logging

# Mongo 匯入：使用現有使用者集合與 token 儲存機制
try:
    from web.db_mongo import users_col, upsert_user_token, get_user_by_account
except Exception as e:  # pragma: no cover
    raise RuntimeError(f"無法匯入 Mongo 模組: {e}")

bp = Blueprint('forgot_password', __name__)

@bp.route('/forgot_password', methods=['GET', 'POST'])
def forgot_password():
    """新版忘記密碼入口：
    - GET: 顯示兩種選項 (有綁 Discord / 無綁)。
    - POST: 用於『未綁定 Discord』流程，只回傳指引，不直接改密碼。
    """
    if request.method == 'POST':
        username_or_email = (request.form.get('username_or_email') or '').strip()
        if not username_or_email:
            return render_template('account/forgot_password.html', error='請輸入帳號或電子郵件')
        try:
            user_doc = users_col().find_one({'$or': [{'account': username_or_email}, {'email': username_or_email}]})
            if not user_doc:
                return render_template('account/forgot_password.html', error='找不到對應的帳號或電子郵件')
            # 僅顯示指引，實際人工處理
            account = user_doc.get('account')
            msg = f"已找到帳號 {account} 。請透過 Discord 私訊管理員，提供帳號/Email 以人工協助重設。"
            return render_template('account/forgot_password.html', success=msg)
        except Exception as e:
            logging.error(f"[forgot_password] lookup error: {e}")
            return render_template('account/forgot_password.html', error='查詢時發生錯誤，請稍後再試')
    return render_template('account/forgot_password.html')

@bp.route('/api/account/discord-reset', methods=['POST'])
def discord_reset_api():
    """生成臨時密碼並透過 Discord 私訊。
    流程擴充：
    1) 若已登入：沿用 session 中的 account。
    2) 若未登入：允許傳入 discord_id (純數字字串) 查找已綁定的使用者並重設其密碼。
       注意：此模式安全性較低，建議後續加上 rate limit / 額外驗證。
    傳入 JSON: {"discord_id": "123456789012345678"} (未登入情況下必填)
    """
    try:
        data = request.get_json(silent=True) or {}
        account = session.get('user_id')
        user_doc = None
        discord_id = None
        mode = 'session'

        if account:  # 已登入流程
            user_doc = users_col().find_one({'account': account})
            if not user_doc:
                return jsonify({'success': False, 'message': '找不到使用者資料'}), 404
            discord_info = user_doc.get('discord') or {}
            discord_id = discord_info.get('id')
            if not discord_id:
                return jsonify({'success': False, 'message': '此帳號尚未綁定 Discord'}), 400
        else:  # 未登入，允許以 discord_id 查找
            mode = 'discord_id'
            discord_id = (data.get('discord_id') or '').strip()
            if not discord_id:
                return jsonify({'success': False, 'message': '未登入，請輸入 Discord ID'}), 401
            if not discord_id.isdigit() or len(discord_id) < 15:
                return jsonify({'success': False, 'message': 'Discord ID 格式不正確'}), 400
            user_doc = users_col().find_one({'discord.id': discord_id})
            if not user_doc:
                return jsonify({'success': False, 'message': '找不到綁定該 Discord ID 的帳號'}), 404
            account = user_doc.get('account')

        # 產生臨時密碼並更新
        from bot.cogs.reset_password_cog import generate_temp_password
        temp_pw = generate_temp_password()
        pw_hash = hashlib.sha256(temp_pw.encode()).hexdigest()
        users_col().update_one({'account': account}, {'$set': {'password_hash': pw_hash, 'updated_at': datetime.utcnow().isoformat()}})

        # 發送 Discord 私訊：使用 bot.loop 以避免 Thread 上沒有事件迴圈的錯誤
        try:
            from shared_config import bot as shared_bot
            if not shared_bot:
                raise RuntimeError('Bot 尚未啟動，請稍後再試')
            from bot.cogs.reset_password_cog import send_temp_password
            import asyncio

            async def _do_send():
                await send_temp_password(shared_bot, discord_id, account, temp_pw)

            bot_loop = getattr(shared_bot, 'loop', None)
            if bot_loop and bot_loop.is_running():
                # 在 bot 的事件迴圈中排程
                bot_loop.create_task(_do_send())
            else:
                # 後備：自行建立短暫事件迴圈執行一次
                asyncio.run(_do_send())
        except Exception as dm_err:
            logging.error(f"DM 發送失敗: {dm_err}")
            return jsonify({'success': False, 'message': f'臨時密碼更新，但私訊失敗: {dm_err}'}), 500

        return jsonify({'success': True, 'mode': mode})
    except Exception as e:
        logging.error(f"discord_reset_api error: {e}")
        return jsonify({'success': False, 'message': '伺服器錯誤'}), 500