from flask import Blueprint, render_template, request, jsonify
from datetime import datetime, timedelta
import re
from web.routes.auth_admin import admin_required
from web.db_mongo import get_note_db, get_next_sequence
import os, hmac, hashlib, base64, json, time

bp = Blueprint('admin_reports', __name__)

# ================ Mongo 輔助 ================

def reports_col():
    return get_note_db()['reports']

def ensure_report_doc_structure(doc: dict):
    """統一輸出結構，模擬原 SQLite 欄位 (id 作為 id_sql)。"""
    if not doc: return None
    return {
        'id': doc.get('id_sql') or doc.get('_id'),
        'report_id': doc.get('report_id'),
        'reporter_id': doc.get('reporter_id'),
        'reporter': doc.get('reporter'),
        'reported_id': doc.get('reported_id'),
        'reported_user': doc.get('reported_user'),
        'type': doc.get('type'),
        'content': doc.get('content'),
        'status': doc.get('status', 'pending'),
        'created_at': doc.get('created_at'),
        'updated_at': doc.get('updated_at'),
        'handled_by': doc.get('handled_by'),
        'notes': doc.get('notes'),
        'evidences': doc.get('evidences') or []
    }

def parse_date(date_str: str, end: bool = False):
    try:
        if not date_str:
            return None
        # 支援只輸入日期 (YYYY-MM-DD)
        if re.match(r'^\d{4}-\d{2}-\d{2}$', date_str):
            if end:
                # 結束日期 -> 當天 23:59:59
                return datetime.fromisoformat(date_str) + timedelta(days=1) - timedelta(microseconds=1)
            return datetime.fromisoformat(date_str)
        # 直接用 fromisoformat 嘗試
        return datetime.fromisoformat(date_str)
    except Exception:  # pragma: no cover
        return None

@bp.route('/query-reports')
def query_reports():
    """（簡易）列出所有報告，僅供除錯。"""
    docs = list(reports_col().find().sort('created_at', -1).limit(500))
    return jsonify([ensure_report_doc_structure(d) for d in docs])

@bp.route('/admin', strict_slashes=False)
@admin_required
def admin_dashboard():
    return render_template('admin.html')

@bp.route('/admin/reports')
@admin_required
def admin_reports_page():
    page = request.args.get('page', 1, type=int)
    status = request.args.get('status', '').strip()
    report_type = request.args.get('type', '').strip()
    date_from_raw = request.args.get('from', '').strip()
    date_to_raw = request.args.get('to', '').strip()
    search = request.args.get('search', '').strip()

    per_page = 10
    filters = {}
    if status:
        filters['status'] = status
    if report_type:
        filters['type'] = report_type

    # 日期過濾 (created_at ISO 字串 or datetime)
    date_filter = {}
    dt_from = parse_date(date_from_raw) if date_from_raw else None
    dt_to = parse_date(date_to_raw, end=True) if date_to_raw else None
    if dt_from:
        date_filter['$gte'] = dt_from.isoformat()
    if dt_to:
        date_filter['$lte'] = dt_to.isoformat()
    if date_filter:
        filters['created_at'] = date_filter

    # 搜尋 (reported_user / reporter / content LIKE)
    if search:
        regex = {'$regex': re.escape(search), '$options': 'i'}
        filters['$or'] = [
            {'reported_user': regex},
            {'reporter': regex},
            {'content': regex}
        ]

    col = reports_col()
    total_reports = col.count_documents(filters) if filters else col.estimated_document_count()
    pending_reports = col.count_documents({'status': 'pending'})

    skip = (page - 1) * per_page
    cursor = col.find(filters).sort('created_at', -1).skip(skip).limit(per_page)
    docs = list(cursor)
    reports = [ensure_report_doc_structure(d) for d in docs]
    total_pages = (total_reports + per_page - 1) // per_page if total_reports else 1

    return render_template(
        'admin/reports.html',
        reports=reports,
        total_reports=total_reports,
        pending_reports=pending_reports,
        pages=total_pages,
        current_page=page,
        status=status,
        type=report_type,
        date_from=date_from_raw,
        date_to=date_to_raw,
        search=search
    )

@bp.route('/admin/reports/data')
@admin_required
def admin_reports_data():
    search_query = request.args.get('search', '').strip()
    col = reports_col()
    q = {}
    if search_query:
        regex = {'$regex': re.escape(search_query), '$options': 'i'}
        q['$or'] = [
            {'report_id': regex},
            {'reporter_id': regex},
            {'reported_id': regex}
        ]
    docs = list(col.find(q).sort('created_at', -1).limit(500))
    return jsonify([ensure_report_doc_structure(d) for d in docs])

@bp.route('/admin/reports/<int:report_id>', methods=['GET','DELETE'])
@admin_required
def admin_report_details(report_id: int):
    col = reports_col()
    if request.method == 'DELETE':
        res = col.delete_one({'id_sql': report_id})
        if res.deleted_count == 0:
            return jsonify({'error': 'Report not found'}), 404
        return jsonify({'success': True, 'deleted_id': report_id})
    doc = col.find_one({'id_sql': report_id}) or col.find_one({'report_id': str(report_id)})
    if not doc:
        return jsonify({'error': 'Report not found'}), 404
    return jsonify(ensure_report_doc_structure(doc))

# ================ 新增 / 更新 / 狀態變更 API ================

VALID_STATUSES = { 'pending', 'in_progress', 'resolved', 'dismissed' }

# ================ 附件 (Cloudflare R2) ================
@bp.route('/admin/reports/upload-init', methods=['POST'])
@admin_required
def report_upload_init():
    """取得直傳 R2 的 presigned POST。body: { filename, content_type?, max_size? }"""
    from Userfile.cloudflare.storage_cloudflare import create_presigned_post, R2NotConfigured
    data = request.json or {}
    filename = data.get('filename') or 'file.bin'
    try:
        presigned = create_presigned_post(
            filename=filename,
            content_type=data.get('content_type'),
            max_size=min(int(data.get('max_size') or 5_000_000), 50_000_000)
        )
        return jsonify({
            'key': presigned.key,
            'url': presigned.url,
            'fields': presigned.fields,
            'public_url': presigned.public_url,
            'expires_in': presigned.expires_in
        })
    except R2NotConfigured as e:
        return jsonify({'error': str(e)}), 400
    except Exception as e:  # pragma: no cover
        return jsonify({'error': str(e)}), 500

@bp.route('/admin/reports/<int:report_id>/attach', methods=['POST'])
@admin_required
def report_attach_file(report_id: int):
    """在完成上傳後，將檔案 metadata 附加到報告。 body: { key, original_name, content_type, size, public_url? }"""
    col = reports_col()
    doc = col.find_one({'id_sql': report_id})
    if not doc:
        return jsonify({'error': 'Report not found'}), 404
    data = request.json or {}
    key = data.get('key')
    if not key:
        return jsonify({'error': 'key required'}), 400
    evidence_entry = {
        'kind': 'file',
        'storage': 'r2',
        'key': key,
        'original_name': data.get('original_name'),
        'content_type': data.get('content_type'),
        'size': data.get('size'),
        'public_url': data.get('public_url'),
        'uploaded_at': datetime.utcnow().isoformat()
    }
    col.update_one({'id_sql': report_id}, { '$push': { 'evidences': evidence_entry }, '$set': { 'updated_at': datetime.utcnow().isoformat() } })
    updated = col.find_one({'id_sql': report_id})
    return jsonify({'success': True, 'evidence': evidence_entry, 'report': ensure_report_doc_structure(updated)})

@bp.route('/admin/reports/<int:report_id>/evidences', methods=['GET'])
@admin_required
def list_report_evidences(report_id: int):
    col = reports_col()
    doc = col.find_one({'id_sql': report_id})
    if not doc:
        return jsonify({'error': 'Report not found'}), 404
    return jsonify({'evidences': doc.get('evidences') or []})

@bp.route('/admin/reports/<int:report_id>/evidences/<int:index>', methods=['DELETE'])
@admin_required
def delete_report_evidence(report_id: int, index: int):
    col = reports_col()
    doc = col.find_one({'id_sql': report_id})
    if not doc:
        return jsonify({'error': 'Report not found'}), 404
    evidences = doc.get('evidences') or []
    if index < 0 or index >= len(evidences):
        return jsonify({'error': 'Evidence index out of range'}), 400
    ev = evidences[index]
    # 先刪 R2 物件（忽略失敗）
    if ev.get('storage') == 'r2' and ev.get('key'):
        try:
            from Userfile.cloudflare.storage_cloudflare import delete_object
            delete_object(ev['key'])
        except Exception:
            pass
    evidences.pop(index)
    col.update_one({'id_sql': report_id}, {'$set': {'evidences': evidences, 'updated_at': datetime.utcnow().isoformat()}})
    return jsonify({'success': True, 'deleted_index': index, 'remaining': evidences})

@bp.route('/admin/reports/<int:report_id>/evidences/<int:index>/download', methods=['GET'])
@admin_required
def presign_report_evidence_download(report_id: int, index: int):
    col = reports_col()
    doc = col.find_one({'id_sql': report_id})
    if not doc:
        return jsonify({'error': 'Report not found'}), 404
    evidences = doc.get('evidences') or []
    if index < 0 or index >= len(evidences):
        return jsonify({'error': 'Evidence index out of range'}), 400
    ev = evidences[index]
    if ev.get('storage') != 'r2' or not ev.get('key'):
        return jsonify({'error': 'Evidence not downloadable'}), 400
    try:
        from Userfile.cloudflare.storage_cloudflare import generate_presigned_get
        url = generate_presigned_get(ev['key'], expires_in=300)
        return jsonify({'url': url})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@bp.route('/admin/reports/<int:report_id>/evidences/<int:index>/worker-download-token', methods=['POST'])
@admin_required
def issue_report_evidence_download_token(report_id: int, index: int):
    """改用 Worker 下載：簽發一個只包含 report_id 的 token，前端可組合 key 呼叫 Worker /download?key=..."""
    col = reports_col()
    doc = col.find_one({'id_sql': report_id})
    if not doc:
        return jsonify({'error':'Report not found'}), 404
    evidences = doc.get('evidences') or []
    if index < 0 or index >= len(evidences):
        return jsonify({'error':'Evidence index out of range'}), 400
    ev = evidences[index]
    if ev.get('storage') != 'r2' or not ev.get('key'):
        return jsonify({'error':'Not R2 evidence'}), 400
    exp = int(time.time()) + 300
    payload = {'report_id': report_id, 'user_id':'admin', 'exp': exp, 'scope':'report'}
    try:
        token = _sign_worker_payload(payload)
    except Exception as e:
        return jsonify({'error': f'token_sign_failed: {e}'}), 500
    worker_base = os.getenv('WORKER_FILE_BASE_URL') or os.getenv('WORKER_URL') or ''
    download_base = worker_base.rstrip('/') + '/download' if worker_base else '/worker/download'
    return jsonify({'token': token, 'expires': exp, 'download_url': f"{download_base}?key={ev['key']}", 'key': ev['key']})

@bp.route('/admin/reports', methods=['POST'])
@admin_required
def create_report():
    """建立一筆新的檢舉/報告資料 (後台手動建立或測試用)。"""
    try:
        data = request.json or {}
        required = ['type', 'content']
        for f in required:
            if not data.get(f):
                return jsonify({'error': f'missing field: {f}'}), 400
        now = datetime.utcnow().isoformat()
        doc = {
            'id_sql': get_next_sequence('reports'),  # 整數序號
            'report_id': data.get('report_id') or f"R{int(datetime.utcnow().timestamp())}{str(get_next_sequence('report_tokens'))}",
            'reporter_id': data.get('reporter_id'),
            'reporter': data.get('reporter'),
            'reported_id': data.get('reported_id'),
            'reported_user': data.get('reported_user'),
            'type': data.get('type'),
            'content': data.get('content'),
            'status': data.get('status') if data.get('status') in VALID_STATUSES else 'pending',
            'created_at': now,
            'updated_at': now,
            'handled_by': data.get('handled_by'),
            'notes': data.get('notes')
        }
        reports_col().insert_one(doc)
        return jsonify({'success': True, 'report': ensure_report_doc_structure(doc)}), 201
    except Exception as e:  # pragma: no cover
        return jsonify({'error': str(e)}), 500

@bp.route('/admin/reports/<int:report_id>', methods=['PUT'])
@admin_required
def update_report(report_id: int):
    """更新報告的可編輯欄位 (type, content, notes, reported_user, status)。"""
    try:
        data = request.json or {}
        col = reports_col()
        doc = col.find_one({'id_sql': report_id})
        if not doc:
            return jsonify({'error': 'Report not found'}), 404
        updates = {}
        for f in ['type', 'content', 'notes', 'reported_user', 'handled_by']:
            if f in data and data[f] is not None:
                updates[f] = data[f]
        if 'status' in data:
            new_status = data['status']
            if new_status not in VALID_STATUSES:
                return jsonify({'error': f'invalid status: {new_status}'}), 400
            updates['status'] = new_status
            if new_status in ('resolved', 'dismissed'):
                updates.setdefault('resolved_at', datetime.utcnow().isoformat())
        if not updates:
            return jsonify({'error': 'no updatable fields'}), 400
        updates['updated_at'] = datetime.utcnow().isoformat()
        col.update_one({'id_sql': report_id}, {'$set': updates})
        doc.update(updates)
        return jsonify({'success': True, 'report': ensure_report_doc_structure(doc)})
    except Exception as e:  # pragma: no cover
        return jsonify({'error': str(e)}), 500

@bp.route('/admin/reports/<int:report_id>/status', methods=['PATCH'])
@admin_required
def change_report_status(report_id: int):
    """僅更新報告狀態與處理資訊。"""
    try:
        data = request.json or {}
        new_status = data.get('status')
        if new_status not in VALID_STATUSES:
            return jsonify({'error': 'invalid status'}), 400
        col = reports_col()
        doc = col.find_one({'id_sql': report_id})
        if not doc:
            return jsonify({'error': 'Report not found'}), 404
        updates = {
            'status': new_status,
            'updated_at': datetime.utcnow().isoformat(),
        }
        if 'handled_by' in data:
            updates['handled_by'] = data['handled_by']
        if 'notes' in data:
            updates['notes'] = data['notes']
        if new_status in ('resolved', 'dismissed'):
            updates['resolved_at'] = datetime.utcnow().isoformat()
        col.update_one({'id_sql': report_id}, {'$set': updates})
        doc.update(updates)
        return jsonify({'success': True, 'report': ensure_report_doc_structure(doc)})
    except Exception as e:  # pragma: no cover
        return jsonify({'error': str(e)}), 500

# ================ Worker Token 發放 (改用 Worker 直傳/下載) ================
def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip('=')

def _sign_worker_payload(payload: dict) -> str:
    secret = os.getenv('UPLOAD_HMAC_SECRET')
    if not secret:
        raise RuntimeError('UPLOAD_HMAC_SECRET not configured')
    payload_json = json.dumps(payload, separators=(',', ':'), ensure_ascii=False).encode()
    payload_b64 = _b64url(payload_json)
    sig = hmac.new(secret.encode(), payload_b64.encode(), hashlib.sha256).digest()
    return f"{payload_b64}.{_b64url(sig)}"

@bp.route('/admin/reports/upload-token', methods=['POST'])
@admin_required
def issue_report_upload_token():
    """簽發單次 (短效) Worker 上傳 token。 body:{ report_id, filename } -> { token, expires, worker_upload_url }
    前端拿 token 後對 Worker /upload 發送 multipart: file + report_id
    """
    data = request.json or {}
    report_id = data.get('report_id')
    filename = data.get('filename') or 'file.bin'
    if not report_id:
        return jsonify({'error':'report_id required'}), 400
    try:
        report_id_int = int(report_id)
    except Exception:
        return jsonify({'error':'invalid report_id'}), 400
    # 確認報告存在
    doc = reports_col().find_one({'id_sql': report_id_int})
    if not doc:
        return jsonify({'error':'Report not found'}), 404
    exp = int(time.time()) + 600  # 10 分鐘有效
    payload = {
        'report_id': report_id_int,
        'user_id': 'admin',  # 可改為 current_admin ID
        'exp': exp,
        'orig': filename,
        'scope': 'report'
    }
    try:
        token = _sign_worker_payload(payload)
    except Exception as e:
        return jsonify({'error': f'token_sign_failed: {e}'}), 500
    worker_base = os.getenv('WORKER_FILE_BASE_URL') or os.getenv('WORKER_URL') or ''
    upload_url = worker_base.rstrip('/') + '/upload' if worker_base else '/worker/upload'
    return jsonify({'token': token, 'expires': exp, 'upload_url': upload_url})