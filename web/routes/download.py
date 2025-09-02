import os
import time
import uuid
import logging
import hmac
import hashlib
import base64
from datetime import datetime, timedelta
import discord
from bson import ObjectId
from flask import Blueprint, render_template, request, redirect, url_for, session, flash, send_file, jsonify, Response, abort
from web.decorators import login_required
from io import BytesIO
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph
from reportlab.lib.styles import getSampleStyleSheet
from docx import Document
from docx.shared import Pt, RGBColor, Inches, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH
from werkzeug.utils import secure_filename
from shared_config import get_bot
from web.db_mongo import (
    get_note_by_sql_id,
    course_files_col,
    add_course_file
)
try:
    from bot.insights_provider import collect_server_insights
except Exception:
    collect_server_insights = None  # type: ignore
import traceback

try:
    from Userfile.cloudflare.storage_cloudflare import (
        upload_bytes as r2_upload_bytes,
        generate_presigned_get as r2_presigned_get,
        guess_content_type as r2_guess_content_type,
        R2NotConfigured
    )
    _R2_AVAILABLE = True
except Exception as _r2e:
    _R2_AVAILABLE = False
    _R2_IMPORT_ERR = _r2e

# 建立 Blueprint
download_bp = Blueprint('download', __name__, url_prefix='/files')

# 一次性預覽簽名 (HMAC)
ONE_TIME_SECRET = os.getenv('ONE_TIME_PREVIEW_SECRET') or os.getenv('UPLOAD_HMAC_SECRET') or 'dev-preview-secret'
def _sign_once(data: bytes) -> str:
    return base64.urlsafe_b64encode(hmac.new(ONE_TIME_SECRET.encode(), data, hashlib.sha256).digest()).decode().rstrip('=')

def generate_one_time_inline_url(key: str, mime: str, expires_in: int = 300) -> str:
    """產生一次性內嵌讀取 URL (僅 R2) 不需要使用者 session。"""
    exp = int(time.time()) + expires_in
    payload = f"{key}|{mime}|{exp}".encode()
    sig = _sign_once(payload)
    token = base64.urlsafe_b64encode(payload).decode().rstrip('=') + '.' + sig
    return url_for('download.one_time_preview', token=token, _external=True)

@download_bp.route('/one-time/<token>')
def one_time_preview(token: str):
    """一次性內嵌預覽 (inline) 只允許讀取指定 R2 物件；無授權則 403。"""
    if not _R2_AVAILABLE:
        abort(404)
    try:
        b64, sig = token.split('.', 1)
        payload = base64.urlsafe_b64decode(b64 + '==')  # padding 容錯
        if _sign_once(payload) != sig:
            abort(403)
        key, mime, exp_s = payload.decode().split('|', 2)
        if int(exp_s) < int(time.time()):
            abort(403)
        # 讀取 R2 物件串流
        from Userfile.cloudflare.storage_cloudflare import get_s3_client, R2_BUCKET
        s3 = get_s3_client()
        obj = s3.get_object(Bucket=R2_BUCKET, Key=key)
        body = obj['Body']
        def generate():
            while True:
                chunk = body.read(8192)
                if not chunk: break
                yield chunk
        return Response(generate(), headers={'Content-Type': mime, 'Content-Disposition': f"inline; filename=\"{os.path.basename(key)}\""})
    except Exception:
        abort(403)

# 檔案儲存路徑 (與 school_note.py 一致的計算方式，確保在容器/PaaS 環境可持久化)
current_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(os.path.dirname(current_dir))
DEFAULT_USERFILE_DIR = os.path.join(parent_dir, 'Userfile')
PERSIST_BASE = os.getenv('PERSIST_DIR') or ('/data' if os.path.isdir('/data') else DEFAULT_USERFILE_DIR)
STUST_DIR = os.path.join(PERSIST_BASE, 'stust')
FILES_STORAGE_PATH = os.path.join(STUST_DIR, 'course_files')
if not os.path.exists(FILES_STORAGE_PATH):
    try:
        os.makedirs(FILES_STORAGE_PATH, exist_ok=True)
    except Exception:
        pass

# 上傳附加檔案 (更新後 schema)
@download_bp.route('/upload/<int:note_id>', methods=['GET', 'POST'])
@login_required
def upload_file(note_id):
    """強制上傳至 R2；若 R2 不可用則返回錯誤 (避免 Office Online 無法取檔)。"""
    user_id = session['user_id']
    username = session['username']
    mdoc = get_note_by_sql_id(note_id)
    if not mdoc or mdoc.get('user_id') != user_id:
        flash('您沒有權限為此筆記上傳檔案', 'error')
        return redirect(url_for('school_note.my_notes'))
    title = mdoc.get('title')
    if request.method == 'GET':
        return render_template('School/upload_file.html', note_id=note_id, note_title=title)
    ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
    if 'file' not in request.files:
        msg='沒有選擇檔案';
        if ajax: return jsonify({'ok': False,'error': msg}),400
        flash(msg,'error'); return redirect(request.url)
    up_file = request.files['file']
    if up_file.filename == '':
        msg='沒有選擇檔案';
        if ajax: return jsonify({'ok': False,'error': msg}),400
        flash(msg,'error'); return redirect(request.url)
    description = request.form.get('description','')
    up_file.seek(0, os.SEEK_END); file_size=up_file.tell(); up_file.seek(0)
    if file_size>25*1024*1024:
        msg='檔案大小超過限制 (最大25MB)';
        if ajax: return jsonify({'ok': False,'error': msg}),400
        flash(msg,'error'); return redirect(request.url)
    original_name = secure_filename(up_file.filename) or 'upload'
    ext = os.path.splitext(original_name)[1].lower()
    allowed_extensions=['.pdf','.doc','.docx','.ppt','.pptx','.xls','.xlsx','.jpg','.jpeg','.png','.gif','.txt','.zip','.rar','.mp3','.wav','.m4a','.flac','.aac','.ogg','.oga','.mp4','.mov','.mkv','.avi','.webm']
    if ext not in allowed_extensions:
        msg='不支援的檔案類型';
        if ajax: return jsonify({'ok': False,'error': msg}),400
        flash(msg,'error'); return redirect(request.url)
    if not _R2_AVAILABLE:
        msg='R2 未設定，暫無法上傳附件';
        if ajax: return jsonify({'ok': False,'error': msg}),500
        flash(msg,'error'); return redirect(request.url)
    try:
        data = up_file.read(); up_file.seek(0)
        date_prefix = datetime.utcnow().strftime('%Y/%m/%d')
        stored_identifier = f"notes/{note_id}/{date_prefix}/{uuid.uuid4().hex}{ext}"
        content_type = r2_guess_content_type(original_name)
        ok = r2_upload_bytes(stored_identifier, data, content_type=content_type, acl='private')
        if not ok:
            raise RuntimeError('R2 上傳失敗 (函式回傳 False)')
        add_course_file(note_id, original_name, stored_identifier, file_type=content_type, file_size=file_size, description=description, uploaded_by=username, storage='r2')
        success_msg='檔案上傳成功！'
        if ajax:
            return jsonify({'ok': True,'message': success_msg,'storage':'r2','redirect': url_for('school_note.note_detail', note_id=note_id)})
        flash(success_msg,'success'); return redirect(url_for('school_note.note_detail', note_id=note_id))
    except Exception as e:
        msg=f'上傳失敗: {e}'
        if ajax: return jsonify({'ok': False,'error': msg}),500
        flash(msg,'error'); return redirect(request.url)

# 刪除附加檔案
@download_bp.route('/delete/<file_id>', methods=['DELETE', 'POST'])
@login_required
def delete_file(file_id):
    ajax = request.method == 'DELETE' or request.headers.get('X-Requested-With') == 'XMLHttpRequest'
    current_user = session.get('user_id')
    if not current_user:
        msg = '未登入'
        if ajax:
            return jsonify({'ok': False, 'error': msg}), 401
        flash(msg, 'error'); return redirect(url_for('auth.login'))
    fdoc = None
    try:
        from bson import ObjectId as _OID
        fdoc = course_files_col().find_one({'_id': _OID(file_id)})
    except Exception:
        fdoc = course_files_col().find_one({'stored_filename': file_id})
    if not fdoc:
        msg = '找不到檔案'
        if ajax:
            return jsonify({'ok': False, 'error': msg}), 404
        flash(msg, 'error'); return redirect(url_for('school_note.public_notes'))
    note_id = fdoc.get('note_id_sql')
    mnote = get_note_by_sql_id(note_id) if note_id is not None else None
    if not mnote:
        msg = '相關筆記不存在'
        if ajax:
            return jsonify({'ok': False, 'error': msg}), 404
        flash(msg, 'error'); return redirect(url_for('school_note.public_notes'))
    if mnote.get('user_id') != current_user:
        msg = '沒有權限刪除此附件'
        if ajax:
            return jsonify({'ok': False, 'error': msg}), 403
        flash(msg, 'error'); return redirect(url_for('school_note.note_detail', note_id=note_id))
    # 嘗試刪除實體
    storage_mode = fdoc.get('storage')
    stored_filename = fdoc.get('stored_filename')
    deleted_file = False
    if storage_mode == 'r2' and stored_filename and _R2_AVAILABLE:
        try:
            from Userfile.cloudflare.storage_cloudflare import delete_object
            delete_object(stored_filename)
            deleted_file = True
        except Exception:
            pass
    else:
        if stored_filename:
            path = os.path.join(FILES_STORAGE_PATH, stored_filename)
            if os.path.exists(path):
                try:
                    os.remove(path)
                    deleted_file = True
                except Exception:
                    pass
    # 刪除 DB 記錄
    course_files_col().delete_one({'_id': fdoc.get('_id')})
    msg = '附件已刪除' + (' (含檔案)' if deleted_file else '')
    if ajax:
        return jsonify({'ok': True, 'message': msg, 'file_id': file_id})
    flash(msg, 'success'); return redirect(url_for('school_note.note_detail', note_id=note_id))

# 下載檔案 (Mongo)
@download_bp.route('/download/<file_id>')
def download_file(file_id):
    """下載 / 預覽 附件並提供強制下載選項。
    Query:
      dl=1 或 disposition=attachment  -> 觸發強制下載
      disposition=inline              -> 嘗試瀏覽器內嵌 (圖片預設 inline)
      filename=xxx                    -> 覆寫下載檔名
    若儲存在 R2 則 proxy 串流; 若失敗回退 presigned redirect; 最後再回退本機。"""
    # 1. 讀取檔案紀錄
    try:
        fdoc = course_files_col().find_one({'_id': ObjectId(file_id)})
    except Exception:
        fdoc = None
    if not fdoc:
        fdoc = course_files_col().find_one({'stored_filename': file_id})
    if not fdoc:
        flash('找不到該檔案', 'error')
        return redirect(url_for('school_note.public_notes'))

    # 2. 權限檢查
    note_id = fdoc.get('note_id_sql') or fdoc.get('note_id')
    mnote = get_note_by_sql_id(note_id) if note_id is not None else None
    if not mnote:
        flash('找不到相關筆記', 'error')
        return redirect(url_for('school_note.public_notes'))
    owner_id = mnote.get('user_id')
    note_public = bool(mnote.get('is_public'))
    current_user = session.get('user_id')
    if not note_public and (not current_user or current_user != owner_id):
        flash('您沒有權限下載此檔案', 'error')
        return redirect(url_for('school_note.public_notes'))

    # 3. 取得檔名與來源
    stored_filename = fdoc.get('stored_filename') or fdoc.get('filename')
    original_filename = fdoc.get('original_filename') or stored_filename
    if not stored_filename:
        flash('檔案資訊不完整', 'error')
        return redirect(url_for('school_note.public_notes'))

    storage_mode = fdoc.get('storage')
    local_path = os.path.join(FILES_STORAGE_PATH, stored_filename) if stored_filename else None
    use_r2 = _R2_AVAILABLE and (
        storage_mode == 'r2' or (stored_filename and '/' in stored_filename and (not local_path or not os.path.exists(local_path)))
    )

    # 4. 判定 disposition
    req_disp = request.args.get('disposition')
    force_dl = request.args.get('dl') == '1'
    override_name = request.args.get('filename')
    final_name = override_name or original_filename or 'file'
    is_image = (fdoc.get('file_type') or '').startswith('image/') or any(final_name.lower().endswith(ext) for ext in ['.png','.jpg','.jpeg','.gif','.webp'])
    if not req_disp:
        req_disp = 'inline' if is_image and not force_dl else 'attachment'

    # 5. R2 串流
    if use_r2:
        try:
            from Userfile.cloudflare.storage_cloudflare import get_s3_client, R2_BUCKET
            s3 = get_s3_client()
            obj = s3.get_object(Bucket=R2_BUCKET, Key=stored_filename)
            body = obj['Body']
            content_type = obj.get('ContentType') or fdoc.get('file_type') or 'application/octet-stream'
            def generate():
                while True:
                    chunk = body.read(8192)
                    if not chunk:
                        break
                    yield chunk
            return Response(generate(), headers={
                'Content-Type': content_type,
                'Content-Disposition': f"{req_disp}; filename*=UTF-8''{final_name}"
            })
        except Exception as e:
            logging.error(f'R2 串流失敗: {e}')
            # 嘗試 presigned redirect
            try:
                url = r2_presigned_get(stored_filename, expires_in=600)
                return redirect(url)
            except Exception as e2:
                logging.error(f'R2 presigned 回退亦失敗: {e2}')

    # 6. 本機檔案
    if local_path and os.path.exists(local_path):
        return send_file(local_path, as_attachment=(req_disp=='attachment'), download_name=final_name)

    # 7. 遍歷回退
    if stored_filename:
        for root, _, files in os.walk(FILES_STORAGE_PATH):
            if stored_filename in files:
                return send_file(os.path.join(root, stored_filename), as_attachment=(req_disp=='attachment'), download_name=final_name)

    flash('檔案不存在或已被移除', 'error')
    return redirect(url_for('school_note.public_notes'))

# ================== 檔案預覽 ==================
@download_bp.route('/preview/<file_id>')
def preview_file(file_id):
    """提供統一預覽頁面 (PDF / 圖片 / 影音 / 純文字)。不直接回傳檔案內容，只渲染 viewer。
    對於 R2 私有物件：
      - 內嵌使用本站 /files/download/<id>?disposition=inline 流式代理 (已做權限檢查)
      - 若需要原生瀏覽器 PDF 控制，可嘗試產生短期 presigned URL (成功則 external_url)
    """
    # 1. 讀取檔案紀錄
    try:
        fdoc = course_files_col().find_one({'_id': ObjectId(file_id)})
    except Exception:
        fdoc = None
    if not fdoc:
        fdoc = course_files_col().find_one({'stored_filename': file_id})
    if not fdoc:
        flash('找不到檔案', 'error')
        return redirect(url_for('school_note.public_notes'))

    # 2. 權限檢查 (複用下載邏輯)
    note_id = fdoc.get('note_id_sql') or fdoc.get('note_id')
    mnote = get_note_by_sql_id(note_id) if note_id is not None else None
    if not mnote:
        flash('找不到相關筆記', 'error')
        return redirect(url_for('school_note.public_notes'))
    owner_id = mnote.get('user_id')
    note_public = bool(mnote.get('is_public'))
    current_user = session.get('user_id')
    if not note_public and (not current_user or current_user != owner_id):
        flash('您沒有權限檢視此附件', 'error')
        return redirect(url_for('school_note.public_notes'))

    original_filename = fdoc.get('original_filename') or fdoc.get('stored_filename') or 'file'
    content_type = fdoc.get('file_type') or ''
    stored_filename = fdoc.get('stored_filename')
    storage_mode = fdoc.get('storage') or 'local'

    # 類型判斷
    lower_name = original_filename.lower()
    is_image = content_type.startswith('image/') or any(lower_name.endswith(ext) for ext in ('.png','.jpg','.jpeg','.gif','.webp','.bmp','.svg'))
    is_pdf = content_type == 'application/pdf' or lower_name.endswith('.pdf')
    is_audio = content_type.startswith('audio/') or any(lower_name.endswith(ext) for ext in ('.mp3','.wav','.m4a','.flac','.aac','.ogg','.oga'))
    is_video = content_type.startswith('video/') or any(lower_name.endswith(ext) for ext in ('.mp4','.mov','.mkv','.avi','.webm'))
    is_text = (content_type.startswith('text/') or any(lower_name.endswith(ext) for ext in ('.txt','.md','.log','.csv','.json','.py','.js','.css','.html'))) and not (is_image or is_pdf or is_audio or is_video)
    is_archive = any(lower_name.endswith(ext) for ext in ('.zip', '.rar')) and not (is_image or is_pdf or is_audio or is_video or is_text)
    is_office_doc = any(lower_name.endswith(ext) for ext in ('.doc', '.docx'))
    is_office_sheet = any(lower_name.endswith(ext) for ext in ('.xls', '.xlsx'))
    is_office_ppt = any(lower_name.endswith(ext) for ext in ('.ppt', '.pptx'))
    is_office = (is_office_doc or is_office_sheet or is_office_ppt) and not (is_pdf or is_text)

    inline_url = url_for('download.download_file', file_id=str(fdoc.get('_id') or file_id), disposition='inline')

    external_url = None
    presigned_error = None
    archive_entries = []
    archive_error = None
    office_text = None
    office_viewer_url = None
    # 對 PDF 或大型檔案可試著給瀏覽器直接取用的 presigned (若為 R2)
    if storage_mode == 'r2' and _R2_AVAILABLE and (is_pdf or is_video or is_audio or is_image or is_office):
        try:
            external_url = r2_presigned_get(stored_filename, expires_in=300)
        except Exception as e:
            presigned_error = str(e)

    # Office 文件內容擷取 (限制檔案大小 < 8MB 以避免耗時)
    if is_office and (fdoc.get('file_size') or 0) < 12 * 1024 * 1024:  # 放寬限制至 12MB 並截斷文字長度
        file_bytes = None
        try:
            if storage_mode == 'r2' and _R2_AVAILABLE:
                from Userfile.cloudflare.storage_cloudflare import get_s3_client, R2_BUCKET
                s3 = get_s3_client()
                obj = s3.get_object(Bucket=R2_BUCKET, Key=stored_filename)
                file_bytes = obj['Body'].read()
            else:
                # 本機
                current_dir = os.path.dirname(os.path.abspath(__file__))
                parent_dir = os.path.dirname(os.path.dirname(current_dir))
                DEFAULT_USERFILE_DIR = os.path.join(parent_dir, 'Userfile')
                PERSIST_BASE = os.getenv('PERSIST_DIR') or ('/data' if os.path.isdir('/data') else DEFAULT_USERFILE_DIR)
                STUST_DIR = os.path.join(PERSIST_BASE, 'stust')
                FILES_STORAGE_PATH = os.path.join(STUST_DIR, 'course_files')
                local_path = os.path.join(FILES_STORAGE_PATH, stored_filename) if stored_filename else None
                if local_path and os.path.exists(local_path):
                    with open(local_path, 'rb') as fh:
                        file_bytes = fh.read()
        except Exception as _:
            pass
        if file_bytes:
            try:
                if is_office_doc and lower_name.endswith('.docx'):
                    from docx import Document as _Doc
                    import io as _io
                    d = _Doc(_io.BytesIO(file_bytes))
                    texts = []
                    # 段落
                    for p in d.paragraphs:
                        t = p.text.strip()
                        if t:
                            texts.append(t)
                        if len(texts) > 1200:  # 行數截斷
                            break
                    # 表格文字（僅在未超出截斷時補）
                    if len(texts) <= 1200:
                        for tbl in d.tables:
                            for row in tbl.rows:
                                cells_line = []
                                for cell in row.cells:
                                    ct = cell.text.strip()
                                    if ct:
                                        cells_line.append(ct.replace('\n', ' '))
                                if cells_line:
                                    texts.append(' | '.join(cells_line))
                                if len(texts) > 1500:
                                    break
                            if len(texts) > 1500:
                                break
                    office_text = '\n'.join(texts[:1500])
                elif is_office_sheet and lower_name.endswith('.xlsx'):
                    import openpyxl, io as _io
                    wb = openpyxl.load_workbook(filename=_io.BytesIO(file_bytes), read_only=True, data_only=True)
                    lines = []
                    for s_i, ws in enumerate(wb.worksheets[:3]):
                        lines.append(f'[工作表 {s_i+1}] {ws.title}')
                        for r_i, row in enumerate(ws.iter_rows(min_row=1, max_row=40, values_only=True), start=1):
                            vals = [str(c) if c is not None else '' for c in row[:12]]
                            lines.append(','.join(vals))
                            if r_i >= 40:
                                break
                    office_text = '\n'.join(lines)
                elif is_office_ppt and lower_name.endswith('.pptx'):
                    try:
                        import pptx, io as _io
                        prs = pptx.Presentation(_io.BytesIO(file_bytes))
                        slides_txt = []
                        for si, slide in enumerate(prs.slides[:40]):
                            buf = []
                            for shape in slide.shapes:
                                if hasattr(shape, 'text') and shape.text.strip():
                                    buf.append(shape.text.strip())
                            if buf:
                                slides_txt.append(f'[投影片 {si+1}] ' + ' | '.join(buf))
                        office_text = '\n'.join(slides_txt)
                    except Exception:
                        office_text = None  # 忽略 PPT 解析錯誤
            except Exception:
                office_text = None

    # 一次性簽名 URL 供 Office Online 讀取（無需 session）
    one_time_view_url = None
    if is_office and storage_mode == 'r2' and _R2_AVAILABLE:
        try:
            one_time_view_url = generate_one_time_inline_url(stored_filename, content_type or 'application/octet-stream')
        except Exception as _e:
            logging.warning(f'一次性預覽 URL 生成失敗: {_e}')
    # Office Online Viewer：若未擷取純文字或使用者希望原始格式，改用一次性 URL；否則仍可 fallback 外部 presigned
    if is_office and not office_text:
        try:
            import urllib.parse
            src_candidate = one_time_view_url or external_url
            if src_candidate:
                office_viewer_url = 'https://view.officeapps.live.com/op/view.aspx?src=' + urllib.parse.quote(src_candidate, safe='')
        except Exception as _e:
            logging.warning(f'Office Viewer URL 構建失敗: {_e}')

    # 若為 ZIP 壓縮檔，嘗試列出內容 (限 200 筆)
    if is_archive and lower_name.endswith('.zip'):
        try:
            import zipfile, io
            # 取得檔案 bytes：若在 R2 則抓整個物件 (檔案上傳限制 25MB 可接受)
            file_bytes = None
            if storage_mode == 'r2' and _R2_AVAILABLE:
                try:
                    from Userfile.cloudflare.storage_cloudflare import get_s3_client, R2_BUCKET
                    s3 = get_s3_client()
                    obj = s3.get_object(Bucket=R2_BUCKET, Key=stored_filename)
                    file_bytes = obj['Body'].read()
                except Exception as e:
                    archive_error = f'R2 讀取失敗: {e}'
            else:
                # 本機
                current_dir = os.path.dirname(os.path.abspath(__file__))
                parent_dir = os.path.dirname(os.path.dirname(current_dir))
                DEFAULT_USERFILE_DIR = os.path.join(parent_dir, 'Userfile')
                PERSIST_BASE = os.getenv('PERSIST_DIR') or ('/data' if os.path.isdir('/data') else DEFAULT_USERFILE_DIR)
                STUST_DIR = os.path.join(PERSIST_BASE, 'stust')
                FILES_STORAGE_PATH = os.path.join(STUST_DIR, 'course_files')
                local_path = os.path.join(FILES_STORAGE_PATH, stored_filename) if stored_filename else None
                if local_path and os.path.exists(local_path):
                    with open(local_path, 'rb') as fh:
                        file_bytes = fh.read()
                else:
                    archive_error = '無法取得本機檔案'
            if file_bytes is not None:
                with zipfile.ZipFile(io.BytesIO(file_bytes)) as zf:
                    names = zf.infolist()
                    for i, info in enumerate(names[:200]):
                        archive_entries.append({
                            'filename': info.filename,
                            'size': info.file_size,
                            'compressed': info.compress_size
                        })
                    if len(names) > 200:
                        archive_entries.append({'filename': f'... 其餘 {len(names)-200} 個項目未顯示', 'size': 0, 'compressed': 0})
        except Exception as e:
            archive_error = f'解析 ZIP 失敗: {e}'
    elif is_archive and lower_name.endswith('.rar'):
        # 可選：嘗試 rarfile，若無則提示
        try:
            import rarfile, io
            file_bytes = None
            if storage_mode == 'r2' and _R2_AVAILABLE:
                try:
                    from Userfile.cloudflare.storage_cloudflare import get_s3_client, R2_BUCKET
                    s3 = get_s3_client()
                    obj = s3.get_object(Bucket=R2_BUCKET, Key=stored_filename)
                    file_bytes = obj['Body'].read()
                except Exception as e:
                    archive_error = f'R2 讀取失敗: {e}'
            else:
                current_dir = os.path.dirname(os.path.abspath(__file__))
                parent_dir = os.path.dirname(os.path.dirname(current_dir))
                DEFAULT_USERFILE_DIR = os.path.join(parent_dir, 'Userfile')
                PERSIST_BASE = os.getenv('PERSIST_DIR') or ('/data' if os.path.isdir('/data') else DEFAULT_USERFILE_DIR)
                STUST_DIR = os.path.join(PERSIST_BASE, 'stust')
                FILES_STORAGE_PATH = os.path.join(STUST_DIR, 'course_files')
                local_path = os.path.join(FILES_STORAGE_PATH, stored_filename) if stored_filename else None
                if local_path and os.path.exists(local_path):
                    with open(local_path, 'rb') as fh:
                        file_bytes = fh.read()
                else:
                    archive_error = '無法取得本機檔案'
            if file_bytes is not None:
                try:
                    rf = rarfile.RarFile(io.BytesIO(file_bytes))
                    names = rf.infolist()
                    for i, info in enumerate(names[:200]):
                        archive_entries.append({
                            'filename': info.filename,
                            'size': info.file_size,
                            'compressed': getattr(info, 'compress_size', 0)
                        })
                    if len(names) > 200:
                        archive_entries.append({'filename': f'... 其餘 {len(names)-200} 個項目未顯示', 'size': 0, 'compressed': 0})
                except Exception as e:
                    archive_error = f'解析 RAR 失敗: {e}'
        except Exception:
            if not archive_error:
                archive_error = '伺服器未安裝 rarfile 模組，無法列出 RAR 內容'

    # 追加可用於前端顯示的額外資訊（後端原本未傳）
    file_size = fdoc.get('file_size')  # 可能為 None
    uploaded_at = fdoc.get('uploaded_at')
    return render_template(
        'files/file_reader.html',
        file_id=file_id,
        note_id=note_id,
        original_filename=original_filename,
        storage_mode=storage_mode,
        content_type=content_type,
        is_pdf=is_pdf,
        is_image=is_image,
        is_audio=is_audio,
        is_video=is_video,
        is_text=is_text,
        is_office=is_office,
        is_office_doc=is_office_doc,
        is_office_sheet=is_office_sheet,
        is_office_ppt=is_office_ppt,
        is_archive=is_archive,
        inline_url=inline_url,
        external_url=external_url,
        presigned_error=presigned_error,
        archive_entries=archive_entries,
        archive_error=archive_error,
    office_text=office_text,
    office_viewer_url=office_viewer_url,
    one_time_view_url=one_time_view_url,
        file_size=file_size,
        uploaded_at=uploaded_at,
    )

# ================= Worker Token 下載 (R2) =================
def _b64url(data: bytes) -> str:
    import base64
    return base64.urlsafe_b64encode(data).decode().rstrip('=')

def _sign_worker_payload(payload: dict) -> str:
    secret = os.getenv('UPLOAD_HMAC_SECRET')
    if not secret:
        raise RuntimeError('UPLOAD_HMAC_SECRET not configured')
    import json, hmac, hashlib
    payload_json = json.dumps(payload, separators=(',', ':'), ensure_ascii=False).encode()
    b64 = _b64url(payload_json)
    sig = hmac.new(secret.encode(), b64.encode(), hashlib.sha256).digest()
    return f"{b64}.{_b64url(sig)}"

@download_bp.route('/download/<file_id>/worker-token', methods=['GET'])
@login_required
def issue_worker_download_token(file_id):
    """簽發 Worker 下載 token (限擁有者或公開筆記)。
    回傳: { token, expires, download_url, key }
    若非 R2 檔案則回傳 fallback=True 供前端改用原本下載路徑。
    """
    # 取得檔案
    try:
        fdoc = course_files_col().find_one({'_id': ObjectId(file_id)})
    except Exception:
        fdoc = course_files_col().find_one({'stored_filename': file_id})
    if not fdoc:
        return jsonify({'error': 'file_not_found'}), 404
    note_id = fdoc.get('note_id_sql') or fdoc.get('note_id')
    mnote = get_note_by_sql_id(note_id) if note_id is not None else None
    if not mnote:
        return jsonify({'error': 'note_not_found'}), 404
    current_user = session.get('user_id')
    owner_id = mnote.get('user_id')
    if (not mnote.get('is_public')) and current_user != owner_id:
        return jsonify({'error': 'forbidden'}), 403
    stored_filename = fdoc.get('stored_filename') or fdoc.get('filename')
    if not stored_filename:
        return jsonify({'error': 'no_key'}), 400
    # 僅針對 R2 檔案簽 token
    storage_mode = fdoc.get('storage')
    if storage_mode != 'r2':
        return jsonify({'fallback': True})
    exp = int(time.time()) + 600
    payload = {
        'note_id': int(note_id) if isinstance(note_id, int) else note_id,
        'user_id': str(current_user),
        'exp': exp,
        'orig': fdoc.get('original_filename') or stored_filename,
        'scope': 'note'
    }
    try:
        token = _sign_worker_payload(payload)
    except Exception as e:
        return jsonify({'error': f'sign_failed: {e}'}), 500
    worker_base = os.getenv('WORKER_FILE_BASE_URL') or os.getenv('WORKER_URL')
    if not worker_base:
        return jsonify({'error': 'worker_base_not_configured'}), 500
    download_base = worker_base.rstrip('/') + '/download'
    return jsonify({
        'token': token,
        'expires': exp,
        'download_url': f"{download_base}?key={stored_filename}",
        'key': stored_filename
    })

def generate_excel(data, guild_id, start_date, end_date):
    """根據活動資料輸出簡單 Excel。
    data: 期望 dict，可包含任意 key；若含 'rows' 且為 list[list|dict] 則匯出表格。
    """
    try:
        wb = Workbook()
        ws = wb.active
        ws.title = 'Report'
        ws.append(['Guild ID', guild_id])
        ws.append(['期間', f"{start_date} ~ {end_date}"])
        ws.append(['生成時間', datetime.utcnow().isoformat()])
        ws.append([])
        # 處理 rows
        rows = []
        if isinstance(data, dict):
            rows = data.get('rows') or data.get('data') or []
        if rows and isinstance(rows, list):
            # 若為 list[dict] 取所有欄位並輸出
            if all(isinstance(r, dict) for r in rows):
                # 收集欄位
                cols = []
                for r in rows:
                    for k in r.keys():
                        if k not in cols:
                            cols.append(k)
                ws.append(cols)
                for r in rows:
                    ws.append([r.get(c, '') for c in cols])
            else:
                # 假設已是 list[list | tuple | scalar]
                for r in rows:
                    if isinstance(r, (list, tuple)):
                        ws.append(list(r))
                    else:
                        ws.append([r])
        else:
            # 沒有 rows，將整個 dict 攤平輸出
            if isinstance(data, dict):
                ws.append(['Key', 'Value'])
                for k, v in data.items():
                    if k in ('rows', 'data'):  # 已處理/或不適合重複
                        continue
                    ws.append([k, str(v)])
            else:
                ws.append(['Value'])
                ws.append([str(data)])
        # 欄寬簡單調整
        for col in ws.columns:
            max_len = 0
            column = col[0].column_letter
            for cell in col:
                try:
                    if cell.value:
                        max_len = max(max_len, len(str(cell.value)))
                except Exception:
                    pass
            ws.column_dimensions[column].width = min(max_len + 2, 60)
        out = BytesIO()
        wb.save(out)
        out.seek(0)
        return out
    except Exception as e:
        logging.error(f'generate_excel error: {e}')
        # 回傳空活頁簿
        out = BytesIO()
        wb = Workbook(); wb.save(out); out.seek(0); return out

def generate_pdf(data, guild_id, start_date, end_date):
    """使用 reportlab 生成簡單 PDF 報表。"""
    try:
        buffer = BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=letter)
        styles = getSampleStyleSheet()
        elements = []
        elements.append(Paragraph(f"Discord 活動報表 - Guild {guild_id}", styles['Title']))
        elements.append(Paragraph(f"期間: {start_date} ~ {end_date}", styles['Normal']))
        elements.append(Paragraph(f"生成時間: {datetime.utcnow().isoformat()}", styles['Normal']))
        elements.append(Paragraph('<br/>', styles['Normal']))
        rows = []
        if isinstance(data, dict):
            rows = data.get('rows') or data.get('data') or []
        table_data = []
        if rows and isinstance(rows, list):
            if all(isinstance(r, dict) for r in rows):
                cols = []
                for r in rows:
                    for k in r.keys():
                        if k not in cols:
                            cols.append(k)
                table_data.append(cols)
                for r in rows:
                    table_data.append([str(r.get(c, '')) for c in cols])
            else:
                for r in rows:
                    if isinstance(r, (list, tuple)):
                        table_data.append([str(x) for x in r])
                    else:
                        table_data.append([str(r)])
        else:
            # 將 dict 攤平
            if isinstance(data, dict):
                table_data.append(['Key', 'Value'])
                for k, v in data.items():
                    if k in ('rows', 'data'): continue
                    table_data.append([k, str(v)])
            else:
                table_data.append(['Value'])
                table_data.append([str(data)])
        if table_data:
            t = Table(table_data, repeatRows=1)
            t.setStyle(TableStyle([
                ('GRID', (0,0), (-1,-1), 0.5, colors.grey),
                ('BACKGROUND', (0,0), (-1,0), colors.darkgrey),
                ('TEXTCOLOR', (0,0), (-1,0), colors.whitesmoke),
                ('FONTNAME', (0,0), (-1,0), 'Helvetica-Bold'),
                ('ALIGN', (0,0), (-1,0), 'CENTER'),
                ('FONTSIZE', (0,0), (-1,0), 10),
                ('FONTSIZE', (0,1), (-1,-1), 9),
            ]))
            elements.append(t)
        doc.build(elements)
        buffer.seek(0)
        return buffer
    except Exception as e:
        logging.error(f'generate_pdf error: {e}')
        return BytesIO()

def generate_word(data, guild_id, start_date, end_date):
    """使用 python-docx 生成簡易 Word 報表。"""
    try:
        doc = Document()
        doc.add_heading(f'Discord 活動報表 - Guild {guild_id}', 0)
        doc.add_paragraph(f'期間: {start_date} ~ {end_date}')
        doc.add_paragraph(f'生成時間: {datetime.utcnow().isoformat()}')
        rows = []
        if isinstance(data, dict):
            rows = data.get('rows') or data.get('data') or []
        if rows and isinstance(rows, list):
            if all(isinstance(r, dict) for r in rows):
                cols = []
                for r in rows:
                    for k in r.keys():
                        if k not in cols:
                            cols.append(k)
                table = doc.add_table(rows=len(rows)+1, cols=len(cols))
                hdr = table.rows[0]
                for i,c in enumerate(cols): hdr.cells[i].text = c
                for ridx, r in enumerate(rows, start=1):
                    for cidx, c in enumerate(cols):
                        table.rows[ridx].cells[cidx].text = str(r.get(c, ''))
            else:
                table = doc.add_table(rows=len(rows)+1, cols=1)
                table.rows[0].cells[0].text = '值'
                for ridx, r in enumerate(rows, start=1):
                    table.rows[ridx].cells[0].text = str(r)
        else:
            if isinstance(data, dict):
                doc.add_heading('資料', level=1)
                for k,v in data.items():
                    if k in ('rows','data'): continue
                    p = doc.add_paragraph()
                    p.add_run(f'{k}: ').bold = True
                    p.add_run(str(v))
            else:
                doc.add_paragraph(str(data))
        out = BytesIO(); doc.save(out); out.seek(0); return out
    except Exception as e:
        logging.error(f'generate_word error: {e}')
        return BytesIO()

def get_member_activity(guild_id, start_date, end_date):
    # 模擬返回活動數據
    return {"data": "mocked activity data"}

@download_bp.route('/export', methods=['GET'])
@login_required
def export_report():
    guild_id = request.args.get('guild_id')
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')
    format_type = request.args.get('format', 'excel')

    if not guild_id:
        flash('缺少伺服器ID', 'error')
        return redirect(url_for('download.some_page'))

    # 獲取活動數據
    activity_data = get_member_activity(guild_id, start_date, end_date)

    if 'error' in activity_data:
        flash('無法生成報表', 'error')
        return redirect(url_for('download.some_page'))

    # 根據請求的格式生成文件
    if format_type == 'excel':
        output = generate_excel(activity_data, guild_id, start_date, end_date)
        mimetype = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        filename = f"report_{start_date}_to_{end_date}.xlsx"
    elif format_type == 'pdf':
        output = generate_pdf(activity_data, guild_id, start_date, end_date)
        mimetype = 'application/pdf'
        filename = f"report_{start_date}_to_{end_date}.pdf"
    elif format_type == 'word':
        output = generate_word(activity_data, guild_id, start_date, end_date)
        mimetype = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
        filename = f"report_{start_date}_to_{end_date}.docx"
    else:
        flash('不支援的格式', 'error')
        return redirect(url_for('download.some_page'))

    return send_file(output, mimetype=mimetype, as_attachment=True, download_name=filename)

def init_app(app):
    app.register_blueprint(download_bp)

@download_bp.route('/download/insights')
@login_required
def download_server_insights():
    """將伺服器洞察數據匯出為多種格式（Excel、Word、PDF、PowerPoint）"""
    guild_id = request.args.get('guild_id')
    format_type = request.args.get('format', 'excel')
    
    if not guild_id:
        return jsonify({"error": "缺少伺服器 ID 參數"}), 400
    
    # 獲取洞察數據
    try:
        # 獲取基本伺服器資訊
        bot_instance = get_bot()
        if not bot_instance or not bot_instance.is_ready():
            return jsonify({"error": "無法連接到 Discord，機器人未就緒"}), 503
        
        guild = bot_instance.get_guild(int(guild_id))
        if not guild:
            return jsonify({"error": f"找不到伺服器 (ID: {guild_id})"}), 404
        
        server_name = guild.name
        export_date = datetime.now().strftime("%Y-%m-%d")
        
        # 獲取詳細的洞察數據
        # 若可使用共用 provider，直接重用；否則維持原本簡單統計（退化模式）
        insights_data = {}
        if collect_server_insights:
            try:
                insights_data = collect_server_insights(bot_instance, int(guild_id))  # type: ignore
            except Exception as _ce:
                logging.warning(f'[download_server_insights] collect_server_insights 失敗: {_ce}')
        
        # 基本伺服器資訊
        insights_data['server_info'] = {
            'id': guild.id,
            'name': guild.name,
            'member_count': guild.member_count,
            'created_at': guild.created_at.strftime("%Y-%m-%d %H:%M:%S"),
            'icon_url': str(guild.icon.url) if guild.icon else None,
            'description': guild.description,
            'premium_tier': guild.premium_tier,
            'premium_subscription_count': guild.premium_subscription_count
        }
        
        # 頻道統計
        insights_data['channel_stats'] = {
            'total': len(guild.channels),
            'text_channels': len(guild.text_channels),
            'voice_channels': len(guild.voice_channels),
            'categories': len(guild.categories)
        }
        
        # 成員統計
        online_count = sum(1 for m in guild.members if m.status != discord.Status.offline)
        bot_count = sum(1 for m in guild.members if m.bot)
        
        insights_data['member_stats'] = {
            'total': guild.member_count,
            'online': online_count,
            'bots': bot_count,
            'humans': guild.member_count - bot_count
        }
        
        # 角色統計
        insights_data['role_stats'] = {
            'total': len(guild.roles),
            'roles': [{'id': role.id, 'name': role.name, 'members': len(role.members)} for role in guild.roles if not role.is_default()]
        }
        
        # 表情符號統計
        insights_data['emoji_stats'] = {
            'total': len(guild.emojis),
            'animated': sum(1 for emoji in guild.emojis if emoji.animated),
            'static': sum(1 for emoji in guild.emojis if not emoji.animated)
        }
        
        # 獲取最近30天的語音活動數據
        end_date = datetime.now()
        start_date = (end_date - timedelta(days=30)).strftime("%Y-%m-%d")
        end_date = end_date.strftime("%Y-%m-%d")
        
        activity_data = get_member_activity(guild_id, start_date, end_date)
        insights_data['voice_activity'] = activity_data
        
        # 根據請求的格式生成匯出文件
        if format_type == 'excel':
            output = generate_insights_excel(insights_data, server_name)
            mimetype = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
            filename = f"discord_server_insights_{server_name}_{export_date}.xlsx"
        elif format_type == 'csv':
            # 簡單 CSV：summary + member_activity (若存在)
            import csv
            from io import StringIO
            sio = StringIO()
            writer = csv.writer(sio)
            writer.writerow(['Section','Key','Value'])
            ms = insights_data.get('message_summary', {})
            writer.writerow(['Message','last_60_min', ms.get('last_60_min')])
            writer.writerow(['Message','last_24h', ms.get('last_24h')])
            ma = insights_data.get('member_activity', {})
            writer.writerow(['Member','active_24h', ma.get('active_24h')])
            rows = ma.get('rows') if isinstance(ma, dict) else []
            writer.writerow([])
            writer.writerow(['MemberActivity','user_id','first_join_at','last_active_at','msg_count','react_count','removed_at'])
            if isinstance(rows, list):
                for r in rows[:5000]:
                    writer.writerow(['MemberActivity', r.get('user_id'), r.get('first_join_at'), r.get('last_active_at'), r.get('msg_count'), r.get('react_count'), r.get('removed_at')])
            data_bytes = sio.getvalue().encode('utf-8')
            from io import BytesIO
            output = BytesIO(data_bytes); output.seek(0)
            mimetype = 'text/csv'
            filename = f"discord_server_insights_{server_name}_{export_date}.csv"
        elif format_type == 'pdf':
            output = generate_insights_pdf(insights_data, server_name)
            mimetype = 'application/pdf'
            filename = f"discord_server_insights_{server_name}_{export_date}.pdf"
        elif format_type == 'json':
            from io import BytesIO
            import json as _json
            output = BytesIO(_json.dumps(insights_data, ensure_ascii=False, indent=2).encode('utf-8'))
            output.seek(0)
            mimetype = 'application/json'
            filename = f"discord_server_insights_{server_name}_{export_date}.json"
        elif format_type == 'word':
            output = generate_insights_word(insights_data, server_name)
            mimetype = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
            filename = f"discord_server_insights_{server_name}_{export_date}.docx"
        elif format_type == 'powerpoint':
            output = generate_insights_powerpoint(insights_data, server_name)
            mimetype = 'application/vnd.openxmlformats-officedocument.presentationml.presentation'
            filename = f"discord_server_insights_{server_name}_{export_date}.pptx"
        else:
            return jsonify({"error": "不支援的格式類型"}), 400
        
        return send_file(output, mimetype=mimetype, as_attachment=True, download_name=filename)
    
    except Exception as e:
        print(f"匯出伺服器洞察資料時出錯: {e}")
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500

# 生成 Excel 格式的伺服器洞察報表
def generate_insights_excel(insights_data, server_name):
    """生成包含伺服器洞察資料的 Excel 報表"""
    wb = Workbook()
    ws = wb.active
    ws.title = "伺服器資訊"
    
    # 設定標題樣式
    title_font = Font(name='Arial', size=14, bold=True)
    title_align = Alignment(horizontal='center')
    
    # 添加標題
    ws.merge_cells('A1:E1')
    title_cell = ws['A1']
    title_cell.value = f"Discord 伺服器洞察報表 - {server_name}"
    title_cell.font = title_font
    title_cell.alignment = title_align
    
    # 基本伺服器資訊
    server_info = insights_data.get('server_info', {})
    
    ws.cell(row=3, column=1).value = "伺服器名稱"
    ws.cell(row=3, column=2).value = server_info.get('name', '未知')
    
    ws.cell(row=4, column=1).value = "伺服器 ID"
    ws.cell(row=4, column=2).value = server_info.get('id', '未知')
    
    ws.cell(row=5, column=1).value = "成員數量"
    ws.cell(row=5, column=2).value = server_info.get('member_count', 0)
    
    ws.cell(row=6, column=1).value = "創建日期"
    ws.cell(row=6, column=2).value = server_info.get('created_at', '未知')
    
    ws.cell(row=7, column=1).value = "伺服器描述"
    ws.cell(row=7, column=2).value = server_info.get('description', '無')
    
    ws.cell(row=8, column=1).value = "Nitro 加成等級"
    ws.cell(row=8, column=2).value = server_info.get('premium_tier', 0)
    
    ws.cell(row=9, column=1).value = "Nitro 加成次數"
    ws.cell(row=9, column=2).value = server_info.get('premium_subscription_count', 0)
    
    # 強調基本資訊區塊
    for row in range(3, 10):
        ws.cell(row=row, column=1).font = Font(bold=True)
    
    # 成員統計
    member_stats = insights_data.get('member_stats', {})
    
    ws.cell(row=11, column=1).value = "成員統計"
    ws.cell(row=11, column=1).font = title_font
    
    ws.cell(row=12, column=1).value = "總成員數"
    ws.cell(row=12, column=2).value = member_stats.get('total', 0)
    
    ws.cell(row=13, column=1).value = "線上成員"
    ws.cell(row=13, column=2).value = member_stats.get('online', 0)
    
    ws.cell(row=14, column=1).value = "機器人數量"
    ws.cell(row=14, column=2).value = member_stats.get('bots', 0)
    
    ws.cell(row=15, column=1).value = "人類成員"
    ws.cell(row=15, column=2).value = member_stats.get('humans', 0)
    
    # 強調成員統計區塊
    for row in range(12, 16):
        ws.cell(row=row, column=1).font = Font(bold=True)
    
    # 頻道統計
    channel_stats = insights_data.get('channel_stats', {})
    
    ws.cell(row=17, column=1).value = "頻道統計"
    ws.cell(row=17, column=1).font = title_font
    
    ws.cell(row=18, column=1).value = "總頻道數"
    ws.cell(row=18, column=2).value = channel_stats.get('total', 0)
    
    ws.cell(row=19, column=1).value = "文字頻道"
    ws.cell(row=19, column=2).value = channel_stats.get('text_channels', 0)
    
    ws.cell(row=20, column=1).value = "語音頻道"
    ws.cell(row=20, column=2).value = channel_stats.get('voice_channels', 0)
    
    ws.cell(row=21, column=1).value = "類別數量"
    ws.cell(row=21, column=2).value = channel_stats.get('categories', 0)
    
    # 強調頻道統計區塊
    for row in range(18, 22):
        ws.cell(row=row, column=1).font = Font(bold=True)
    
    # 表情符號統計
    emoji_stats = insights_data.get('emoji_stats', {})
    
    ws.cell(row=23, column=1).value = "表情符號統計"
    ws.cell(row=23, column=1).font = title_font
    
    ws.cell(row=24, column=1).value = "總表情符號數"
    ws.cell(row=24, column=2).value = emoji_stats.get('total', 0)
    
    ws.cell(row=25, column=1).value = "動態表情符號"
    ws.cell(row=25, column=2).value = emoji_stats.get('animated', 0)
    
    ws.cell(row=26, column=1).value = "靜態表情符號"
    ws.cell(row=26, column=2).value = emoji_stats.get('static', 0)
    
    # 強調表情符號統計區塊
    for row in range(24, 27):
        ws.cell(row=row, column=1).font = Font(bold=True)
    
    # 設定列寬
    for col in range(1, 3):
        ws.column_dimensions[chr(64 + col)].width = 25
    
    # 添加角色統計工作表
    role_ws = wb.create_sheet(title="角色統計")
    
    # 添加標題
    role_ws.merge_cells('A1:C1')
    title_cell = role_ws['A1']
    title_cell.value = f"Discord 伺服器角色統計 - {server_name}"
    title_cell.font = title_font
    title_cell.alignment = title_align
    
    # 添加表頭
    role_headers = ['角色名稱', '成員數量', '角色 ID']
    for col, header in enumerate(role_headers, start=1):
        cell = role_ws.cell(row=3, column=col)
        cell.value = header
        cell.font = Font(bold=True)
        cell.fill = PatternFill(start_color="E0E0E0", end_color="E0E0E0", fill_type="solid")
    
    # 填充角色數據
    role_stats = insights_data.get('role_stats', {})
    roles = role_stats.get('roles', [])
    
    # 按成員數量排序角色
    sorted_roles = sorted(roles, key=lambda x: x.get('members', 0), reverse=True)
    
    for row, role in enumerate(sorted_roles, start=4):
        role_ws.cell(row=row, column=1).value = role.get('name', 'Unknown')
        role_ws.cell(row=row, column=2).value = role.get('members', 0)
        role_ws.cell(row=row, column=3).value = role.get('id', 'Unknown')
    
    # 設定列寬
    for col in range(1, 4):
        role_ws.column_dimensions[chr(64 + col)].width = 25
    
    # 添加語音活動工作表 (如果有數據)
    voice_activity = insights_data.get('voice_activity', {})
    voice_data = voice_activity.get('voice_data', {})
    
    if voice_data:
        voice_ws = wb.create_sheet(title="語音活動統計")
        
        # 添加標題
        voice_ws.merge_cells('A1:E1')
        title_cell = voice_ws['A1']
        title_cell.value = f"Discord 伺服器語音活動統計 - {server_name}"
        title_cell.font = title_font
        title_cell.alignment = title_align
        
        # 日期範圍
        start_date = voice_activity.get('start_date', '未知')
        end_date = voice_activity.get('end_date', '未知')
        voice_ws.cell(row=2, column=1).value = f"統計期間: {start_date} 至 {end_date}"
        
        # 添加表頭
        voice_headers = ['用戶名稱', '顯示名稱', '總語音時間 (分鐘)', '語音次數', '平均每次時間 (分鐘)']
        for col, header in enumerate(voice_headers, start=1):
            cell = voice_ws.cell(row=3, column=col)
            cell.value = header
            cell.font = Font(bold=True)
            cell.fill = PatternFill(start_color="E0E0E0", end_color="E0E0E0", fill_type="solid")
        
        # 填充語音數據
        sorted_users = sorted(voice_data.items(), key=lambda x: x[1]['total_minutes'], reverse=True)
        
        for row, (user_id, user_info) in enumerate(sorted_users, start=4):
            voice_ws.cell(row=row, column=1).value = user_info.get('username', f"User {user_id[-4:]}")
            voice_ws.cell(row=row, column=2).value = user_info.get('display_name', f"User {user_id[-4:]}")
            voice_ws.cell(row=row, column=3).value = round(user_info.get('total_minutes', 0), 2)
            voice_ws.cell(row=row, column=4).value = user_info.get('session_count', 0)
            avg_time = user_info.get('total_minutes', 0) / user_info.get('session_count', 1) if user_info.get('session_count', 0) > 0 else 0
            voice_ws.cell(row=row, column=5).value = round(avg_time, 2)
        
        # 設定列寬
        for col in range(1, 6):
            voice_ws.column_dimensions[chr(64 + col)].width = 25
    
    # 保存到內存中
    output = BytesIO()
    wb.save(output)
    output.seek(0)
    
    return output

# 產生 PDF 格式的伺服器洞察報表
def generate_insights_pdf(insights_data, server_name):
    """生成 PDF 格式的伺服器洞察報表"""
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter)
    styles = getSampleStyleSheet()
    elements = []
    
    # 添加標題
    title = Paragraph(f"<b>Discord 伺服器洞察報表 - {server_name}</b>", styles['Title'])
    elements.append(title)
    elements.append(Paragraph("<br/>", styles['Normal']))
    
    # 基本伺服器資訊
    elements.append(Paragraph("<b>伺服器基本資訊</b>", styles['Heading2']))
    
    server_info = insights_data.get('server_info', {})
    
    server_table_data = [
        ['伺服器名稱', server_info.get('name', '未知')],
        ['伺服器 ID', str(server_info.get('id', '未知'))],
        ['成員數量', str(server_info.get('member_count', 0))],
        ['創建日期', server_info.get('created_at', '未知')],
        ['伺服器描述', server_info.get('description', '無')],
        ['Nitro 加成等級', str(server_info.get('premium_tier', 0))],
        ['Nitro 加成次數', str(server_info.get('premium_subscription_count', 0))]
    ]
    
    server_table = Table(server_table_data)
    server_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (0, -1), colors.lightgrey),
        ('GRID', (0, 0), (-1, -1), 1, colors.black),
        ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
        ('ALIGN', (0, 0), (0, -1), 'LEFT'),
        ('ALIGN', (1, 0), (1, -1), 'LEFT'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('FONTSIZE', (0, 0), (-1, -1), 10),
    ]))
    
    elements.append(server_table)
    elements.append(Paragraph("<br/><br/>", styles['Normal']))
    
    # 成員統計
    elements.append(Paragraph("<b>成員統計</b>", styles['Heading2']))
    
    member_stats = insights_data.get('member_stats', {})
    
    member_table_data = [
        ['總成員數', str(member_stats.get('total', 0))],
        ['線上成員', str(member_stats.get('online', 0))],
        ['機器人數量', str(member_stats.get('bots', 0))],
        ['人類成員', str(member_stats.get('humans', 0))]
    ]
    
    member_table = Table(member_table_data, colWidths=[200, 100])
    member_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (0, -1), colors.lightgrey),
        ('GRID', (0, 0), (-1, -1), 1, colors.black),
        ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
        ('ALIGN', (0, 0), (0, -1), 'LEFT'),
        ('ALIGN', (1, 0), (1, -1), 'RIGHT'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('FONTSIZE', (0, 0), (-1, -1), 10),
    ]))
    
    elements.append(member_table)
    elements.append(Paragraph("<br/><br/>", styles['Normal']))
    
    # 頻道統計
    elements.append(Paragraph("<b>頻道統計</b>", styles['Heading2']))
    
    channel_stats = insights_data.get('channel_stats', {})
    
    channel_table_data = [
        ['總頻道數', str(channel_stats.get('total', 0))],
        ['文字頻道', str(channel_stats.get('text_channels', 0))],
        ['語音頻道', str(channel_stats.get('voice_channels', 0))],
        ['類別數量', str(channel_stats.get('categories', 0))]
    ]
    
    channel_table = Table(channel_table_data, colWidths=[200, 100])
    channel_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (0, -1), colors.lightgrey),
        ('GRID', (0, 0), (-1, -1), 1, colors.black),
        ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
        ('ALIGN', (0, 0), (0, -1), 'LEFT'),
        ('ALIGN', (1, 0), (1, -1), 'RIGHT'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('FONTSIZE', (0, 0), (-1, -1), 10),
    ]))
    
    elements.append(channel_table)
    elements.append(Paragraph("<br/><br/>", styles['Normal']))
    
    # 表情符號統計
    elements.append(Paragraph("<b>表情符號統計</b>", styles['Heading2']))
    
    emoji_stats = insights_data.get('emoji_stats', {})
    
    emoji_table_data = [
        ['總表情符號數', str(emoji_stats.get('total', 0))],
        ['動態表情符號', str(emoji_stats.get('animated', 0))],
        ['靜態表情符號', str(emoji_stats.get('static', 0))]
    ]
    
    emoji_table = Table(emoji_table_data, colWidths=[200, 100])
    emoji_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (0, -1), colors.lightgrey),
        ('GRID', (0, 0), (-1, -1), 1, colors.black),
        ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
        ('ALIGN', (0, 0), (0, -1), 'LEFT'),
        ('ALIGN', (1, 0), (1, -1), 'RIGHT'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('FONTSIZE', (0, 0), (-1, -1), 10),
    ]))
    
    elements.append(emoji_table)
    elements.append(Paragraph("<br/><br/>", styles['Normal']))
    
    # 角色統計（僅顯示前 15 個角色）
    role_stats = insights_data.get('role_stats', {})
    roles = role_stats.get('roles', [])
    
    if roles:
        elements.append(Paragraph("<b>角色統計</b> (依成員數排序)", styles['Heading2']))
        
        # 按成員數量排序角色
        sorted_roles = sorted(roles, key=lambda x: x.get('members', 0), reverse=True)[:15]
        
        role_table_data = [['角色名稱', '成員數量', '角色 ID']]
        
        for role in sorted_roles:
            role_table_data.append([
                role.get('name', 'Unknown'),
                str(role.get('members', 0)),
                str(role.get('id', 'Unknown'))
            ])
        
        role_table = Table(role_table_data)
        role_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, 0), 'CENTER'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 12),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
            ('BACKGROUND', (0, 1), (-1, -1), colors.white),
            ('GRID', (0, 0), (-1, -1), 1, colors.black),
            ('ALIGN', (1, 1), (1, -1), 'RIGHT'),
        ]))
        
        elements.append(role_table)
        elements.append(Paragraph("<br/><br/>", styles['Normal']))
    
    # 添加語音活動統計（如果有數據）
    voice_activity = insights_data.get('voice_activity', {})
    voice_data = voice_activity.get('voice_data', {})
    
    if voice_data:
        elements.append(Paragraph("<b>語音活動統計</b>", styles['Heading2']))
        
        # 顯示統計期間
        start_date = voice_activity.get('start_date', '未知')
        end_date = voice_activity.get('end_date', '未知')
        elements.append(Paragraph(f"統計期間: {start_date} 至 {end_date}", styles['Normal']))
        elements.append(Paragraph("<br/>", styles['Normal']))
        
        # 顯示前15名活躍用戶
        sorted_users = sorted(voice_data.items(), key=lambda x: x[1]['total_minutes'], reverse=True)[:15]
        
        if sorted_users:
            voice_table_data = [['用戶名稱', '總語音時間 (分鐘)', '語音次數', '平均每次時間']]
            
            for user_id, user_info in sorted_users:
                avg_time = user_info.get('total_minutes', 0) / user_info.get('session_count', 1) if user_info.get('session_count', 0) > 0 else 0
                voice_table_data.append([
                    user_info.get('display_name', f"User {user_id[-4:]}"),
                    str(round(user_info.get('total_minutes', 0), 2)),
                    str(user_info.get('session_count', 0)),
                    str(round(avg_time, 2))
                ])
            
            voice_table = Table(voice_table_data)
            voice_table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                ('ALIGN', (0, 0), (-1, 0), 'CENTER'),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, 0), 12),
                ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
                ('BACKGROUND', (0, 1), (-1, -1), colors.white),
                ('GRID', (0, 0), (-1, -1), 1, colors.black),
                ('ALIGN', (1, 1), (3, -1), 'RIGHT'),
            ]))
            
            elements.append(voice_table)
    
    # 添加生成日期
    elements.append(Paragraph("<br/><br/>", styles['Normal']))
    elements.append(Paragraph(f"報表生成日期: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", styles['Normal']))
    
    # 建構並保存 PDF
    doc.build(elements)
    buffer.seek(0)
    return buffer

def generate_insights_word(insights_data, server_name):
    """生成 Word 格式的伺服器洞察報表"""
    from docx import Document
    from docx.shared import Pt, Cm
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    
    # 創建文檔
    doc = Document()
    
    # 添加標題
    title = doc.add_heading(f"Discord 伺服器洞察報表 - {server_name}", 0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    
    # 基本伺服器資訊
    doc.add_heading("伺服器基本資訊", 1)
    
    server_info = insights_data.get('server_info', {})
    
    table = doc.add_table(rows=7, cols=2)
    table.style = 'Table Grid'
    
    # 填充伺服器資訊
    cells = table.rows[0].cells
    cells[0].text = '伺服器名稱'
    cells[1].text = server_info.get('name', '未知')
    
    cells = table.rows[1].cells
    cells[0].text = '伺服器 ID'
    cells[1].text = str(server_info.get('id', '未知'))
    
    cells = table.rows[2].cells
    cells[0].text = '成員數量'
    cells[1].text = str(server_info.get('member_count', 0))
    
    cells = table.rows[3].cells
    cells[0].text = '創建日期'
    cells[1].text = server_info.get('created_at', '未知')
    
    cells = table.rows[4].cells
    cells[0].text = '伺服器描述'
    cells[1].text = server_info.get('description', '無')
    
    cells = table.rows[5].cells
    cells[0].text = 'Nitro 加成等級'
    cells[1].text = str(server_info.get('premium_tier', 0))
    
    cells = table.rows[6].cells
    cells[0].text = 'Nitro 加成次數'
    cells[1].text = str(server_info.get('premium_subscription_count', 0))
    
    # 設定第一列為粗體
    for row in table.rows:
        row.cells[0].paragraphs[0].runs[0].bold = True
    
    doc.add_paragraph()
    
    # 成員統計
    doc.add_heading("成員統計", 1)
    
    member_stats = insights_data.get('member_stats', {})
    
    member_table = doc.add_table(rows=4, cols=2)
    member_table.style = 'Table Grid'
    
    # 填充成員統計
    cells = member_table.rows[0].cells
    cells[0].text = '總成員數'
    cells[1].text = str(member_stats.get('total', 0))
    
    cells = member_table.rows[1].cells
    cells[0].text = '線上成員'
    cells[1].text = str(member_stats.get('online', 0))
    
    cells = member_table.rows[2].cells
    cells[0].text = '機器人數量'
    cells[1].text = str(member_stats.get('bots', 0))
    
    cells = member_table.rows[3].cells
    cells[0].text = '人類成員'
    
    cells[1].text = str(member_stats.get('humans', 0))# 設定第一列為粗體
    # 設定第一列為粗體
    for row in member_table.rows:
        row.cells[0].paragraphs[0].runs[0].bold = True
        # 設定數值右對齊
        row.cells[1].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT

    # 保存到內存
    output = BytesIO()
    doc.save(output)
    output.seek(0)
    return output

def generate_insights_powerpoint(insights_data, server_name):
    """生成 PowerPoint 格式的伺服器洞察報表"""
    from pptx import Presentation
    from pptx.util import Inches, Pt
    from pptx.enum.text import PP_ALIGN

    # 創建演示文稿
    prs = Presentation()

    # 添加標題幻燈片
    title_slide_layout = prs.slide_layouts[0]
    slide = prs.slides.add_slide(title_slide_layout)
    title = slide.shapes.title
    subtitle = slide.placeholders[1]
    title.text = "Discord 伺服器洞察報表"
    subtitle.text = server_name

    # 添加伺服器基本資訊幻燈片
    content_slide_layout = prs.slide_layouts[1]
    slide = prs.slides.add_slide(content_slide_layout)
    title = slide.shapes.title
    title.text = "伺服器基本資訊"

    server_info = insights_data.get('server_info', {})

    # 創建表格
    rows, cols = 7, 2
    left = Inches(1.0)
    top = Inches(1.5)
    width = Inches(8.0)
    height = Inches(4.0)
    table = slide.shapes.add_table(rows, cols, left, top, width, height).table

    # 填充伺服器資訊
    table.cell(0, 0).text = "伺服器名稱"
    table.cell(0, 1).text = server_info.get('name', '未知')
    table.cell(1, 0).text = "伺服器 ID"
    table.cell(1, 1).text = str(server_info.get('id', '未知'))
    table.cell(2, 0).text = "成員數量"
    table.cell(2, 1).text = str(server_info.get('member_count', 0))
    table.cell(3, 0).text = "創建日期"
    table.cell(3, 1).text = server_info.get('created_at', '未知')
    table.cell(4, 0).text = "伺服器描述"
    table.cell(4, 1).text = server_info.get('description', '無')
    table.cell(5, 0).text = "Nitro 加成等級"
    table.cell(5, 1).text = str(server_info.get('premium_tier', 0))
    table.cell(6, 0).text = "Nitro 加成次數"
    table.cell(6, 1).text = str(server_info.get('premium_subscription_count', 0))

    # 保存到內存
    output = BytesIO()
    prs.save(output)
    output.seek(0)
    return output