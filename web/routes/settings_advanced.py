from flask import Blueprint, render_template, jsonify, request
from web.decorators import admin_required, login_required
from datetime import datetime, timedelta
import hashlib

try:
    from web.db_mongo import users_col, get_user_by_account, add_blacklist_entry, remove_blacklist_entry, is_blacklisted
except Exception:
    users_col = lambda: None  # type: ignore
    get_user_by_account = lambda account: None  # type: ignore
    add_blacklist_entry = lambda *a, **k: None  # type: ignore
    remove_blacklist_entry = lambda *a, **k: 0  # type: ignore
    is_blacklisted = lambda *a, **k: False  # type: ignore

bp = Blueprint('settings_advanced', __name__)

@bp.route('/settings/advanced')
@login_required
@admin_required
def advanced_home():
    """進階管理首頁 (管理員專用)"""
    return render_template('settings/advance_settings/manage_user_accounts.html')

@bp.route('/api/admin/users', methods=['GET'])
@login_required
@admin_required
def api_list_users():
    """列出使用者（分頁）。?page=&page_size="""
    page = max(1, int(request.args.get('page', 1)))
    page_size = min(100, max(1, int(request.args.get('page_size', 20))))
    skip = (page - 1) * page_size
    search = request.args.get('search','').strip()
    col = users_col()
    query = {}
    if search:
        query = {'$or': [
            {'account': {'$regex': search, '$options': 'i'}},
            {'email': {'$regex': search, '$options': 'i'}},
            {'discord.username': {'$regex': search, '$options': 'i'}},
            {'discord.id': {'$regex': search}}
        ]}
    # PyMongo Collection 不支援布林運算；需顯式與 None 比較
    total = col.count_documents(query) if col is not None else 0
    docs = []
    if col is not None:
        for d in col.find(query, {'password_hash': 0}).sort('created_at', -1).skip(skip).limit(page_size):
            d['_id'] = str(d['_id'])
            # 即時黑名單標記
            try:
                if is_blacklisted(discord_id=(d.get('discord') or {}).get('id'), account=d.get('account')):
                    d['blacklisted'] = True
            except Exception:
                pass
            docs.append(d)
    return jsonify({'page': page, 'page_size': page_size, 'total': total, 'items': docs, 'search': search})

@bp.route('/api/admin/users/<account>', methods=['GET'])
@login_required
@admin_required
def api_user_detail(account):
    doc = get_user_by_account(account)
    if not doc:
        return jsonify({'error': 'not_found'}), 404
    doc['_id'] = str(doc['_id'])
    doc.pop('password_hash', None)
    try:
        doc['blacklisted'] = is_blacklisted(discord_id=(doc.get('discord') or {}).get('id'), account=account)
    except Exception:
        pass
    return jsonify(doc)

@bp.route('/api/admin/users/<account>/reset_password', methods=['POST'])
@login_required
@admin_required
def api_reset_password(account):
    data = request.get_json(silent=True) or {}
    new_password = data.get('new_password')
    gen_temp = False
    if not new_password:
        import random, string
        pool = string.ascii_letters + string.digits
        new_password = ''.join(random.choice(pool) for _ in range(12))
        gen_temp = True
    doc = get_user_by_account(account)
    if not doc:
        return jsonify({'error': 'not_found', 'message': '使用者不存在'}), 404
    pw_hash = hashlib.sha256(new_password.encode()).hexdigest()
    users_col().update_one({'account': account}, {'$set': {'password_hash': pw_hash, 'updated_at': datetime.utcnow().isoformat()}})
    # 若使用者有綁定 Discord，透過通知佇列發送新密碼 (不檢查偏好，屬於安全性通知)
    dm_queued = False
    try:
        discord_id = (doc.get('discord') or {}).get('id')
        if discord_id:
            # 安全類別通知；內容包含新密碼。建議使用者登入後自行修改。
            msg = f"您的帳號密碼已被管理員重置。新密碼：{new_password} \n請盡快登入並在設定中修改為您自己的密碼。若非您本人操作請回報管理員。"
            dm_queued = enqueue_notify(str(discord_id), msg, category='password_reset') if 'enqueue_notify' in globals() else False
    except Exception:
        pass  # 若通知失敗不影響主要流程
    return jsonify({'ok': True, 'account': account, 'generated': gen_temp, 'new_password': new_password if gen_temp else None, 'dm_queued': dm_queued})

@bp.route('/api/admin/users/<account>/ban', methods=['POST'])
@login_required
@admin_required
def api_ban_user(account):
    data = request.get_json(silent=True) or {}
    reason = data.get('reason') or 'No reason provided'
    doc = get_user_by_account(account)
    if not doc:
        return jsonify({'error': 'not_found', 'message': '使用者不存在'}), 404
    if doc.get('is_admin'):
        return jsonify({'error': 'forbidden', 'message': '無法封鎖管理員帳號'}), 400
    discord_id = (doc.get('discord') or {}).get('id')
    users_col().update_one({'account': account}, {'$set': {'banned': True, 'banned_reason': reason, 'banned_at': datetime.utcnow().isoformat()}})
    # 黑名單紀錄
    add_blacklist_entry(discord_id=discord_id, account=account, reason=reason, banned_by='admin')
    # 通知佇列（簡單暫存，可擴充成 queue）
    enqueue_notify(discord_id, f"您的帳號已被封鎖：{reason}")
    return jsonify({'ok': True, 'account': account, 'banned': True, 'blacklisted': True})

@bp.route('/api/admin/users/<account>', methods=['DELETE'])
@login_required
@admin_required
def api_delete_user(account):
    data = request.get_json(silent=True) or {}
    reason = data.get('reason') or 'No reason provided'
    col = users_col()
    doc = get_user_by_account(account)
    if not doc:
        return jsonify({'error': 'not_found', 'message': '使用者不存在'}), 404
    if doc.get('is_admin'):
        return jsonify({'error': 'forbidden', 'message': '無法刪除管理員帳號'}), 400
    discord_id = (doc.get('discord') or {}).get('id')
    col.update_one({'account': account}, {'$set': {'deleted': True, 'deleted_reason': reason, 'deleted_at': datetime.utcnow().isoformat()}})
    enqueue_notify(discord_id, f"您的帳號已被標記刪除：{reason}")
    return jsonify({'ok': True, 'account': account, 'deleted': True})

@bp.route('/api/admin/users/<account>/unban', methods=['POST'])
@login_required
@admin_required
def api_unban_user(account):
    doc = get_user_by_account(account)
    if not doc:
        return jsonify({'error': 'not_found'}), 404
    users_col().update_one({'account': account}, {'$set': {'banned': False}, '$unset': {'banned_reason': ''}})
    discord_id = (doc.get('discord') or {}).get('id')
    remove_blacklist_entry(discord_id=discord_id, account=account)
    enqueue_notify(discord_id, "您的帳號封鎖已解除。")
    return jsonify({'ok': True, 'account': account, 'unbanned': True})

@bp.route('/api/admin/users/<account>/undelete', methods=['POST'])
@login_required
@admin_required
def api_undelete_user(account):
    doc = get_user_by_account(account)
    if not doc:
        return jsonify({'error': 'not_found'}), 404
    users_col().update_one({'account': account}, {'$set': {'deleted': False}, '$unset': {'deleted_reason': '', 'deleted_at': ''}})
    discord_id = (doc.get('discord') or {}).get('id')
    enqueue_notify(discord_id, "您的帳號已恢復啟用。")
    return jsonify({'ok': True, 'account': account, 'undeleted': True})

# ===== Notification enqueue (Mongo 優先；回退記憶體佇列) =====
_notify_buffer: list[dict] = []  # fallback only
_notify_index_initialized = False

def _get_notify_col():
    try:  # 延遲導入避免啟動失敗
        from web.db_mongo import get_note_db
        col = get_note_db()['notifications_queue']
        global _notify_index_initialized
        if not _notify_index_initialized:
            try:
                # TTL 只針對存在 expire_at 的文件 (測試訊息)；正式訊息不含此欄位不會被刪
                col.create_index('status')
                col.create_index('created_at')  # 查詢/排序輔助
                col.create_index('expire_at', expireAfterSeconds=0)  # 立即根據日期到期
            except Exception as ie:  # pragma: no cover
                print('[notify] index init failed', ie)
            else:
                _notify_index_initialized = True
        return col
    except Exception:
        return None

def enqueue_notify(discord_id: str | None, message: str, category: str = 'general', test: bool = False):
    if not discord_id or not message:
        return False
    now = datetime.utcnow()
    col = _get_notify_col()
    doc = {
        'discord_id': str(discord_id),
        'message': message,
        'created_at': now.isoformat(),
        'created_dt': now,  # 方便未來需要 Date 查詢
        'status': 'pending',
        'category': category,
        'test': bool(test)
    }
    if test:
        # 測試訊息預設 1 小時後自動清理；可視需要調整
        doc['expire_at'] = now + timedelta(hours=1)
    if col is not None:
        try:
            col.insert_one(doc)
            return True
        except Exception:
            pass
    # fallback
    _notify_buffer.append({'discord_id': str(discord_id), 'message': message, 'ts': now, 'fallback': True})
    return True

@bp.route('/api/admin/notify/pull', methods=['GET'])
def pull_notifications():
    """供 bot 定期輪詢：最多一次取 50 筆，Mongo 優先；若無 Mongo 則使用記憶體佇列。
    回傳格式統一含: id (可能為 None, 若 fallback), discord_id, message, ts
    """
    col = _get_notify_col()
    now = datetime.utcnow().isoformat()
    items: list[dict] = []
    if col is not None:
        try:
            cursor = list(col.find({'status': 'pending'}).sort('created_at', 1).limit(50))
            if cursor:
                ids = [d['_id'] for d in cursor]
                col.update_many({'_id': {'$in': ids}}, {'$set': {'status': 'pulled', 'pulled_at': now}})
                for d in cursor:
                    items.append({
                        'id': str(d.get('_id')),
                        'discord_id': d.get('discord_id'),
                        'message': d.get('message'),
                        'ts': d.get('created_at'),
                        'test': d.get('test', False),
                        'category': d.get('category')
                    })
        except Exception as e:
            return jsonify({'error': 'mongo_error', 'message': str(e)}), 500
    else:
        # fallback in-memory
        global _notify_buffer
        items = _notify_buffer[:50]
        _notify_buffer = _notify_buffer[50:]
    return jsonify({'items': items})

@bp.route('/api/admin/notify/ack', methods=['POST'])
def ack_notifications():
    """Bot 傳回送達(或失敗)結果，供持久化狀態更新。 body: { delivered:[id], failed:[id] }"""
    col = _get_notify_col()
    if col is None:
        return jsonify({'error': 'no_persistent_queue'}), 400
    data = (request.get_json(silent=True) or {})
    delivered = data.get('delivered') or []
    failed = data.get('failed') or []
    from bson import ObjectId
    now = datetime.utcnow().isoformat()
    updated = {'delivered': 0, 'failed': 0}
    if delivered:
        try:
            col.update_many({'_id': {'$in': [ObjectId(i) for i in delivered]}}, {'$set': {'status': 'delivered', 'delivered_at': now}})
            updated['delivered'] = len(delivered)
        except Exception:
            pass
    if failed:
        try:
            col.update_many({'_id': {'$in': [ObjectId(i) for i in failed]}}, {'$set': {'status': 'failed', 'failed_at': now}})
            updated['failed'] = len(failed)
        except Exception:
            pass
    return jsonify({'ok': True, 'updated': updated})
