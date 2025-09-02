from flask import Blueprint, jsonify, request, render_template, redirect, url_for, session
from web.decorators import login_required
from bson import ObjectId

# 改用 MongoDB；若匯入失敗則提供兜底錯誤說明
try:  # pragma: no cover
    from web.db_mongo import users_col, voice_rooms_col
except Exception as e:  # 若 Mongo 初始化失敗，仍允許匯入模組，但在路由中回傳錯誤
    users_col = voice_rooms_col = None  # type: ignore
    _mongo_import_error = e
else:
    _mongo_import_error = None

bp = Blueprint('admin', __name__, url_prefix='/admin')

def _serialize_doc(doc: dict):
    """將 Mongo 文件轉為可 JSON 化 (轉換 _id / datetime / 內嵌 ObjectId)。"""
    if not isinstance(doc, dict):
        return doc
    out = {}
    for k, v in doc.items():
        if isinstance(v, ObjectId):
            out[k] = str(v)
        elif isinstance(v, list):
            out[k] = [str(x) if isinstance(x, ObjectId) else x for x in v]
        elif isinstance(v, dict):
            out[k] = _serialize_doc(v)
        else:
            out[k] = v
    if '_id' in out:
        out['id'] = out.pop('_id')
    return out

@bp.route('/users')
@login_required
def admin_users():
    """列出使用者 (MongoDB) - 支援簡易分頁與欄位選擇。
    Query Params:
      page(int>=1)  預設 1
      limit(int 1~200) 預設 50
      fields(comma separated) 例: account,email,is_admin
      q (模糊搜尋 account / email / display_name)
    """
    if users_col is None:
        return jsonify({'error': 'MongoDB 尚未初始化', 'detail': str(_mongo_import_error)}), 500

    page = max(1, int(request.args.get('page', 1)))
    limit = max(1, min(200, int(request.args.get('limit', 50))))
    fields_param = request.args.get('fields')
    q_text = (request.args.get('q') or '').strip()

    projection = None
    if fields_param:
        projection = {f.strip(): 1 for f in fields_param.split(',') if f.strip()}
        if projection:
            projection['_id'] = 1  # 確保 _id 仍被取回

    query = {}
    if q_text:
        # 以 OR 模糊查詢 (使用 $regex 不加 i 時依照原字元大小寫，可考慮加 re.IGNORECASE)
        query['$or'] = [
            {'account': {'$regex': q_text, '$options': 'i'}},
            {'email': {'$regex': q_text, '$options': 'i'}},
            {'display_name': {'$regex': q_text, '$options': 'i'}}
        ]

    skip = (page - 1) * limit
    cursor = users_col().find(query, projection).sort('created_at', -1).skip(skip).limit(limit)
    items = [_serialize_doc(d) for d in cursor]
    total = users_col().count_documents(query)
    return jsonify({
        'items': items,
        'page': page,
        'limit': limit,
        'total': total,
        'total_pages': (total + limit - 1) // limit,
        'query': q_text or None
    })

@bp.route('/voice-rooms')
@login_required
def admin_voice_rooms():
    """列出語音房資料 (MongoDB voice_rooms)。支援 guild_id 過濾。"""
    if voice_rooms_col is None:
        return jsonify({'error': 'MongoDB 尚未初始化', 'detail': str(_mongo_import_error)}), 500
    guild_id = request.args.get('guild_id')
    query = {'guild_id': guild_id} if guild_id else {}
    rooms = [_serialize_doc(d) for d in voice_rooms_col().find(query).sort('updated_at', -1).limit(500)]
    return jsonify({'items': rooms, 'count': len(rooms), 'guild_id': guild_id})

@bp.route('/<page>')
@login_required
def admin_page(page):
    if page in ['members', 'channels', 'roles', 'emojis', 'stickers', 'settings']:
        return render_template(f'admin/{page}.html')
    return render_template('404.html'), 404
