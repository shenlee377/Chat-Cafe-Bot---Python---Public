import discord
from discord import app_commands
from discord.ext import commands
import os
import datetime
import mimetypes
import logging
import re
import io
import uuid
from typing import Optional

# Cloudflare R2 helpers
try:
    from Userfile.cloudflare.storage_cloudflare import (
        upload_bytes as r2_upload_bytes,
        generate_presigned_get as r2_presigned_get,
        guess_content_type as r2_guess_content_type,
        R2NotConfigured
    )
    _R2_AVAILABLE = True
except Exception as _r2e:  # 若尚未設定環境或缺套件，保留本地退回模式
    _R2_AVAILABLE = False
    _R2_IMPORT_ERROR = _r2e

# 移除 SQLite/JSON 依賴，改用 Mongo 資料層
from web.db_mongo import (
    create_note,
    update_note as mongo_update_note,
    delete_note as mongo_delete_note,
    find_notes,
    get_note_by_sql_id,
    notes_col,
    courses_col,
    user_courses_col,
    course_files_col,
    add_course_file,
    enroll_user_in_course,
    upsert_course,
)

# 南台科技大學各學院及科系列表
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

class NoteModal(discord.ui.Modal):
    """筆記建立的模態視窗 (Mongo 版)"""
    def __init__(self, cog, title="建立新筆記"):
        super().__init__(title=title)
        self.cog = cog
        self.note_title = discord.ui.TextInput(label="筆記標題", placeholder="請輸入筆記標題", required=True, max_length=100)
        self.add_item(self.note_title)
        self.note_content = discord.ui.TextInput(label="筆記內容", placeholder="請輸入筆記內容...", style=discord.TextStyle.paragraph, required=False, max_length=4000)
        self.add_item(self.note_content)

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        user_id = str(interaction.user.id)
        username = interaction.user.name
        try:
            doc = create_note(
                title=self.note_title.value,
                user_id=user_id,
                username=username,
                content_md=self.note_content.value,
                editor_type='markdown',
                created_via='discord',
                is_public=False
            )
            note_id = doc['note_id_sql']
            view = NoteClassificationView(self.cog, note_id)
            embed = discord.Embed(title="✅ 筆記建立成功", description=f"筆記「{self.note_title.value}」已成功建立！請繼續完成以下分類設定。", color=discord.Color.green())
            embed.add_field(name="筆記ID", value=str(note_id), inline=True)
            embed.add_field(name="公開狀態", value="私人", inline=True)
            embed.set_footer(text="請選擇以下分類選項，或點擊「跳過」稍後再進行分類設定")
            await interaction.followup.send(embed=embed, view=view, ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"❌ 建立筆記時發生錯誤: {e}", ephemeral=True)

class NoteClassificationView(discord.ui.View):
    """筆記分類設定視窗"""
    def __init__(self, cog, note_id):
        super().__init__(timeout=300)  # 5分鐘超時
        self.cog = cog
        self.note_id = note_id
        self.college = None
        self.department = None
        self.class_name = None
        self.course_id = None
        
        # 初始化下拉選單
        self.add_item(self.create_college_select())
    
    def create_college_select(self):
        """建立學院選單"""
        select = discord.ui.Select(
            placeholder="選擇學院...",
            options=[discord.SelectOption(label=college, value=college) for college in STUST_COLLEGES.keys()]
        )
        select.callback = self.on_college_select
        return select
    
    async def on_college_select(self, interaction: discord.Interaction):
        """選擇學院後的回調"""
        self.college = interaction.data["values"][0]
        
        # 更新筆記分類
        await self.update_note_classification(interaction)
        
        # 清除現有選項並新增系所選單
        self.clear_items()
        self.add_item(self.create_department_select())
        
        await interaction.response.edit_message(view=self)
    
    def create_department_select(self):
        """建立系所選單"""
        options = []
        for dept in STUST_COLLEGES[self.college].keys():
            options.append(discord.SelectOption(label=dept, value=dept))
        
        select = discord.ui.Select(placeholder="選擇系所...", options=options)
        select.callback = self.on_department_select
        return select
    
    async def on_department_select(self, interaction: discord.Interaction):
        """選擇系所後的回調"""
        self.department = interaction.data["values"][0]
        
        # 更新筆記分類
        await self.update_note_classification(interaction)
        
        # 更新視窗，新增班級輸入選項和課程選擇
        self.clear_items()
        
        # 新增班級按鈕
        class_button = discord.ui.Button(label="設定班級", style=discord.ButtonStyle.primary)
        class_button.callback = self.on_class_button_click
        self.add_item(class_button)
        
        # 新增課程按鈕
        course_button = discord.ui.Button(label="選擇課程", style=discord.ButtonStyle.primary)
        course_button.callback = self.on_course_button_click
        self.add_item(course_button)
        
        # 新增公開設定按鈕
        public_button = discord.ui.Button(label="設為公開", style=discord.ButtonStyle.success)
        public_button.callback = self.on_public_button_click
        self.add_item(public_button)
        
        # 完成按鈕
        done_button = discord.ui.Button(label="完成設定", style=discord.ButtonStyle.secondary)
        done_button.callback = self.on_done_button_click
        self.add_item(done_button)
        
        await interaction.response.edit_message(view=self)
    
    async def on_class_button_click(self, interaction: discord.Interaction):
        """點擊設定班級按鈕"""
        modal = ClassInputModal(self)
        await interaction.response.send_modal(modal)
    
    async def on_course_button_click(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        try:
            user_id = str(interaction.user.id)
            courses = list(courses_col().aggregate([
                {'$lookup': {
                    'from': 'user_courses',
                    'let': {'cid': '$course_name', 'course_id': '$_id'},
                    'pipeline': [
                        {'$match': {'$expr': {'$and': [ {'$eq': ['$course_id', '$_id']}, {'$eq': ['$user_id', user_id]} ]}}}
                    ],
                    'as': 'uc'
                }},
                {'$match': {'uc.0': {'$exists': True}}},
                {'$project': {'course_name': 1, 'instructor': 1}}
            ]))
            if not courses:
                await interaction.followup.send("您尚未加入任何課程。請先使用 `/課程加入` 加入課程。", ephemeral=True)
                return
            view = CourseSelectView(self, [(str(c.get('_id')), c.get('course_name'), c.get('instructor')) for c in courses])
            embed = discord.Embed(title="選擇關聯課程", description="請從下列您已加入的課程中選擇一個與筆記關聯：", color=discord.Color.blue())
            await interaction.followup.send(embed=embed, view=view, ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"❌ 獲取課程列表時發生錯誤: {e}", ephemeral=True)
    
    async def on_public_button_click(self, interaction: discord.Interaction):
        try:
            user_id = str(interaction.user.id)
            updated = mongo_update_note(self.note_id, user_id, is_public=True)
            if updated:
                await interaction.response.send_message("✅ 筆記已設為公開！", ephemeral=True)
            else:
                await interaction.response.send_message("❌ 更新失敗或無權限。", ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(f"❌ 設定筆記為公開時發生錯誤: {e}", ephemeral=True)
    
    async def on_done_button_click(self, interaction: discord.Interaction):
        try:
            doc = get_note_by_sql_id(self.note_id)
            if not doc:
                await interaction.response.send_message("❌ 找不到筆記資訊。", ephemeral=True)
                return
            embed = discord.Embed(title="✅ 筆記設定完成", description=f"筆記「{doc.get('title')}」的設定已完成！", color=discord.Color.green())
            embed.add_field(name="筆記ID", value=str(self.note_id), inline=True)
            embed.add_field(name="公開狀態", value="公開" if doc.get('is_public') else "私人", inline=True)
            for fld, label in [(doc.get('college'), '學院'), (doc.get('department'), '系所'), (doc.get('class_name'), '班級')]:
                if fld:
                    embed.add_field(name=label, value=str(fld), inline=True)
            if doc.get('course_id'):
                embed.add_field(name='課程', value=str(doc.get('course_id')), inline=True)
            self.clear_items()
            await interaction.response.edit_message(embed=embed, view=self)
        except Exception as e:
            await interaction.followup.send(f"❌ 完成筆記設定時發生錯誤: {e}", ephemeral=True)
    
    async def update_note_classification(self, interaction: discord.Interaction):
        try:
            user_id = str(interaction.user.id)
            mongo_update_note(
                self.note_id,
                user_id,
                college=self.college,
                department=self.department,
                class_name=self.class_name,
                course_id=self.course_id
            )
        except Exception as e:
            await interaction.followup.send(f"❌ 更新筆記分類時發生錯誤: {e}", ephemeral=True)

class ClassInputModal(discord.ui.Modal):
    """班級輸入對話框"""
    def __init__(self, parent_view):
        super().__init__(title="輸入班級資訊")
        self.parent_view = parent_view
        
        self.class_name = discord.ui.TextInput(
            label="班級",
            placeholder="例如：資工二甲、電機三乙...",
            required=True,
            max_length=20
        )
        self.add_item(self.class_name)
    
    async def on_submit(self, interaction: discord.Interaction):
        self.parent_view.class_name = self.class_name.value
        await self.parent_view.update_note_classification(interaction)
        await interaction.response.send_message(f"✅ 已設定班級: {self.class_name.value}", ephemeral=True)

class CourseSelectView(discord.ui.View):
    def __init__(self, parent_view, courses):
        super().__init__(timeout=180)
        self.parent_view = parent_view
        select = discord.ui.Select(placeholder="選擇一個課程...", options=[discord.SelectOption(label=f"{c_name} ({instructor})", value=str(course_id)) for course_id, c_name, instructor in courses])
        select.callback = self.on_course_select
        self.add_item(select)

    async def on_course_select(self, interaction: discord.Interaction):
        course_id = interaction.data['values'][0]
        self.parent_view.course_id = course_id
        await self.parent_view.update_note_classification(interaction)
        await interaction.response.send_message(f"✅ 已關聯課程: {course_id}", ephemeral=True)

class FileUploadModal(discord.ui.Modal):
    """上傳檔案的模態視窗"""
    def __init__(self, cog, note_id, note_title):
        super().__init__(title=f"上傳檔案到筆記: {note_title}")
        self.cog = cog
        self.note_id = note_id
        self.note_title = note_title
        
        self.description = discord.ui.TextInput(
            label="檔案描述",
            placeholder="請輸入檔案的描述或說明...",
            style=discord.TextStyle.paragraph,
            required=False,
            max_length=1000
        )
        self.add_item(self.description)
    
    async def on_submit(self, interaction: discord.Interaction):
        # 通知用戶如何上傳檔案
        embed = discord.Embed(
            title="📤 上傳檔案到筆記",
            description=f"請使用下方的 `/檔案上傳筆記` 指令來上傳檔案到筆記「{self.note_title}」(ID: {self.note_id})。\n\n請記得在指令中提供檔案附件，並使用以下筆記ID:",
            color=discord.Color.blue()
        )
        embed.add_field(name="筆記ID", value=str(self.note_id), inline=True)
        embed.add_field(name="檔案描述", value=self.description.value if self.description.value else "（無描述）", inline=False)
        embed.set_footer(text="提示: 請在執行指令時上傳檔案，並確保輸入正確的筆記ID")
        
        await interaction.response.send_message(embed=embed, ephemeral=True)

class SearchNotesModal(discord.ui.Modal):
    """搜尋筆記的模態視窗"""
    def __init__(self, cog):
        super().__init__(title="搜尋公開筆記")
        self.cog = cog
        
        self.keyword = discord.ui.TextInput(
            label="關鍵字",
            placeholder="請輸入要搜尋的關鍵字...",
            required=True,
            max_length=100
        )
        self.add_item(self.keyword)
    
    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        kw = self.keyword.value.strip()
        if not kw:
            await interaction.followup.send("❌ 請輸入關鍵字。", ephemeral=True)
            return
        try:
            # 使用全文索引 ($text)；若失敗退回 regex OR 查詢
            docs = []
            try:
                docs = list(notes_col().find({'is_public': True, '$text': {'$search': kw}}).sort('created_at', -1).limit(15))
            except Exception:
                regex = {'$regex': re.escape(kw), '$options': 'i'}
                docs = list(notes_col().find({'is_public': True, '$or': [
                    {'title': regex}, {'content_md': regex}, {'content_html': regex}
                ]}).sort('created_at', -1).limit(15))
            if not docs:
                await interaction.followup.send(f"📝 找不到包含「{kw}」的公開筆記。", ephemeral=True)
                return
            embed = discord.Embed(title=f"🔍 搜尋結果: {kw}", description=f"找到 {len(docs)} 個相關的公開筆記：", color=discord.Color.blue())
            for d in docs:
                preview_source = d.get('content_md') or d.get('content_html') or ''
                if d.get('content_html') and not d.get('content_md'):
                    # 去除 HTML 標籤
                    preview_source = re.sub('<[^<]+?>', '', d.get('content_html') or '')
                summary = None
                if preview_source:
                    summary = (preview_source[:50] + '...') if len(preview_source) > 50 else preview_source
                value = f"作者: {d.get('username') or '—'}"
                if d.get('college'): value += f" | 學院: {d.get('college')}"
                if d.get('department'): value += f" | 系所: {d.get('department')}"
                if d.get('course_id'): value += f" | 課程: {d.get('course_id')}"
                if summary: value += f"\n摘要: {summary}"
                embed.add_field(name=f"ID: {d.get('note_id_sql')} - {d.get('title')}", value=value, inline=False)
            embed.set_footer(text="使用 /筆記查看 <筆記ID> 來查看完整筆記內容")
            await interaction.followup.send(embed=embed, ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"❌ 搜尋筆記時發生錯誤: {e}", ephemeral=True)

class FlipClassCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.files_storage_path = os.path.join('Userfile', 'stust', 'course_files')
        if not os.path.exists(self.files_storage_path):
            os.makedirs(self.files_storage_path, exist_ok=True)

    def build_note_url(self, note_id: int) -> str:
        """組合筆記在網站的檢視連結。優先使用環境變數，否則退回本機。"""
        base = (
            os.environ.get('PUBLIC_BASE_URL')
            or os.environ.get('WEB_BASE_URL')
            or os.environ.get('SITE_URL')
            or os.environ.get('BASE_URL')
            or 'https://dashboard.coffeeshoptw.com/'
        )
        return f"{base.rstrip('/')}/notes/note/{note_id}"
    
    # 原本 SQLite 初始化已移除，Mongo 由索引建立自動處理

    # 統一處理 App Commands 的錯誤，避免顯示「該申請未受回應」
    @commands.Cog.listener()
    async def on_app_command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError):
        try:
            # 優先記錄詳細錯誤
            logging.error(f"App command error: {type(error).__name__}: {error}")
            import traceback
            logging.error('\n'.join(traceback.format_exception(type(error), error, error.__traceback__)))

            # 準備友善錯誤訊息
            msg = "❌ 指令執行時發生例外，請稍後再試。"

            # 如果互動尚未回應，直接回應；否則用 followup
            if not interaction.response.is_done():
                await interaction.response.send_message(msg, ephemeral=True)
            else:
                await interaction.followup.send(msg, ephemeral=True)
        except Exception as e:
            # 二次錯誤也記錄
            logging.error(f"Failed to handle app command error: {e}")
    
    # 課程管理相關指令
    
    # 移除 name_localizations 以兼容目前 discord.py 版本
    @app_commands.command(name="course_create", description="建立一個新的課程")
    @app_commands.describe(
        course_name="課程名稱",
        instructor="授課教師",
        course_code="課程代碼 (選填)",
        semester="學期 (例如: 112-2)",
        department="開課系所 (選填)"
    )
    async def create_course(
        self, 
        interaction: discord.Interaction, 
        course_name: str,
        instructor: str,
        course_code: str = None,
        semester: str = None,
        department: str = None
    ):
        """建立新課程"""
        await interaction.response.defer(ephemeral=True)
        
        user_id = str(interaction.user.id)
        
        # 檢查課程名稱長度
        if len(course_name) > 100:
            await interaction.followup.send("❌ 課程名稱過長，請保持在100字元以內。", ephemeral=True)
            return
        
        try:
            course_doc = upsert_course(course_name, instructor=instructor, course_code=course_code, semester=semester, department=department)
            enroll_user_in_course(user_id, course_doc.get('course_id_sql'))
            embed = discord.Embed(title="✅ 課程建立成功", description=f"課程「{course_name}」已成功建立！", color=discord.Color.green())
            embed.add_field(name="課程ID", value=str(course_doc.get('course_id_sql')), inline=True)
            embed.add_field(name="授課教師", value=instructor, inline=True)
            if course_code: embed.add_field(name="課程代碼", value=course_code, inline=True)
            if semester: embed.add_field(name="學期", value=semester, inline=True)
            if department: embed.add_field(name="開課系所", value=department, inline=True)
            embed.set_footer(text="其他用戶可使用 /課程加入 加入此課程")
            await interaction.followup.send(embed=embed, ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"❌ 建立課程時發生錯誤: {e}", ephemeral=True)
    
    @app_commands.command(name="course_join", description="加入一個現有的課程")
    @app_commands.describe(course_id="課程ID")
    async def join_course(self, interaction: discord.Interaction, course_id: int):
        """加入現有課程"""
        await interaction.response.defer(ephemeral=True)
        
        user_id = str(interaction.user.id)
        
        try:
            doc = courses_col().find_one({'course_id_sql': course_id})
            if not doc:
                await interaction.followup.send("❌ 找不到該課程。請確認課程ID是否正確。", ephemeral=True)
                return
            enroll_user_in_course(user_id, doc.get('course_id_sql'))
            embed = discord.Embed(title="✅ 成功加入課程", description=f"您已成功加入課程「{doc.get('course_name')}」！", color=discord.Color.green())
            embed.add_field(name="課程ID", value=str(doc.get('course_id_sql')), inline=True)
            embed.add_field(name="授課教師", value=doc.get('instructor') or '—', inline=True)
            await interaction.followup.send(embed=embed, ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"❌ 加入課程時發生錯誤: {e}", ephemeral=True)
    
    @app_commands.command(name="course_list", description="顯示課程列表")
    @app_commands.describe(
        show_all="是否顯示所有課程 (預設只顯示您已加入的課程)",
        department="依系所篩選",
        semester="依學期篩選 (例如: 112-2)"
    )
    async def list_courses(
        self, 
        interaction: discord.Interaction, 
        show_all: bool = False,
        department: str = None,
        semester: str = None
    ):
        """列出課程"""
        await interaction.response.defer(ephemeral=True)
        
        user_id = str(interaction.user.id)
        
        try:
            pipeline = []
            match = {}
            if not show_all:
                pipeline.append({'$lookup': {
                    'from': 'user_courses',
                    'localField': 'course_id_sql',
                    'foreignField': 'course_id',
                    'as': 'uc'
                }})
                pipeline.append({'$match': {'uc.user_id': user_id}})
            if department:
                match['department'] = department
            if semester:
                match['semester'] = semester
            if match:
                pipeline.append({'$match': match})
            pipeline.append({'$limit': 25})
            courses = list(courses_col().aggregate(pipeline))
            if not courses:
                await interaction.followup.send("📚 沒有課程資料。" if show_all else "📚 您尚未加入任何課程。", ephemeral=True)
                return
            embed = discord.Embed(title="📚 課程列表", description="以下是" + ("所有課程" if show_all else "您已加入的課程") + "：", color=discord.Color.blue())
            for c in courses:
                value = f"授課教師: {c.get('instructor') or '—'}"
                if c.get('department'): value += f"\n系所: {c.get('department')}"
                if c.get('semester'): value += f"\n學期: {c.get('semester')}"
                if c.get('course_code'): value += f"\n課程代碼: {c.get('course_code')}"
                embed.add_field(name=f"ID: {c.get('course_id_sql')} - {c.get('course_name')}", value=value, inline=False)
            await interaction.followup.send(embed=embed, ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"❌ 列出課程時發生錯誤: {e}", ephemeral=True)
            
    @app_commands.command(name="course_leave", description="退出已加入的課程")
    @app_commands.describe(course_id="要退出的課程ID")
    async def leave_course(self, interaction: discord.Interaction, course_id: int):
        """退出已加入的課程"""
        await interaction.response.defer(ephemeral=True)
        
        user_id = str(interaction.user.id)
        
        try:
            doc = courses_col().find_one({'course_id_sql': course_id})
            if not doc:
                await interaction.followup.send("❌ 找不到該課程。", ephemeral=True)
                return
            user_courses_col().delete_one({'user_id': user_id, 'course_id': doc.get('course_id_sql')})
            embed = discord.Embed(title="✅ 成功退出課程", description=f"您已成功退出課程「{doc.get('course_name')}」！", color=discord.Color.green())
            await interaction.followup.send(embed=embed, ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"❌ 退出課程時發生錯誤: {e}", ephemeral=True)
    
    # 修改筆記建立指令，使用模態視窗
    @app_commands.command(name="note_create", description="建立一個新的課程筆記")
    async def create_note(self, interaction: discord.Interaction):
        """使用模態視窗建立新筆記"""
        modal = NoteModal(self)
        await interaction.response.send_modal(modal)
    
    @app_commands.command(name="note_edit_category", description="編輯筆記的分類設定")
    @app_commands.describe(note_id="要編輯分類的筆記ID")
    async def edit_note_classification(self, interaction: discord.Interaction, note_id: int):
        """編輯筆記分類設定"""
        await interaction.response.defer(ephemeral=True)
        
        user_id = str(interaction.user.id)
        
        try:
            doc = get_note_by_sql_id(note_id)
            if not doc:
                await interaction.followup.send("❌ 找不到該筆記。", ephemeral=True)
                return
            if doc.get('user_id') != user_id:
                await interaction.followup.send("❌ 您沒有權限編輯此筆記的分類。", ephemeral=True)
                return
            view = NoteClassificationView(self, note_id)
            embed = discord.Embed(title="📝 編輯筆記分類", description=f"請為筆記「{doc.get('title')}」設定分類：", color=discord.Color.blue())
            await interaction.followup.send(embed=embed, view=view, ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"❌ 編輯筆記分類時發生錯誤: {e}", ephemeral=True)
    
    @app_commands.command(name="note_list", description="查看你的筆記列表或公開的筆記")
    @app_commands.describe(
        show_public="是否顯示所有公開筆記 (預設顯示自己的筆記)",
        college="依學院篩選",
        department="依系所篩選",
        course_id="依課程ID篩選"
    )
    async def list_notes(
        self, 
        interaction: discord.Interaction, 
        show_public: bool = False,
        college: str = None,
        department: str = None,
        course_id: int = None
    ):
        """列出用戶自己的筆記或公開的筆記"""
        await interaction.response.defer(ephemeral=True)
        
        user_id = str(interaction.user.id)
        
        try:
            filter_q = {}
            if show_public:
                filter_q['is_public'] = True
            else:
                filter_q['user_id'] = user_id
            if college:
                filter_q['college'] = college
            if department:
                filter_q['department'] = department
            if course_id:
                filter_q['course_id'] = course_id
            items, _ = find_notes(filter_q, per_page=25)
            if not items:
                await interaction.followup.send("📝 沒有找到符合條件的筆記。", ephemeral=True)
                return
            embed = discord.Embed(title="📚 筆記列表", description="以下是" + ("公開的筆記" if show_public else "你的筆記") + "：", color=discord.Color.blue())
            for doc in items:
                value = ''
                if doc.get('college'): value += f"學院: {doc.get('college')}\n"
                if doc.get('department'): value += f"系所: {doc.get('department')}\n"
                if doc.get('course_id'): value += f"課程: {doc.get('course_id')}\n"
                if not value:
                    value = f"建立於: {doc.get('created_at')}"
                embed.add_field(name=f"ID: {doc.get('note_id_sql')} - {doc.get('title')}", value=value, inline=False)
            await interaction.followup.send(embed=embed, ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"❌ 列出筆記時發生錯誤: {e}", ephemeral=True)
    
    @app_commands.command(name="note_search", description="搜尋公開筆記")
    async def search_notes(self, interaction: discord.Interaction):
        """搜尋公開筆記"""
        modal = SearchNotesModal(self)
        await interaction.response.send_modal(modal)

    @app_commands.command(name="note_view", description="查看指定筆記內容")
    @app_commands.describe(note_id="筆記ID")
    async def view_note(self, interaction: discord.Interaction, note_id: int):
        """查看單一筆記內容，依筆記格式做對應呈現。"""
        await interaction.response.defer(ephemeral=True)

        user_id = str(interaction.user.id)
        try:
            doc = get_note_by_sql_id(note_id)
            if not doc:
                await interaction.followup.send("❌ 找不到該筆記。", ephemeral=True)
                return
            if not (doc.get('is_public') or doc.get('user_id') == user_id):
                await interaction.followup.send("❌ 您沒有權限查看此筆記。", ephemeral=True)
                return
            note_url = self.build_note_url(note_id)
            title = doc.get('title')
            editor_type = doc.get('editor_type') or ('markdown' if doc.get('content_md') else 'html')
            created_at = doc.get('created_at')
            if editor_type == 'markdown' and (doc.get('content_md') or '').strip():
                text = doc.get('content_md') or ''
                snippet = text if len(text) <= 1900 else text[:1900] + '...'
                embed = discord.Embed(title=f"📝 {title}", description=snippet, color=discord.Color.blue())
                embed.add_field(name="作者", value=doc.get('username') or '—', inline=True)
                embed.add_field(name="公開", value=('是' if doc.get('is_public') else '否'), inline=True)
                for fld, label in [(doc.get('college'), '學院'), (doc.get('department'), '系所'), (doc.get('course_id'), '課程')]:
                    if fld: embed.add_field(name=label, value=str(fld), inline=True)
                embed.add_field(name="在網頁查看", value=f"[點我開啟]({note_url})", inline=False)
                embed.set_footer(text=f"筆記ID: {note_id} | 於 {created_at} 建立")
                await interaction.followup.send(embed=embed, ephemeral=True)
                return
            guide = ("此筆記為富文本格式。Discord 無法直接呈現 HTML 內容。\n\n"
                     f"請使用下方按鈕前往網頁檢視完整內容。若需附件列表，請使用指令：`/筆記檔案列表 note_id:{note_id}`")
            embed = discord.Embed(title=f"📝 {title}", description=guide, color=discord.Color.orange())
            embed.add_field(name="作者", value=doc.get('username') or '—', inline=True)
            embed.add_field(name="公開", value=('是' if doc.get('is_public') else '否'), inline=True)
            for fld, label in [(doc.get('college'), '學院'), (doc.get('department'), '系所'), (doc.get('course_id'), '課程')]:
                if fld: embed.add_field(name=label, value=str(fld), inline=True)
            embed.set_footer(text=f"筆記ID: {note_id} | 於 {created_at} 建立")
            view = discord.ui.View()
            view.add_item(discord.ui.Button(label="在網頁查看", url=note_url, style=discord.ButtonStyle.link))
            await interaction.followup.send(embed=embed, view=view, ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"❌ 查看筆記時發生錯誤: {e}", ephemeral=True)
    
    @app_commands.command(name="note_attach", description="為現有筆記附加檔案")
    @app_commands.describe(note_id="要附加檔案的筆記ID")
    async def attach_file_to_note(self, interaction: discord.Interaction, note_id: int):
        """為筆記附加檔案"""
        # 不使用defer，因為我們需要直接發送模態視窗
        user_id = str(interaction.user.id)
        
        try:
            doc = get_note_by_sql_id(note_id)
            if not doc:
                await interaction.response.send_message("❌ 找不到該筆記。", ephemeral=True)
                return
            if doc.get('user_id') != user_id:
                await interaction.response.send_message("❌ 您沒有權限為此筆記附加檔案。", ephemeral=True)
                return
            modal = FileUploadModal(self, note_id, doc.get('title'))
            await interaction.response.send_modal(modal)
        except Exception as e:
            await interaction.response.send_message(f"❌ 為筆記附加檔案時發生錯誤: {e}", ephemeral=True)
    
    @app_commands.command(name="file_upload_note", description="上傳檔案並關聯到現有筆記")
    @app_commands.describe(
        file="要上傳的檔案",
        note_id="關聯的筆記ID (必填)",
        description="檔案描述"
    )
    async def upload_file_to_note(
        self, 
        interaction: discord.Interaction, 
        file: discord.Attachment,
        note_id: int,
        description: str = ""
    ):
        """上傳檔案到指定筆記"""
        await interaction.response.defer(ephemeral=True)
        
        user_id = str(interaction.user.id)
        username = interaction.user.name
        
        # 檢查檔案大小限制 (25MB，受 Discord 附件限制影響)
        if file.size > 25 * 1024 * 1024:
            await interaction.followup.send("❌ 檔案大小超過限制 (最大25MB，受 Discord 附件限制)。", ephemeral=True)
            return

        # 允許的副檔案 (新增影音/音訊格式)
        file_ext = os.path.splitext(file.filename)[1].lower()
        allowed_extensions = [
            '.pdf', '.doc', '.docx', '.ppt', '.pptx', '.xls', '.xlsx',
            '.jpg', '.jpeg', '.png', '.gif', '.txt', '.zip', '.rar',
            '.mp3', '.wav', '.m4a', '.flac', '.aac', '.ogg', '.oga',
            '.mp4', '.mov', '.mkv', '.avi', '.webm'
        ]
        if file_ext not in allowed_extensions:
            await interaction.followup.send(
                f"❌ 不支援的檔案類型。支援的類型: {', '.join(allowed_extensions)}",
                ephemeral=True
            )
            return

        # MIME 類型 (優先用 R2 guess)
        if _R2_AVAILABLE:
            try:
                file_type = r2_guess_content_type(file.filename)
            except Exception:
                file_type = mimetypes.guess_type(file.filename)[0] or 'application/octet-stream'
        else:
            file_type = mimetypes.guess_type(file.filename)[0] or 'application/octet-stream'

        try:
            doc = get_note_by_sql_id(note_id)
            if not doc:
                await interaction.followup.send("❌ 找不到該筆記。", ephemeral=True)
                return
            if doc.get('user_id') != user_id:
                await interaction.followup.send("❌ 您沒有權限為此筆記附加檔案。", ephemeral=True)
                return

            # 讀取檔案資料 (bytes)
            data = await file.read()

            storage_mode = 'local'
            stored_identifier = None
            r2_public_link = None

            if _R2_AVAILABLE:
                try:
                    # 以 notes/<note_id>/ 日期目錄 + uuid 產生唯一 key
                    date_prefix = datetime.datetime.utcnow().strftime('%Y/%m/%d')
                    stored_identifier = f"notes/{note_id}/{date_prefix}/{uuid.uuid4().hex}{file_ext}"
                    ok = r2_upload_bytes(stored_identifier, data, content_type=file_type, acl='private')
                    if not ok:
                        raise RuntimeError('R2 上傳失敗 (upload_bytes 回傳 False)')
                    storage_mode = 'r2'
                except R2NotConfigured as cfg_err:
                    # 回退到本地
                    logging.warning(f"R2 未設定，改用本地儲存: {cfg_err}")
                except Exception as cloud_err:
                    logging.error(f"R2 上傳失敗，改用本地儲存: {cloud_err}")

            if storage_mode != 'r2':
                # 本地備援儲存
                timestamp = datetime.datetime.now().strftime('%Y%m%d%H%M%S')
                safe_filename = f"{timestamp}_{user_id}{file_ext}"
                file_path = os.path.join(self.files_storage_path, safe_filename)
                with open(file_path, 'wb') as fh:
                    fh.write(data)
                stored_identifier = safe_filename

            fdoc = add_course_file(
                note_id_sql=note_id,
                original=file.filename,
                stored=stored_identifier,
                file_type=file_type,
                file_size=file.size,
                description=description,
                user_id=user_id,
                username=username,
                course_id=doc.get('course_id'),
                college=doc.get('college'),
                department=doc.get('department'),
                class_name=doc.get('class_name'),
                is_public=doc.get('is_public'),
                storage=storage_mode  # 可能資料層未存此欄，若忽略不影響
            )

            embed = discord.Embed(
                title="✅ 檔案上傳成功",
                description=f"檔案「{file.filename}」已成功上傳並關聯到筆記「{doc.get('title')}」！",
                color=discord.Color.green()
            )
            embed.add_field(name="檔案ID", value=str(fdoc.get('_id')), inline=True)
            embed.add_field(name="筆記ID", value=str(note_id), inline=True)
            size_display = f"{file.size / 1024:.1f} KB" if file.size < 1024 * 1024 else f"{file.size / (1024*1024):.2f} MB"
            embed.add_field(name="檔案大小", value=size_display, inline=True)
            embed.add_field(name="儲存方式", value=('Cloudflare R2' if storage_mode=='r2' else '本機'), inline=True)
            embed.add_field(name="公開狀態", value="公開" if doc.get('is_public') else "私人", inline=True)
            if description:
                embed.add_field(name="描述", value=description, inline=False)
            if doc.get('course_id'):
                embed.add_field(name="關聯課程", value=str(doc.get('course_id')), inline=True)
            if storage_mode == 'r2':
                try:
                    # 產生短效下載連結 (10 分鐘)
                    url = r2_presigned_get(stored_identifier, expires_in=600)
                    embed.add_field(name="臨時下載連結", value=f"[點此下載]({url}) (10分鐘內有效)", inline=False)
                except Exception as _e:
                    logging.warning(f"生成 R2 下載連結失敗: {_e}")

            await interaction.followup.send(embed=embed, ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"❌ 上傳檔案時發生錯誤: {e}", ephemeral=True)
            # 若本地寫入檔案後失敗，進行清理
            if 'storage_mode' in locals() and storage_mode != 'r2' and 'stored_identifier' in locals():
                fp = os.path.join(self.files_storage_path, stored_identifier)
                if os.path.exists(fp):
                    try:
                        os.remove(fp)
                    except Exception:
                        pass
    
    @app_commands.command(name="筆記檔案列表", description="查看特定筆記的所有附加檔案")
    @app_commands.describe(note_id="筆記ID")
    async def list_note_files(self, interaction: discord.Interaction, note_id: int):
        """列出特定筆記的附加檔案"""
        await interaction.response.defer(ephemeral=True)
        
        user_id = str(interaction.user.id)
        
        try:
            note_doc = get_note_by_sql_id(note_id)
            if not note_doc:
                await interaction.followup.send("❌ 找不到該筆記。", ephemeral=True)
                return
            if not (note_doc.get('is_public') or note_doc.get('user_id') == user_id):
                await interaction.followup.send("❌ 您沒有權限查看此筆記的檔案。", ephemeral=True)
                return
            files = list(course_files_col().find({'note_id_sql': note_id}).sort('uploaded_at', -1))
            if not files:
                await interaction.followup.send(f"📝 筆記「{note_doc.get('title')}」沒有附加任何檔案。", ephemeral=True)
                return
            embed = discord.Embed(title=f"📎 筆記「{note_doc.get('title')}」的附加檔案", description=f"以下是筆記ID: {note_id} 的所有附加檔案：", color=discord.Color.blue())
            for fdoc in files:
                file_size = fdoc.get('file_size') or 0
                size_str = f"{file_size / 1024:.1f} KB" if file_size < 1024 * 1024 else f"{file_size / (1024 * 1024):.2f} MB"
                ft = fdoc.get('file_type') or ''
                type_display = '未知'
                if ft:
                    if 'pdf' in ft: type_display = 'PDF文件'
                    elif 'word' in ft or 'doc' in ft: type_display = 'Word文件'
                    elif 'powerpoint' in ft or 'presentation' in ft: type_display = 'PowerPoint幻燈片'
                    elif 'excel' in ft or 'spreadsheet' in ft: type_display = 'Excel表格'
                    elif 'image' in ft: type_display = '圖片'
                    elif 'zip' in ft or 'rar' in ft: type_display = '壓縮檔'
                    elif 'text' in ft: type_display = '文字檔'
                    else: type_display = ft.split('/')[-1].upper()
                value = f"類型: {type_display}\n大小: {size_str}\n上傳時間: {fdoc.get('uploaded_at')}"
                if fdoc.get('description'): value += f"\n描述: {fdoc.get('description')}"
                embed.add_field(name=f"ID: {fdoc.get('_id')} - {fdoc.get('original_filename')}", value=value, inline=False)
            embed.set_footer(text="使用 /檔案下載 <檔案ID> 來下載檔案")
            await interaction.followup.send(embed=embed, ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"❌ 列出筆記檔案時發生錯誤: {e}", ephemeral=True)
    
    @app_commands.command(name="檔案列表", description="查看課程相關檔案列表")
    @app_commands.describe(
        show_public="是否顯示所有公開檔案 (預設顯示自己的檔案)",
        college="依學院篩選",
        department="依系所篩選",
        course_id="依課程ID篩選",
        file_type="依檔案類型篩選 (pdf, doc, ppt, image等)"
    )
    async def list_files(
        self, 
        interaction: discord.Interaction, 
        show_public: bool = False,
        college: str = None,
        department: str = None,
        course_id: int = None,
        file_type: str = None
    ):
        """列出檔案"""
        await interaction.response.defer(ephemeral=True)
        
        user_id = str(interaction.user.id)
        
        try:
            query = {}
            if show_public:
                query['is_public'] = True
            else:
                query['user_id'] = user_id
            if college: query['college'] = college
            if department: query['department'] = department
            if course_id: query['course_id'] = course_id
            if file_type:
                # 只作簡化型別辨識
                if file_type.lower() == 'image':
                    query['file_type'] = {'$regex': '^image/'}
                else:
                    query['file_type'] = {'$regex': file_type.lower()}
            files = list(course_files_col().find(query).sort('uploaded_at', -1).limit(25))
            if not files:
                await interaction.followup.send("📁 沒有找到符合條件的檔案。", ephemeral=True)
                return
            embed = discord.Embed(title="📚 檔案列表", description="以下是" + ("公開的檔案" if show_public else "你的檔案") + "：", color=discord.Color.blue())
            for fdoc in files:
                file_size = fdoc.get('file_size') or 0
                size_str = f"{file_size / 1024:.1f} KB" if file_size < 1024 * 1024 else f"{file_size / (1024 * 1024):.2f} MB"
                ft = fdoc.get('file_type') or ''
                type_display = '未知'
                if ft:
                    if 'pdf' in ft: type_display = 'PDF文件'
                    elif 'word' in ft or 'doc' in ft: type_display = 'Word文件'
                    elif 'powerpoint' in ft or 'presentation' in ft: type_display = 'PowerPoint幻燈片'
                    elif 'excel' in ft or 'spreadsheet' in ft: type_display = 'Excel表格'
                    elif 'image' in ft: type_display = '圖片'
                    elif 'zip' in ft or 'rar' in ft: type_display = '壓縮檔'
                    elif 'text' in ft: type_display = '文字檔'
                    else: type_display = ft.split('/')[-1].upper()
                value = f"大小: {size_str}\n類型: {type_display}\n上傳者: {fdoc.get('username') or '—'}"
                if fdoc.get('description'): value += f"\n描述: {fdoc.get('description')}"
                if fdoc.get('course_id'): value += f"\n課程: {fdoc.get('course_id')}"
                if fdoc.get('college'): value += f"\n學院: {fdoc.get('college')}"
                if fdoc.get('department'): value += f"\n系所: {fdoc.get('department')}"
                if fdoc.get('note_id_sql'): value += f"\n關聯筆記: {fdoc.get('note_id_sql')}"
                embed.add_field(name=f"ID: {fdoc.get('_id')} - {fdoc.get('original_filename')}", value=value, inline=False)
            embed.set_footer(text="使用 /檔案下載 <檔案ID> 來下載檔案")
            await interaction.followup.send(embed=embed, ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"❌ 列出檔案時發生錯誤: {e}", ephemeral=True)
    
    @app_commands.command(name="檔案下載", description="獲取檔案的下載連結")
    @app_commands.describe(file_id="要下載的檔案ID")
    async def download_file(self, interaction: discord.Interaction, file_id: int):
        """獲取檔案下載"""
        await interaction.response.defer(ephemeral=True)
        
        user_id = str(interaction.user.id)
        
        try:
            fdoc = course_files_col().find_one({'_id': file_id}) if not isinstance(file_id, int) else course_files_col().find_one({'_id': file_id})
            if not fdoc:
                await interaction.followup.send("❌ 找不到該檔案。", ephemeral=True)
                return
            owner_id = fdoc.get('user_id')
            is_public = fdoc.get('is_public')
            course_id = fdoc.get('course_id')
            note_id = fdoc.get('note_id_sql')
            has_permission = False
            if is_public or owner_id == user_id:
                has_permission = True
            elif course_id and user_courses_col().find_one({'user_id': user_id, 'course_id': course_id}):
                has_permission = True
            elif note_id:
                ndoc = get_note_by_sql_id(note_id)
                if ndoc and ndoc.get('is_public'): has_permission = True
            if not has_permission:
                await interaction.followup.send("❌ 您沒有權限下載此檔案。", ephemeral=True)
                return
            stored_identifier = fdoc.get('stored_filename')
            # 判斷是否為 R2：優先檢視 storage 欄位；否則以路徑特徵判斷
            local_path = os.path.join(self.files_storage_path, stored_identifier)
            use_r2 = _R2_AVAILABLE and (
                fdoc.get('storage') == 'r2' or
                ('/' in stored_identifier and not os.path.exists(local_path))
            )

            course_files_col().update_one({'_id': fdoc['_id']}, {'$inc': {'download_count': 1}})

            if use_r2:
                try:
                    url = r2_presigned_get(stored_identifier, expires_in=600)
                    embed = discord.Embed(
                        title=f"📥 下載檔案: {fdoc.get('original_filename')}",
                        description="請使用下方連結下載 (10 分鐘內有效)",
                        color=discord.Color.blue()
                    )
                    embed.add_field(name="臨時下載連結", value=f"[點此下載]({url})", inline=False)
                    await interaction.followup.send(embed=embed, ephemeral=True)
                    return
                except Exception as _e:
                    logging.error(f"R2 產生下載連結失敗，回退本地: {_e}")
            # 本地回退
            if not os.path.exists(local_path):
                await interaction.followup.send("❌ 檔案已不存在 (本地/R2)。", ephemeral=True)
                return
            with open(local_path, 'rb') as fh:
                data = fh.read()
            discord_file = discord.File(io.BytesIO(data), filename=fdoc.get('original_filename'))
            await interaction.followup.send(
                f"📥 這是您請求的檔案「{fdoc.get('original_filename')}」(本地備援)。",
                file=discord_file,
                ephemeral=True
            )
        except Exception as e:
            await interaction.followup.send(f"❌ 下載檔案時發生錯誤: {e}", ephemeral=True)

async def setup(bot):
    await bot.add_cog(FlipClassCog(bot))