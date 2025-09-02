from datetime import datetime
from flask import Blueprint, render_template, request, session, redirect, url_for, jsonify
import re

bp = Blueprint('pay_service', __name__, url_prefix='/pay')

try:
    from web.db_mongo import payments_col
except Exception:  # pragma: no cover
    def payments_col():
        raise RuntimeError('Mongo not configured')


def ensure_db():
    """保留舊介面 (已改用 Mongo，無動作)"""
    return

def _mongo_query(base_filter: dict, skip: int, limit: int, sort_desc: bool = True, fuzzy: str | None = None):
    """執行 Mongo 查詢並回傳 (records, total)。支援簡單模糊搜尋。"""
    try:
        col = payments_col()
        query = dict(base_filter)
        if fuzzy:
            # 模糊同時匹配 order_no / user_account / user_id (discord)
            regex = {'$regex': re.escape(fuzzy), '$options': 'i'}
            query['$or'] = query.get('$or', []) + [
                {'order_no': regex},
                {'meta.user_account': regex},
                {'user_id': regex},
            ]
        sort_dir = -1 if sort_desc else 1
        cursor = col.find(query).sort('created_at', sort_dir).skip(skip).limit(limit)
        records = []
        for doc in cursor:
            meta = doc.get('meta') or {}
            records.append({
                'order_no': doc.get('order_no'),
                'user_account': meta.get('user_account'),
                'discord_id': doc.get('user_id'),
                'amount': doc.get('amount'),
                'status': doc.get('status'),
                'gateway': doc.get('provider'),
                'created_at': doc.get('created_at'),
                'updated_at': doc.get('updated_at'),
            })
        total = col.count_documents(query)
        return records, total
    except Exception:
        return [], 0


@bp.route('/history', methods=['GET'])
def payment_history():
    """Unified payment history for all gateways.

    Access rules:
    - Normal user: only own records (user_account or discord_id matches session)
    - Admin: can view all and filter.

    Query params:
      q          fuzzy search (order_no/user_account/discord_id)
      status     comma separated statuses
    gateway    gateway name (icashpay/paypal/payuni)
      user       filter by user_account (admin)
      discord    filter by discord_id (admin)
      date_from  YYYY-MM-DD inclusive
      date_to    YYYY-MM-DD inclusive
      page       page number (1-based)
      size       page size (<=200)
    """
    # SQLite 已移除，不再呼叫 ensure_db
    is_admin = bool(session.get('is_admin'))
    user_account = session.get('user_id') or session.get('username')
    discord_id = session.get('discord_id')

    if not (user_account or discord_id) and not is_admin:
        return redirect(url_for('auth.login', message='請先登入以查看付款紀錄'))

    # 參數解析
    q = (request.args.get('q') or '').strip()
    status_param = (request.args.get('status') or '').strip()
    statuses = [s.strip().lower() for s in status_param.split(',') if s.strip()] if status_param else []
    gateway = (request.args.get('gateway') or '').strip().lower()
    f_user = (request.args.get('user') or '').strip()
    f_discord = (request.args.get('discord') or '').strip()
    date_from = (request.args.get('date_from') or '').strip()
    date_to = (request.args.get('date_to') or '').strip()
    try:
        page = max(1, int(request.args.get('page', '1')))
    except ValueError:
        page = 1
    try:
        size = int(request.args.get('size', '20'))
    except ValueError:
        size = 20
    size = max(1, min(size, 200))
    offset = (page - 1) * size

    mongo_filter = {}
    if not is_admin:
        or_list = []
        if user_account:
            or_list.append({'meta.user_account': user_account})
        if discord_id:
            or_list.append({'user_id': str(discord_id)})
        if or_list:
            mongo_filter['$or'] = or_list
    else:
        if f_user:
            mongo_filter['meta.user_account'] = f_user
        if f_discord:
            mongo_filter['user_id'] = f_discord
    if statuses:
        mongo_filter['status'] = {'$in': statuses}
    if gateway:
        mongo_filter['provider'] = gateway
    if date_from or date_to:
        rng = {}
        if date_from:
            rng['$gte'] = date_from
        if date_to:
            rng['$lte'] = date_to + 'T23:59:59'
        mongo_filter['created_at'] = rng

    mongo_records, total = _mongo_query(mongo_filter, skip=offset, limit=size, fuzzy=q or None)
    total_pages = (total + size - 1) // size if size else 1

    return render_template(
        'pay/payment_history.html',
        records=mongo_records,
        page=page,
        size=size,
        total=total,
        total_pages=total_pages,
        is_admin=is_admin,
        filters={
            'q': q,
            'status': status_param,
            'gateway': gateway,
            'user': f_user,
            'discord': f_discord,
            'date_from': date_from,
            'date_to': date_to,
        }
    )


@bp.route('/history.json', methods=['GET'])
def payment_history_json():
    """JSON API version for automation or future SPA.
    Same query params as /history.
    """
    # SQLite 已移除
    is_admin = bool(session.get('is_admin'))
    user_account = session.get('user_id') or session.get('username')
    discord_id = session.get('discord_id')
    if not (user_account or discord_id) and not is_admin:
        return jsonify({'ok': False, 'message': 'auth_required'}), 401

    q = (request.args.get('q') or '').strip()
    status_param = (request.args.get('status') or '').strip()
    statuses = [s.strip().lower() for s in status_param.split(',') if s.strip()] if status_param else []
    gateway = (request.args.get('gateway') or '').strip().lower()
    f_user = (request.args.get('user') or '').strip()
    f_discord = (request.args.get('discord') or '').strip()
    date_from = (request.args.get('date_from') or '').strip()
    date_to = (request.args.get('date_to') or '').strip()
    try:
        page = max(1, int(request.args.get('page', '1')))
    except ValueError:
        page = 1
    try:
        size = int(request.args.get('size', '50'))
    except ValueError:
        size = 50
    size = max(1, min(size, 500))
    offset = (page - 1) * size

    mongo_filter = {}
    if not is_admin:
        or_list = []
        if user_account:
            or_list.append({'meta.user_account': user_account})
        if discord_id:
            or_list.append({'user_id': str(discord_id)})
        if or_list:
            mongo_filter['$or'] = or_list
    else:
        if f_user:
            mongo_filter['meta.user_account'] = f_user
        if f_discord:
            mongo_filter['user_id'] = f_discord
    if statuses:
        mongo_filter['status'] = {'$in': statuses}
    if gateway:
        mongo_filter['provider'] = gateway
    # 模糊搜尋交由 _mongo_query fuzzy 參數處理
    if date_from or date_to:
        rng = {}
        if date_from:
            rng['$gte'] = date_from
        if date_to:
            rng['$lte'] = date_to + 'T23:59:59'
        mongo_filter['created_at'] = rng
    mongo_records, total = _mongo_query(mongo_filter, skip=offset, limit=size, fuzzy=q or None)
    total_pages = (total + size - 1) // size if size else 1
    return jsonify({'ok': True, 'page': page, 'size': size, 'total': total, 'total_pages': total_pages, 'records': mongo_records})

@bp.route('/history_audit.json', methods=['GET'])
def payment_history_audit():
    """(Mongo 單源) 回傳最近 N 筆付款摘要，供管理員快速審視。"""
    is_admin = bool(session.get('is_admin'))
    if not is_admin:
        return jsonify({'ok': False, 'message': 'forbidden'}), 403
    try:
        cursor = payments_col().find({}, {'order_no':1,'status':1,'provider':1,'created_at':1}).sort('created_at', -1).limit(200)
        items = []
        for d in cursor:
            items.append({
                'order_no': d.get('order_no'),
                'status': d.get('status'),
                'gateway': d.get('provider'),
                'created_at': d.get('created_at'),
            })
        return jsonify({'ok': True, 'count': len(items), 'records': items})
    except Exception as e:
        return jsonify({'ok': False, 'message': str(e)}), 500
