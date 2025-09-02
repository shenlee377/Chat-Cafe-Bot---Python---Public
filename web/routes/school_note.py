import os
import json
from datetime import datetime
from flask import Blueprint, render_template, request, redirect, url_for, session, flash, jsonify
import re  # 用於清理/擷取純文字摘要
import traceback
import markdown  # 用於伺服器端 Markdown 處理

# Mongo 相關匯入（必須）
from web.db_mongo import (
    find_notes,
    get_note_by_sql_id,
    create_note,
    update_note,
    delete_note as mongo_delete_note,
    courses_col,
    user_courses_col,
    course_files_col
)

# 可選：是否完全停用 SQLite 與舊檔案邏輯（1 表示完全停用，只用 Mongo）
DISABLE_SQLITE_NOTES = os.getenv('DISABLE_SQLITE_NOTES', '1') == '1'

if not DISABLE_SQLITE_NOTES:
    # 僅當需要回退時才延遲載入 sqlite（避免在無 SQLite 環境報錯）
    import sqlite3  # pragma: no cover

# Fix import paths
import sys
current_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(os.path.dirname(current_dir))
web_dir = os.path.dirname(current_dir)
sys.path.insert(0, parent_dir)
sys.path.append(web_dir)

try:
    from decorators import login_required
except ImportError:
    try:
        from web.decorators import login_required
    except ImportError:
        # 如果無法導入裝飾器，創建一個簡單的替代版本
        def login_required(f):
            from functools import wraps
            @wraps(f)
            def decorated_function(*args, **kwargs):
                if 'user_id' not in session:
                    return redirect(url_for('auth.login'))
                return f(*args, **kwargs)
            return decorated_function

# 建立 Blueprint
school_note_bp = Blueprint('school_note', __name__, url_prefix='/notes')

# Markdown 處理器配置
def process_markdown(markdown_text):
    """將 Markdown 文本轉換為 HTML，使用伺服器端處理"""
    if not markdown_text:
        return ''
    
    # 配置 Markdown 擴展功能
    md = markdown.Markdown(extensions=[
        'extra',          # 支援表格、腳註、縮寫等額外功能
        'codehilite',     # 程式碼語法高亮
        'toc',            # 目錄生成
        'nl2br',          # 換行轉為 <br>
        'sane_lists',     # 改善列表處理
        'fenced_code',    # 支援圍欄式程式碼區塊
        'tables',         # 支援表格
        'attr_list',      # 支援屬性列表
        'def_list',       # 支援定義列表
        'footnotes',      # 支援腳註
        'md_in_html',     # 支援 HTML 中的 Markdown
        'admonition'      # 支援警告框
    ], extension_configs={
        'codehilite': {
            'css_class': 'highlight',
            'use_pygments': False,  # 使用 CSS 類別而非內嵌樣式
            'noclasses': False,     # 使用 CSS 類別
            'linenos': False,       # 行號由前端處理
            'guess_lang': True,     # 自動猜測語言
            'linenums': False       # 不使用行號
        },
        'toc': {
            'permalink': True,      # 添加永久連結
            'permalink_class': 'headerlink',
            'permalink_title': '連結到此標題',
            'baselevel': 1,         # 基礎標題層級
            'slugify': lambda value, separator: value.lower().replace(' ', separator)
        },
        'footnotes': {
            'PLACE_MARKER': '///Footnotes Go Here///',
            'UNIQUE_IDS': True
        }
    })
    
    # 轉換 Markdown
    html_content = md.convert(markdown_text)
    
    # 後處理：增強程式碼區塊
    html_content = enhance_code_blocks(html_content)
    
    # 後處理：支援數學公式 (將 $...$ 轉換為適當的標記)
    html_content = process_math_expressions(html_content)
    
    # 後處理：支援 Mermaid 圖表
    html_content = process_mermaid_diagrams(html_content)
    
    return html_content

def enhance_code_blocks(html_content):
    """增強程式碼區塊的顯示"""
    import re
    
    # 匹配 <pre><code class="language-*"> 結構
    pattern = r'<pre><code class="language-([^"]*)">(.*?)</code></pre>'
    
    def replace_code_block(match):
        language = match.group(1)
        code_content = match.group(2)
        
        # 確保程式碼內容正確編碼
        import html
        code_content = html.unescape(code_content)
        
        # 建立增強的程式碼區塊結構
        enhanced_block = f'''<pre class="language-{language} line-numbers" data-language="{language}">
<code class="language-{language}">{html.escape(code_content)}</code>
</pre>'''
        
        return enhanced_block
    
    return re.sub(pattern, replace_code_block, html_content, flags=re.DOTALL)

def process_math_expressions(html_content):
    """處理數學表達式，為 MathJax 做準備"""
    import re
    
    # 處理行內數學公式 $...$
    inline_pattern = r'\$([^\$\n]+)\$'
    html_content = re.sub(inline_pattern, r'<span class="math inline">\\(\1\\)</span>', html_content)
    
    # 處理區塊數學公式 $$...$$
    block_pattern = r'\$\$([^\$]+?)\$\$'
    html_content = re.sub(block_pattern, r'<div class="math display">\\[\1\\]</div>', html_content, flags=re.DOTALL)
    
    return html_content

def process_mermaid_diagrams(html_content):
    """處理 Mermaid 圖表"""
    import re
    
    # 匹配 mermaid 程式碼區塊
    pattern = r'<pre><code class="language-mermaid">(.*?)</code></pre>'
    
    def replace_mermaid_block(match):
        mermaid_code = match.group(1)
        
        # 建立 Mermaid 容器
        import html
        mermaid_code = html.unescape(mermaid_code)
        
        mermaid_block = f'''<div class="mermaid-container">
<pre class="language-mermaid" data-language="mermaid">
<code class="language-mermaid">{html.escape(mermaid_code)}</code>
</pre>
</div>'''
        
        return mermaid_block
    
    return re.sub(pattern, replace_mermaid_block, html_content, flags=re.DOTALL)

##############################################
# 舊版 SQLite / 檔案儲存相關（已廢除）
##############################################
current_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(os.path.dirname(current_dir))
DEFAULT_USERFILE_DIR = os.path.join(parent_dir, 'Userfile')
PERSIST_BASE = os.getenv('PERSIST_DIR') or ('/data' if os.path.isdir('/data') else DEFAULT_USERFILE_DIR)
STUST_DIR = os.path.join(PERSIST_BASE, 'stust')
NOTES_STORAGE_PATH = os.path.join(STUST_DIR, 'notes_storage')
FILES_STORAGE_PATH = os.path.join(STUST_DIR, 'course_files')

if DISABLE_SQLITE_NOTES:
    # 僅為後相容：確保舊資料夾存在（若日後決定移除，可刪）
    for path in [NOTES_STORAGE_PATH, FILES_STORAGE_PATH]:
        try:
            if not os.path.exists(path):
                os.makedirs(path)
        except Exception:
            pass

# 學院列表 (從 flipclass_cog.py 中獲取)
STUST_COLLEGES = {
    "工學院": {
        "機械工程系": "ME",
        "電機工程系": "EE",
        "電子工程系": "EC",
        "光電工程系": "OE",
        "資訊工程系": "CSIE",
        "化學工程與材料工程系": "CME",
        "生物科技系": "BIO",
        "機電科技博士學位學程": "MDPE",
        "能源工程系": "EES"
    },
    "商管學院": {
        "工業管理與資訊系": "IMI",
        "企業管理系": "BA",
        "資訊管理系": "MIS",
        "行銷與流通管理系": "MDM",
        "休閒事業管理系": "LM",
        "餐旅管理系": "HM",
        "財務金融系": "FI",
        "國際企業系": "IB",
        "會計資訊系": "ACC",
        "商管專業學院": "CPBA",
        "經營管理博士學位學程": "DMBM"
    },
    "人文社會學院": {
        "應用英語系": "AE",
        "應用日語系": "AJ",
        "幼兒保育系": "ECC",
        "高齡服務與管理系": "ASM",
        "師資培育中心": "TEC",
        "通識教育中心": "GEC",
        "體育教育中心": "PEC",
        "語言中心": "LC",
        "華語中心": "CLC",
        "教育評鑑研究所": "GIER"
    },
    "數位設計學院": {
        "資訊傳播系": "ICD",
        "視覺傳達設計系": "VCD",
        "多媒體與電腦娛樂科學系": "MCE",
        "創新產品設計系": "IPD",
        "流行音樂產業系": "PIM",
        "數位動畫碩士學位學程": "GDAD"
    },
    "國際學院": {
        "國際商務學位學程": "IBDP",
        "國際金融學位學程": "IFDP",
        "企業電子化學位學程": "EBDP"
    }
}

# 公開筆記頁面
@school_note_bp.route('/public')
def public_notes():
    get_departments = request.args.get('get_departments')
    if get_departments:
        if get_departments in STUST_COLLEGES:
            return jsonify({'departments': list(STUST_COLLEGES[get_departments].keys())})
        return jsonify({'departments': []})

    page = request.args.get('page', 1, type=int)
    per_page = 10
    college = request.args.get('college', '')
    department = request.args.get('department', '')
    keyword = request.args.get('keyword', '')

    mongo_filter = {'is_public': True}
    if college:
        mongo_filter['college'] = college
    if department:
        mongo_filter['department'] = department
    if keyword:
        mongo_filter['$or'] = [
            {'title': {'$regex': keyword, '$options': 'i'}},
            {'content_html': {'$regex': keyword, '$options': 'i'}},
            {'content_md': {'$regex': keyword, '$options': 'i'}},
        ]
    mongo_notes, total_notes = find_notes(mongo_filter, page=page, per_page=per_page)
    notes_with_courses = []
    for d in mongo_notes:
        # 根據編輯器類型選擇內容
        editor_type = d.get('editor_type', 'html')
        if editor_type == 'markdown':
            # 對於 markdown 筆記，先轉換為 HTML 再處理摘要
            markdown_content = d.get('content_md') or ''
            if markdown_content:
                try:
                    html_content = process_markdown(markdown_content)
                except Exception as e:
                    print(f"Markdown 處理錯誤: {e}")
                    html_content = markdown_content  # 降級為原文
            else:
                html_content = ''
            full_content = html_content
        else:
            full_content = d.get('content_html') or ''
        
        # 1) 先移除 script/iframe/style 等危險/大型標籤 (粗略過濾即可避免破壞版面)
        cleaned = re.sub(r'<\s*(script|style|iframe)[^>]*>.*?<\/\s*\1\s*>', '', full_content, flags=re.IGNORECASE|re.DOTALL)
        # 2) 去掉所有 HTML 標籤，避免「截斷未閉合標籤」造成 DOM 結構破壞導致 footer 消失
        text_only = re.sub(r'<[^>]+>', ' ', cleaned)
        # 3) 合併空白並裁切
        text_only = re.sub(r'\s+', ' ', text_only).strip()
        if len(text_only) > 200:
            summary = text_only[:200].rstrip() + '...'
        else:
            summary = text_only
        created_at_val = d.get('created_at')
        try:
            formatted_date = datetime.fromisoformat(created_at_val).strftime('%Y/%m/%d %H:%M') if created_at_val else ''
        except Exception:
            formatted_date = created_at_val
        notes_with_courses.append({
            'id': d.get('note_id_sql'),
            'title': d.get('title'),
            'content': summary,
            'username': d.get('username'),
            'college': d.get('college'),
            'department': d.get('department'),
            'class_name': d.get('class_name'),
            'course_id': d.get('course_id'),
            'course_name': None,
            'created_at': formatted_date,
            'file_count': 0,
            'editor_type': d.get('editor_type', 'html'),  # Add editor type
            'created_via': d.get('created_via', 'web')    # Add creation source
        })
    total_pages = (total_notes + per_page - 1) // per_page if total_notes > 0 else 1
    return render_template('School/public_note.html',
                           notes=notes_with_courses,
                           colleges=STUST_COLLEGES,
                           current_college=college,
                           current_department=department,
                           keyword=keyword,
                           page=page,
                           total_pages=total_pages,
                           total_notes=total_notes)

# 我的筆記頁面
@school_note_bp.route('/my-notes')
@login_required
def my_notes():
    # 處理 get_departments 參數請求
    get_departments = request.args.get('get_departments')
    if get_departments:
        if get_departments in STUST_COLLEGES:
            departments = list(STUST_COLLEGES[get_departments].keys())
            return jsonify({'departments': departments})
        return jsonify({'departments': []})
    
    page = request.args.get('page', 1, type=int)
    per_page = 10
    college = request.args.get('college', '')
    department = request.args.get('department', '')
    keyword = request.args.get('keyword', '')
    public_only = request.args.get('public_only', '')
    
    # 確保資料夾存在
    for path in [NOTES_STORAGE_PATH, FILES_STORAGE_PATH]:
        if not os.path.exists(path):
            os.makedirs(path)
    
    if 'user_id' not in session:
        flash('請先登入以查看您的筆記', 'warning')
        return redirect(url_for('auth.login'))
    
    user_id = session['user_id']
    
    mongo_filter = {'user_id': user_id}
    if college:
        mongo_filter['college'] = college
    if department:
        mongo_filter['department'] = department
    if keyword:
        mongo_filter['$or'] = [
            {'title': {'$regex': keyword, '$options': 'i'}},
            {'content_html': {'$regex': keyword, '$options': 'i'}},
            {'content_md': {'$regex': keyword, '$options': 'i'}},
        ]
    if public_only:
        mongo_filter['is_public'] = True
    mongo_notes, total_notes = find_notes(mongo_filter, page=page, per_page=per_page)
    notes_with_courses = []
    for d in mongo_notes:
        # 重要：不能直接截斷原始 HTML，否則可能產生未閉合標籤，破壞整個頁面 DOM 結構 (造成 footer 消失)
        # 根據編輯器類型處理內容
        editor_type = d.get('editor_type', 'html')
        if editor_type == 'markdown':
            # 對於 markdown 筆記，先轉換為 HTML 再處理摘要
            markdown_content = d.get('content_md') or ''
            if markdown_content:
                try:
                    html_content = process_markdown(markdown_content)
                except Exception as e:
                    print(f"Markdown 處理錯誤: {e}")
                    html_content = markdown_content  # 降級為原文
            else:
                html_content = ''
            fc = html_content
        else:
            fc = d.get('content_html') or ''
        
        # 1) 移除 script/style/iframe 等大型或危險標籤內容
        cleaned = re.sub(r'<\s*(script|style|iframe)[^>]*>.*?<\/\s*\1\s*>', '', fc, flags=re.IGNORECASE|re.DOTALL)
        # 2) 去除所有 HTML 標籤 -> 純文字 (避免截斷破壞結構)
        text_only = re.sub(r'<[^>]+>', ' ', cleaned)
        # 3) 合併多餘空白
        text_only = re.sub(r'\s+', ' ', text_only).strip()
        if len(text_only) > 200:
            summary = text_only[:200].rstrip() + '...'
        else:
            summary = text_only
        created_at_val = d.get('created_at')
        try:
            formatted_date = datetime.fromisoformat(created_at_val).strftime('%Y/%m/%d %H:%M') if created_at_val else ''
        except Exception:
            formatted_date = created_at_val
        notes_with_courses.append({
            'id': d.get('note_id_sql'),
            'title': d.get('title'),
            'content': summary,
            'username': d.get('username'),
            'college': d.get('college'),
            'department': d.get('department'),
            'class_name': d.get('class_name'),
            'course_id': d.get('course_id'),
            'course_name': None,
            'created_at': formatted_date,
            'is_public': d.get('is_public'),
            'file_count': 0,
            'editor_type': d.get('editor_type', 'html'),  # Add editor type
            'created_via': d.get('created_via', 'web')    # Add creation source
        })
    # 取得使用者已加入課程（簡易 join）
    # 注意：若課程資料尚未遷移，可返回空列表
    user_course_links = list(user_courses_col().find({'user_id': user_id}))
    course_ids = [uc.get('course_id') for uc in user_course_links if uc.get('course_id') is not None]
    courses = []
    if course_ids:
        # 我們假設 course_id 與資料欄位一致（若是 ObjectId 需調整）
        for c in courses_col().find({'_id': {'$in': course_ids}}):
            courses.append({'id': c.get('_id'), 'course_name': c.get('course_name'), 'instructor': c.get('instructor')})
    
    # 計算總頁數
    total_pages = (total_notes + per_page - 1) // per_page if total_notes > 0 else 1
    
    return render_template('School/my_note.html', 
                          notes=notes_with_courses,
                          courses=courses,
                          colleges=STUST_COLLEGES,
                          current_college=college,
                          current_department=department,
                          keyword=keyword,
                          public_only=public_only,
                          page=page,
                          total_pages=total_pages,
                          total_notes=total_notes)

# 筆記詳情頁面
@school_note_bp.route('/note/<int:note_id>')
def note_detail(note_id):
    # Mongo 優先
    mdoc = get_note_by_sql_id(note_id)
    if not mdoc:
        flash('找不到該筆記', 'error')
        return redirect(url_for('school_note.public_notes'))
    title = mdoc.get('title'); content = mdoc.get('content_html'); owner_id = mdoc.get('user_id')
    username = mdoc.get('username'); college = mdoc.get('college'); department = mdoc.get('department')
    class_name = mdoc.get('class_name'); course_id = mdoc.get('course_id'); created_at = mdoc.get('created_at')
    is_public = mdoc.get('is_public'); db_markdown_content = mdoc.get('content_md'); editor_type_db = mdoc.get('editor_type'); created_via = mdoc.get('created_via')
    
    # 預設 markdown_content 為空字符串
    markdown_content = db_markdown_content or ''
    
    # 檢查權限
    current_user_id = session.get('user_id')
    if not is_public and (not current_user_id or current_user_id != owner_id):
        flash('您沒有權限查看此筆記', 'error')
        return redirect(url_for('school_note.public_notes'))
    
    # 課程名稱/教師：Mongo 尚未實作對應 join，後續課程遷移再補
    course_name = None
    instructor = None
    
    # 從 JSON 文件獲取更完整的筆記內容（如果存在）
    full_content = content
    full_markdown_content = markdown_content
    note_data = {}
    if note_id:
        # 嘗試找到對應的 JSON 文件
        note_files = [f for f in os.listdir(NOTES_STORAGE_PATH) if f.startswith(f"{note_id}_")]
        if note_files:
            try:
                with open(os.path.join(NOTES_STORAGE_PATH, note_files[0]), 'r', encoding='utf-8') as f:
                    note_data = json.load(f)
                    if 'content' in note_data and note_data['content']:
                        full_content = note_data['content']
                    if 'markdown_content' in note_data and note_data['markdown_content']:
                        full_markdown_content = note_data['markdown_content']
            except Exception as e:
                print(f"讀取筆記文件時出錯: {e}")
    
    # (後續 course_files 已上方 Mongo 取得 file_list)
    
    # 格式化日期
    try:
        created_date = datetime.fromisoformat(created_at)
        formatted_date = created_date.strftime("%Y/%m/%d %H:%M")
    except Exception:
        formatted_date = created_at
    
    # 是否為筆記擁有者
    is_owner = current_user_id == owner_id if current_user_id else False
    
    # 取得附檔（改用 Mongo course_files 集合）
    file_list = []
    try:
        for f in course_files_col().find({'note_id_sql': note_id}):
            up_at = f.get('uploaded_at')
            try:
                up_fmt = datetime.fromisoformat(up_at).strftime('%Y/%m/%d %H:%M') if up_at else ''
            except Exception:
                up_fmt = up_at
            fsize = f.get('file_size') or 0
            if fsize < 1024 * 1024:
                size_fmt = f"{fsize/1024:.1f} KB" if fsize else '0 KB'
            else:
                size_fmt = f"{fsize/(1024*1024):.2f} MB"
            file_list.append({
                'id': str(f.get('_id')),
                'original': f.get('original_filename'),
                'stored': f.get('stored_filename'),
                'type': f.get('file_type'),
                'size': size_fmt,
                'description': f.get('description'),
                'uploaded_by': f.get('uploaded_by'),
                'uploaded_at': up_fmt,
                'is_image': (f.get('file_type') or '').startswith('image/'),
                'is_pdf': (f.get('file_type') or '').startswith('application/pdf') or (f.get('original_filename') or '').lower().endswith('.pdf'),
                'is_archive': (f.get('original_filename') or '').lower().endswith(('.zip', '.rar'))
            })
    except Exception:
        pass

    # 決定顯示格式和處理內容
    display_editor = editor_type_db or note_data.get('editor_type')
    if not display_editor:
        # 後相容: 若由 Discord 建立或 JSON 有 markdown_content 則以 markdown 顯示，否則 html
        if (note_data.get('created_via') == 'discord') or (full_markdown_content and full_markdown_content.strip()):
            display_editor = 'markdown'
        else:
            display_editor = 'html'
    
    # 處理顯示內容 - 如果是 markdown 格式，在伺服器端轉換為 HTML
    display_content = full_content
    if display_editor == 'markdown' and full_markdown_content:
        display_content = process_markdown(full_markdown_content)

    return render_template('School/note_detail.html',
                         note_id=note_id,
                         title=title,
                         content=display_content,  # 使用處理後的內容
                         markdown_content=full_markdown_content,
                         editor_type=display_editor,
                         created_via=created_via or note_data.get('created_via'),
                         username=username,
                         college=college,
                         department=department,
                         class_name=class_name,
                         course_id=course_id,
                         course_name=course_name,
                         instructor=instructor,
                         created_at=formatted_date,
                         is_public=is_public,
                         is_owner=is_owner,
                         files=file_list)

# 創建新筆記
@school_note_bp.route('/create', methods=['GET', 'POST'])
@login_required
def create_note():
    # 處理 get_departments 參數請求
    get_departments = request.args.get('get_departments')
    if get_departments:
        if get_departments in STUST_COLLEGES:
            departments = list(STUST_COLLEGES[get_departments].keys())
            return jsonify({'departments': departments})
        return jsonify({'departments': []})
    
    if request.method == 'GET':
        user_id = session['user_id']
        # 取得使用者已加入課程 (Mongo)
        user_course_links = list(user_courses_col().find({'user_id': user_id}))
        course_ids = [uc.get('course_id') for uc in user_course_links if uc.get('course_id') is not None]
        courses = []
        if course_ids:
            for c in courses_col().find({'_id': {'$in': course_ids}}):
                courses.append({'id': c.get('_id'), 'course_name': c.get('course_name'), 'instructor': c.get('instructor')})
        chosen = request.args.get('editor', '').lower().strip()
        if chosen in ('markdown','md'):
            chosen_editor = 'markdown'
        elif chosen in ('richtext','tinymce','html'):
            chosen_editor = 'richtext'
        else:
            chosen_editor = None
        return render_template('School/create_note.html', colleges=STUST_COLLEGES, courses=courses, chosen_editor=chosen_editor)
    elif request.method == 'POST':
        title = request.form.get('title', '')
        editor_mode = request.form.get('editor_mode', 'richtext')
        content = request.form.get('content', '')
        markdown_content = request.form.get('markdown_content', '')
        college = request.form.get('college', '')
        department = request.form.get('department', '')
        class_name = request.form.get('class_name', '')
        course_id = request.form.get('course_id', '')
        is_public = request.form.get('is_public') == 'on'
        
        # 記錄調試信息
        print(f"收到筆記表單提交: 標題={title}, 內容長度={len(content if content else '')}, Markdown長度={len(markdown_content if markdown_content else '')}")
        
        if not title:
            flash('標題不能為空', 'error')
            return redirect(url_for('school_note.create_note'))
        
        # 驗證依編輯器模式
        if editor_mode == 'markdown':
            if not markdown_content or markdown_content.strip() == '':
                flash('筆記內容不能為空', 'error')
                return redirect(url_for('school_note.create_note'))
        else:
            if not content or content.strip() == '':
                try:
                    raw_data = request.get_data()
                    if raw_data:
                        print(f"嘗試從raw_data獲取內容，長度={len(raw_data)}")
                except Exception as e:
                    print(f"讀取raw_data時出錯: {str(e)}")
                flash('筆記內容不能為空', 'error')
                return redirect(url_for('school_note.create_note'))
        
        user_id = session['user_id']
        username = session['username']
        
        try:
            if editor_mode != 'markdown' and content and len(content) > 5_000_000:
                content = content[:5_000_000] + "...(內容過長，已截斷)"
            if editor_mode == 'markdown' and markdown_content and len(markdown_content) > 5_000_000:
                markdown_content = markdown_content[:5_000_000] + "\n\n...(內容過長，已截斷)"
            editor_type = 'markdown' if editor_mode == 'markdown' else 'html'
            if editor_type == 'markdown':
                content_to_save = None
                md_to_save = markdown_content
            else:
                content_to_save = content
                md_to_save = None
            from Userfile.mongodb.db_mongo import create_note as mongo_create_note
            doc = mongo_create_note(
                title=title,
                user_id=user_id,
                username=username,
                content_html=content_to_save,
                content_md=md_to_save,
                college=college or None,
                department=department or None,
                class_name=class_name or None,
                course_id=course_id or None,
                is_public=is_public,
                editor_type=editor_type,
                created_via='web'
            )
            note_id = doc.get('note_id_sql')
            flash('筆記建立成功！', 'success')
            return redirect(url_for('school_note.note_detail', note_id=note_id))
        except Exception as e:
            traceback.print_exc()
            flash(f'建立筆記時發生錯誤: {e}', 'error')
            return redirect(url_for('school_note.create_note'))

# 編輯筆記
@school_note_bp.route('/edit/<int:note_id>', methods=['GET', 'POST'])
@login_required
def edit_note(note_id):
    # 處理 get_departments 參數請求
    get_departments = request.args.get('get_departments')
    if get_departments:
        if get_departments in STUST_COLLEGES:
            departments = list(STUST_COLLEGES[get_departments].keys())
            return jsonify({'departments': departments})
        return jsonify({'departments': []})
    
    user_id = session['user_id']
    
    # 預先定義連線/指標，避免例外未賦值
    conn = None
    cursor = None

    mdoc = get_note_by_sql_id(note_id)
    if not mdoc or mdoc.get('user_id') != user_id:
        flash('您沒有權限編輯此筆記', 'error')
        return redirect(url_for('school_note.my_notes'))
    title = mdoc.get('title'); content = mdoc.get('content_html'); college = mdoc.get('college'); department = mdoc.get('department')
    class_name = mdoc.get('class_name'); course_id = mdoc.get('course_id'); is_public = mdoc.get('is_public'); markdown_content = mdoc.get('content_md'); editor_type_db = mdoc.get('editor_type')
    
    if request.method == 'GET':
        user_course_links = list(user_courses_col().find({'user_id': user_id}))
        course_ids = [uc.get('course_id') for uc in user_course_links if uc.get('course_id') is not None]
        courses = []
        if course_ids:
            for c in courses_col().find({'_id': {'$in': course_ids}}):
                courses.append({'id': c.get('_id'), 'course_name': c.get('course_name'), 'instructor': c.get('instructor')})
        return render_template('School/edit_note.html',
                               note_id=note_id,
                               title=title,
                               content=content,
                               markdown_content=markdown_content,
                               editor_type=editor_type_db or 'html',
                               college=college,
                               department=department,
                               class_name=class_name,
                               course_id=course_id,
                               is_public=is_public,
                               colleges=STUST_COLLEGES,
                               courses=courses)
    
    elif request.method == 'POST':
        # 處理表單提交
        title = request.form.get('title', '')
        editor_mode = request.form.get('editor_mode', 'richtext')
        content = request.form.get('content', '')
        markdown_content = request.form.get('markdown_content', '')
        college = request.form.get('college', '')
        department = request.form.get('department', '')
        class_name = request.form.get('class_name', '')
        course_id = request.form.get('course_id', '')
        is_public = request.form.get('is_public') == 'on'
        
        # 記錄調試信息
        print(f"收到筆記編輯表單提交: 標題={title}, 內容長度={len(content if content else '')}, Markdown長度={len(markdown_content if markdown_content else '')}")
        
        if not title:
            flash('標題不能為空', 'error')
            return redirect(url_for('school_note.edit_note', note_id=note_id))
        
        if editor_mode == 'markdown':
            if not markdown_content or markdown_content.strip() == '':
                flash('筆記內容不能為空', 'error')
                return redirect(url_for('school_note.edit_note', note_id=note_id))
        else:
            if not content or content.strip() == '':
                try:
                    raw_data = request.get_data()
                    if raw_data:
                        print(f"嘗試從raw_data獲取內容，長度={len(raw_data)}")
                except Exception as e:
                    print(f"讀取raw_data時出錯: {str(e)}")
                flash('筆記內容不能為空', 'error')
                return redirect(url_for('school_note.edit_note', note_id=note_id))
        
        try:
            # 對內容進行簡單處理，防止過大內容
            if editor_mode != 'markdown' and content:
                if len(content) > 5000000:
                    content = content[:5000000] + "...(內容過長，已截斷)"
                    print("HTML內容過長，已截斷")
            if editor_mode == 'markdown' and markdown_content:
                if len(markdown_content) > 5000000:
                    markdown_content = markdown_content[:5000000] + "\n\n...(內容過長，已截斷)"
                    print("Markdown內容過長，已截斷")
            
            # 依模式保存單一內容
            editor_type = 'markdown' if editor_mode == 'markdown' else 'html'
            if editor_type == 'markdown':
                content_to_save = None
                markdown_to_save = markdown_content
            else:
                content_to_save = content
                markdown_to_save = None

            # Mongo 更新
            updated = update_note(
                note_id_sql=note_id,
                user_id=user_id,
                title=title,
                content_html=content_to_save,
                content_md=markdown_to_save,
                college=college or None,
                department=department or None,
                class_name=class_name or None,
                course_id=course_id or None,
                is_public=is_public,
                editor_type=editor_type
            )
            if not updated:
                flash('更新筆記失敗，無權限或筆記不存在', 'error')
                return redirect(url_for('school_note.my_notes'))

            flash('筆記更新成功！', 'success')
            return redirect(url_for('school_note.note_detail', note_id=note_id))
            
        except Exception as e:
            if conn:
                conn.rollback()
            error_details = traceback.format_exc()
            print(f"更新筆記時發生錯誤: {error_details}")
            flash(f'更新筆記時發生錯誤: {str(e)}', 'error')
            return redirect(url_for('school_note.edit_note', note_id=note_id))
        finally:
            if conn:
                conn.close()

# 刪除筆記
@school_note_bp.route('/delete/<int:note_id>', methods=['POST'])
@login_required
def delete_note(note_id):
    user_id = session['user_id']
    
    try:
        ok = mongo_delete_note(note_id, user_id)
        if not ok:
            flash('刪除筆記失敗，沒有權限或筆記不存在', 'error')
            return redirect(url_for('school_note.my_notes'))
        flash('筆記已成功刪除！', 'success')
        return redirect(url_for('school_note.my_notes'))
    except Exception as e:
        flash(f'刪除筆記時發生錯誤: {e}', 'error')
        return redirect(url_for('school_note.my_notes'))

def init_app(app):
    app.register_blueprint(school_note_bp)