from flask import Blueprint, request, session, redirect, url_for, render_template
import requests
from web.decorators import login_required
from config import Config

# MongoDB helpers (透過 shim 匯入)
try:
    from web.db_mongo import (
        get_user_by_account,
        get_user_by_discord_id,
        users_col,
        payments_col,
    )
except Exception as e:
    # 若 Mongo 初始化失敗，稍後在 route 內會顯示錯誤
    print(f"[profile] Mongo 模組載入失敗: {e}")

bp = Blueprint('profile', __name__)

@bp.route('/profile')
@login_required
def profile():
    """Display the user profile and allow them to link their Discord account"""
    message = request.args.get('message')
    error = request.args.get('error')
    
    try:
        # 取得 session 中使用者識別
        account = session.get('user_id') or session.get('username')
        discord_id = session.get('discord_id')

        # 由帳號或 Discord ID 取得使用者
        user_doc = None
        if account:
            user_doc = get_user_by_account(account)
        if not user_doc and discord_id:
            user_doc = get_user_by_discord_id(discord_id)
        if not user_doc:
            return redirect(url_for('logout'))

        # 統一 user dict 格式 (flatten 常用欄位)
        user = dict(user_doc)
        user['username'] = user.get('account') or user.get('username')
        # 兼容舊模板預期的 discord_id 欄位
        user['discord_id'] = (user.get('discord') or {}).get('id') or discord_id
        discord_id = user['discord_id']

        # 若資料庫內已有 is_admin 直接放進 session (避免每次 API 查詢都要 Discord 角色)
        if user.get('is_admin'):
            session['is_admin'] = True
        
        # 嘗試拿 Discord API 額外資訊 (若已有 discord_id)
        if discord_id:
            try:
                headers = {
                    'Authorization': f'Bot {Config.DISCORD_TOKEN}',
                    'Content-Type': 'application/json'
                }
                resp = requests.get(f'https://discord.com/api/v9/users/{discord_id}', headers=headers)
                if resp.status_code == 200:
                    user['discord_info'] = resp.json()
                # 角色檢查 (若尚未標記 is_admin)
                if not user.get('is_admin') and getattr(Config, 'GUILD_ID', None):
                    m_resp = requests.get(f'https://discord.com/api/v9/guilds/{Config.GUILD_ID}/members/{discord_id}', headers=headers)
                    if m_resp.status_code == 200:
                        roles = m_resp.json().get('roles', [])
                        if any(r in Config.ADMIN_ROLE_IDS for r in roles):
                            user['is_admin'] = True
                            session['is_admin'] = True
            except Exception as e:
                print(f"[profile] 取得 Discord API 資料錯誤: {e}")
                user.setdefault('discord_info', None)
        
        # created_at timestamp (Mongo 已是 ISO 字串)
        user['created_at'] = user.get('created_at') or 'Unknown'

        # 取得付款紀錄 (Mongo) — 僅本人最近 10 筆
        payment_records = []
        payment_total = 0
        try:
            identifiers = set()
            if user.get('account'): identifiers.add(user['account'])
            if user.get('username'): identifiers.add(user['username'])
            if user.get('discord_id'): identifiers.add(str(user['discord_id']))

            or_list = []
            for ident in identifiers:
                # user_id 可能存 discord 或 account
                or_list.append({'user_id': ident})
                # meta.user_account 紀錄原帳號
                or_list.append({'meta.user_account': ident})
            mongo_filter = {'$or': or_list} if or_list else {}

            col = payments_col()
            cursor = col.find(mongo_filter, {
                'order_no': 1,
                'amount': 1,
                'status': 1,
                'provider': 1,
                'gateway': 1,  # 兼容若曾有此欄位
                'created_at': 1,
                'updated_at': 1,
                'meta.user_account': 1,
            }).sort('created_at', -1).limit(10)
            for doc in cursor:
                payment_records.append({
                    'order_no': doc.get('order_no') or (doc.get('_id') if isinstance(doc.get('_id'), str) else None),
                    'amount': doc.get('amount'),
                    'status': doc.get('status'),
                    'gateway': doc.get('provider') or doc.get('gateway'),
                    'created_at': doc.get('created_at'),
                    'updated_at': doc.get('updated_at'),
                    'user_account': (doc.get('meta') or {}).get('user_account')
                })
            if or_list:
                payment_total = col.count_documents(mongo_filter)
        except Exception as pe:
            print(f"[profile] Payment history fetch error: {pe}")

        return render_template(
            'account/profile.html',
            user=user,
            message=message,
            error=error,
            payment_records=payment_records,
            payment_total=payment_total,
        )
    
    except Exception as e:
        print(f"Profile error: {e}")
        return render_template('account/profile.html', error='獲取資料時發生錯誤', user={
            'username': session.get('user_id', 'Unknown User'),
            'is_admin': False
        })
    
    finally:
        pass