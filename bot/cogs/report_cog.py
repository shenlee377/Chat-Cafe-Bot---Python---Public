import discord
import os
import datetime
import asyncio
import hashlib
from pymongo import ASCENDING
from discord.ext import commands

# Import the new input handler
try:
    from bot.utils.input_handler import StepByStepInput, ConfirmationView, validate_discord_id, validate_not_empty
except ImportError:
    # Fallback if import fails
    StepByStepInput = None
    ConfirmationView = None
    def validate_discord_id(x): return True
    def validate_not_empty(x): return bool(x.strip())

current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(os.path.dirname(current_dir))

# 動態導入 convert_to_sql
import sys
if project_root not in sys.path:
    sys.path.insert(0, project_root)

try:
    from Userfile.convert_to_sql import convert_to_sql  # 可選：保留文字備份
except ImportError:
    def convert_to_sql(report_data, sql_file_path):
        pass

# Mongo
from Userfile.mongodb.db_mongo import get_note_db
try:
    # 與後台共用遞增序列
    from web.db_mongo import get_next_sequence
except Exception:
    def get_next_sequence(name: str):
        return int(datetime.datetime.utcnow().timestamp())  # 後備，避免崩潰

def reports_col():
    # 與後台 /admin/reports 使用同一集合
    return get_note_db()['reports']

def ensure_indexes():
    try:
        col = reports_col()
        col.create_index('id_sql', unique=True)
        col.create_index('report_id', unique=True)
        col.create_index('reporter_id')
        col.create_index('reported_id')
        col.create_index('status')
        col.create_index([('created_at', ASCENDING)])
    except Exception as e:
        print('[ReportCog] index error', e)

def hash_report(report_data):
    report_string = ''.join(str(x) for x in report_data)
    return hashlib.sha256(report_string.encode('utf-8')).hexdigest()

class ReportModal(discord.ui.Modal, title="檢舉表單"):
    violation_type = discord.ui.TextInput(label="違規類型", placeholder="如：騷擾、詐騙、謾罵等", required=True, max_length=20)
    violation_reason = discord.ui.TextInput(label="違規原因", placeholder="請描述違規內容", required=True, style=discord.TextStyle.paragraph, max_length=200)
    reported_id = discord.ui.TextInput(label="被檢舉者ID", placeholder="請填寫對方的 Discord ID", required=True, max_length=32)

    def __init__(self, bot):
        super().__init__()
        self.bot = bot

    async def on_submit(self, interaction: discord.Interaction):
        case_number = f"CASE-{datetime.datetime.now().strftime('%Y%m%d%H%M%S')}"
        timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        base_doc = {
            'id_sql': get_next_sequence('reports'),
            'report_id': case_number,  # 後台也有 report_id 欄位
            'reporter_id': str(interaction.user.id),
            'reporter': f"{interaction.user.name}#{interaction.user.discriminator}",
            'reported_id': self.reported_id.value,
            'reported_user': self.reported_id.value,  # 先用 ID 佔位，之後可嘗試抓 username
            'type': self.violation_type.value,
            'content': self.violation_reason.value,
            'status': 'pending',
            'evidences': [],
            'timestamp': timestamp,
            'created_at': datetime.datetime.utcnow().isoformat(),
            'updated_at': datetime.datetime.utcnow().isoformat()
        }
        report_hash = hash_report([
            base_doc['report_id'], base_doc['reporter_id'], base_doc['reported_id'],
            base_doc['type'], base_doc['content'], '待補上傳', base_doc['timestamp']
        ])
        # 備份私訊與請求證據
        try:
            msg = (
                f"您已提交檢舉：\n案件編號: {case_number}\n被檢舉人ID: {self.reported_id.value}\n違規類型: {self.violation_type.value}\n違規原因: {self.violation_reason.value}\n\n請直接回覆本訊息上傳證據圖片或連結（可多張，若無可忽略）。"
            )
            prompt_msg = await interaction.user.send(msg)
        except Exception:
            await interaction.response.send_message("無法發送私訊，請確認您已開啟私訊。", ephemeral=True)
            return
        await interaction.response.send_message("檢舉已提交，請至私訊上傳證據圖片或連結。", ephemeral=True)
        # 等待用戶回覆證據
        def check(m):
            return m.author == interaction.user and m.channel == prompt_msg.channel
        try:
            response = await self.bot.wait_for('message', timeout=300.0, check=check)
            if response.attachments:
                evidence = [att.url for att in response.attachments]
            elif response.content:
                evidence = [response.content]
            else:
                evidence = []
        except asyncio.TimeoutError:
            evidence = []
        except Exception:
            evidence = []
        # Mongo insert
        try:
            doc = {
                **base_doc,
                'evidences': [{'kind': 'link', 'url': url, 'added_at': datetime.datetime.utcnow().isoformat()} for url in evidence],
                'hash': report_hash,
            }
            reports_col().insert_one(doc)
        except Exception as e:
            await interaction.user.send(f"資料庫儲存失敗: {e}")
            return
        # 備份更新
        try:
            backup_msg = (
                f"您的檢舉已完整備份：\n案件編號: {case_number}\n被檢舉人ID: {self.reported_id.value}\n違規類型: {self.violation_type.value}\n違規原因: {self.violation_reason.value}\n證據張數: {len(evidence)}\n時間: {timestamp}"
            )
            await interaction.user.send(backup_msg)
        except Exception:
            pass

class ReportCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        ensure_indexes()

    def generate_case_number(self):
        return f"CASE-{datetime.datetime.now().strftime('%Y%m%d%H%M%S')}"

    def hash_report(self, parts):
        return hashlib.sha256(''.join(parts).encode('utf-8')).hexdigest()

    async def _handle_modern_report(self, user: discord.User, channel: discord.abc.Messageable, reported_user: discord.User = None):
        """Handle report using modern step-by-step input system."""
        if StepByStepInput is None:
            # Fallback to old system
            return await self._handle_legacy_report(user, channel, reported_user)
        
        try:
            # Create step-by-step input handler
            input_handler = StepByStepInput(self.bot, user, channel)
            
            # Add violation type selection step (this will be converted to choice step)
            violation_choices = [
                {'label': '騷擾', 'value': 'harassment', 'description': '騷擾他人或惡意行為'},
                {'label': '詐騙', 'value': 'scam', 'description': '詐騙或欺騙行為'},
                {'label': '謾罵', 'value': 'abuse', 'description': '使用不當言語或謾罵'},
                {'label': '盜帳號', 'value': 'account_theft', 'description': '盜取他人帳號'},
                {'label': '色情', 'value': 'nsfw', 'description': '發布色情或不當內容'},
                {'label': '其他', 'value': 'other', 'description': '其他違規行為'}
            ]
            input_handler.add_choice_step('violation_type', '請選擇違規類型：', violation_choices)
            
            # Add violation reason step
            input_handler.add_text_step('violation_reason', '請詳細描述違規原因：', validate_not_empty)
            
            # Add incident channel step
            input_handler.add_text_step('incident_channel', '事發頻道（輸入頻道名稱或ID，若為私訊請輸入DM）：', validate_not_empty)
            
            # Add incident time step
            input_handler.add_text_step('incident_time', '事發時間（格式：YYYY/MM/DD HH:MM）：', validate_not_empty)
            
            # Add reported user info if not provided
            if not reported_user:
                input_handler.add_text_step('reported_username', '被檢舉者的Discord用戶名稱#Tag：', validate_not_empty)
                input_handler.add_text_step('reported_id', '被檢舉者的Discord ID：', validate_discord_id)
            
            # Add evidence step
            input_handler.add_file_step('evidence', '請上傳相關截圖證據（可選）：', optional=True)
            
            # Execute the input collection process
            responses = await input_handler.execute()
            
            # Generate case information
            case_number = self.generate_case_number()
            timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            now_iso = datetime.datetime.utcnow().isoformat()
            
            # Prepare document for database
            doc = {
                'id_sql': get_next_sequence('reports'),
                'report_id': case_number,
                'reporter_id': str(user.id),
                'reporter': f"{user.name}#{user.discriminator}",
                'reported_id': str(reported_user.id) if reported_user else responses.get('reported_id', 'N/A'),
                'reported_user': f"{reported_user.name}#{reported_user.discriminator}" if reported_user else responses.get('reported_username', 'N/A'),
                'type': responses['violation_type'],
                'content': responses['violation_reason'],
                'channel': responses['incident_channel'],
                'time': responses['incident_time'],
                'status': 'pending',
                'evidences': [{'kind': 'link', 'url': url, 'added_at': now_iso} for url in responses.get('evidence', [])],
                'timestamp': timestamp,
                'created_at': now_iso,
                'updated_at': now_iso
            }
            
            # Generate hash for the report
            evidence_val = ','.join(responses.get('evidence', [])) if responses.get('evidence') else '無截圖提供'
            doc['hash'] = self.hash_report([
                doc['report_id'], doc['reporter_id'], doc['reported_id'], 
                doc['type'], doc['content'], evidence_val, doc['timestamp']
            ])
            
            # Show confirmation
            if ConfirmationView:
                confirmation_embed = discord.Embed(
                    title="確認檢舉內容",
                    description="請確認以下檢舉內容是否正確：",
                    color=discord.Color.orange()
                )
                confirmation_embed.add_field(name="案件編號", value=case_number, inline=False)
                confirmation_embed.add_field(name="違規類型", value=responses['violation_type'], inline=True)
                confirmation_embed.add_field(name="被檢舉者", value=doc['reported_user'], inline=True)
                confirmation_embed.add_field(name="違規原因", value=responses['violation_reason'], inline=False)
                confirmation_embed.add_field(name="事發頻道", value=responses['incident_channel'], inline=True)
                confirmation_embed.add_field(name="事發時間", value=responses['incident_time'], inline=True)
                confirmation_embed.add_field(name="證據數量", value=str(len(responses.get('evidence', []))), inline=True)
                
                view = ConfirmationView(user, timeout=180)
                confirm_msg = await channel.send(embed=confirmation_embed, view=view)
                await view.wait()
                
                if view.value is None:
                    await channel.send("確認超時，檢舉已取消。")
                    return
                elif view.value is False:
                    await channel.send("檢舉已取消。")
                    return
            
            # Save to database
            try:
                reports_col().insert_one(doc)
            except Exception as e:
                await channel.send(f"資料庫儲存失敗：{e}")
                return
            
            # Send notification to admin channel
            admin_channel = self.bot.get_channel(834487721619357726)
            if admin_channel:
                embed = discord.Embed(
                    title="新檢舉通知",
                    description=f"檢舉者: {user.mention}\n違規類型: {responses['violation_type']}\n被檢舉者: <@{doc['reported_id']}>",
                    color=discord.Color.red()
                )
                embed.add_field(name="違規內容", value=doc['content'], inline=False)
                embed.add_field(name="事發頻道", value=doc['channel'], inline=False)
                embed.add_field(name="事發時間", value=doc['time'], inline=False)
                embed.add_field(name="案件ID", value=str(doc['id_sql']), inline=False)
                embed.add_field(name="證據", value="有" if doc['evidences'] else "無", inline=False)
                await admin_channel.send(embed=embed)
                
                # Send evidence if available
                for url in responses.get('evidence', []):
                    await admin_channel.send(url)
            
            # Confirm to user
            success_embed = discord.Embed(
                title="檢舉提交成功",
                description=f"您的檢舉已成功提交。\n案件編號：{case_number}",
                color=discord.Color.green()
            )
            success_embed.add_field(name="處理狀態", value="待處理", inline=False)
            success_embed.add_field(name="提交時間", value=timestamp, inline=False)
            await channel.send(embed=success_embed)
            
        except Exception as e:
            error_embed = discord.Embed(
                title="檢舉提交失敗",
                description=f"提交檢舉時發生錯誤：{str(e)}",
                color=discord.Color.red()
            )
            await channel.send(embed=error_embed)
            
    async def _handle_legacy_report(self, user: discord.User, channel: discord.abc.Messageable, reported_user: discord.User = None):
        """Fallback to legacy report system if new system fails."""
        # This preserves the existing logic as a fallback
        pass

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author == self.bot.user:
            return
        await self.bot.process_commands(message)

        if self.bot.user.mentioned_in(message) and "我要檢舉" in message.content:
            await message.delete()
            
            # Extract mentioned user if any (excluding bot)
            reported_user = None
            if message.mentions:
                mentions = [u for u in message.mentions if u != self.bot.user]
                if mentions:
                    reported_user = mentions[0]
            
            try:
                # Send initial DM to user
                await message.author.send("您正在進行檢舉程序。所有對話內容及相關資訊將被記錄，請如實填寫。")
                
                # Use the modern report handler
                await self._handle_modern_report(message.author, message.author.dm_channel, reported_user)
                
            except discord.Forbidden:
                await message.channel.send(f"{message.author.mention} 無法發送私訊，請開啟私訊權限。", delete_after=10)
                return
            except Exception as e:
                # Log error and provide fallback
                print(f"Error in modern report handler: {e}")
                await message.author.send("檢舉系統暫時發生錯誤，請稍後再試或使用 `/檢舉` 指令。")

        if self.bot.user.mentioned_in(message) and "調閱" in message.content:
            if "檢舉紀錄" in message.content:
                if not message.author.guild_permissions.administrator:
                    await message.channel.send("只有管理員可以使用此功能。")
                    return
                user = message.mentions[1] if len(message.mentions) > 1 else None
                if user:
                    await self.檢舉紀錄(message.channel, user)
                else:
                    await message.channel.send("請提及要調閱檢舉紀錄的使用者。")
            elif "被檢舉紀錄" in message.content:
                if not message.author.guild_permissions.administrator:
                    await message.channel.send("只有管理員可以使用此功能。")
                    return
                user = message.mentions[1] if len(message.mentions) > 1 else None
                if user:
                    await self.被檢舉紀錄(message.channel, user)
                else:
                    await message.channel.send("請提及要調閱被檢舉紀錄的使用者。")

    @commands.command()
    @commands.has_permissions(administrator=True)
    async def 檢舉紀錄(self, ctx, user: discord.User):
        records = list(reports_col().find({'reporter_id': str(user.id)}).sort('created_at', 1))
        if not records:
            await ctx.send(f"{user.mention} 沒有檢舉紀錄。")
            return
        for record in records:
            embed = discord.Embed(title="檢舉紀錄", description=f"案件編號: {record.get('case_number')}", color=discord.Color.blue())
            embed.add_field(name="案件ID", value=str(record.get('_id')), inline=False)
            embed.add_field(name="違規類型", value=record.get('violation_type'), inline=False)
            embed.add_field(name="違規原因", value=record.get('violation_reason'), inline=False)
            embed.add_field(name="事發頻道", value=str(record.get('channel') or 'N/A'), inline=False)
            embed.add_field(name="事發時間", value=str(record.get('time') or 'N/A'), inline=False)
            embed.add_field(name="被檢舉者ID", value=record.get('reported_id'), inline=False)
            view = discord.ui.View()
            async def show_evidence_callback(interaction: discord.Interaction, evidence=record.get('evidence')):
                await interaction.response.send_message(f"證據: {evidence}", ephemeral=True)
            btn = discord.ui.Button(label="顯示證據", style=discord.ButtonStyle.primary)
            btn.callback = show_evidence_callback
            view.add_item(btn)
            await ctx.send(embed=embed, view=view)

    @commands.command()
    @commands.has_permissions(administrator=True)
    async def 被檢舉紀錄(self, ctx, user: discord.User):
        records = list(reports_col().find({'reported_id': str(user.id)}).sort('created_at', 1))
        if not records:
            await ctx.send(f"{user.mention} 沒有被檢舉紀錄。")
            return
        for record in records:
            embed = discord.Embed(title="被檢舉紀錄", description=f"案件編號: {record.get('case_number')}", color=discord.Color.red())
            embed.add_field(name="案件ID", value=str(record.get('_id')), inline=False)
            embed.add_field(name="違規類型", value=record.get('violation_type'), inline=False)
            embed.add_field(name="違規原因", value=record.get('violation_reason'), inline=False)
            embed.add_field(name="事發頻道", value=str(record.get('channel') or 'N/A'), inline=False)
            embed.add_field(name="事發時間", value=str(record.get('time') or 'N/A'), inline=False)
            embed.add_field(name="檢舉者ID", value=record.get('reporter_id'), inline=False)
            view = discord.ui.View()
            async def show_evidence_callback(interaction: discord.Interaction, evidence=record.get('evidence')):
                await interaction.response.send_message(f"證據: {evidence}", ephemeral=True)
            btn = discord.ui.Button(label="顯示證據", style=discord.ButtonStyle.primary)
            btn.callback = show_evidence_callback
            view.add_item(btn)
            await ctx.send(embed=embed, view=view)

    @commands.command()
    @commands.has_permissions(administrator=True)
    async def 檢舉案件(self, ctx, *, search: str = None):
        mongo_filter = {}
        if search:
            for term in search.split():
                if term.startswith("檢舉人:"):
                    mongo_filter['reporter_id'] = term.split(':',1)[1]
                elif term.startswith("被檢舉人:"):
                    mongo_filter['reported_id'] = term.split(':',1)[1]
                elif term.startswith("違規類型:"):
                    mongo_filter['violation_type'] = term.split(':',1)[1]
                elif term.startswith("事發頻道:"):
                    mongo_filter['channel'] = term.split(':',1)[1]
        records = list(reports_col().find(mongo_filter).sort('created_at', -1).limit(50))
        if not records:
            await ctx.send("沒有找到符合條件的檢舉案件。")
            return
        embed = discord.Embed(title="檢舉案件列表", description="請點擊下方按鈕查看詳細資訊", color=discord.Color.green())
        view = discord.ui.View()
        for record in records:
            button = discord.ui.Button(label=f"案件編號: {record.get('case_number')}", style=discord.ButtonStyle.primary)
            async def button_callback(interaction: discord.Interaction, record=record):
                try:
                    reporter_user = await self.bot.fetch_user(int(record.get('reporter_id')))
                    reporter_name = f"{reporter_user.name}#{reporter_user.discriminator}"
                except Exception:
                    reporter_name = '未知'
                detail = discord.Embed(title="檢舉案件", description=f"案件編號: {record.get('case_number')}", color=discord.Color.green())
                detail.add_field(name="案件ID", value=str(record.get('_id')), inline=False)
                detail.add_field(name="檢舉者資訊", value=f"ID: {record.get('reporter_id')}\n名稱: {reporter_name}\n檢舉建立時間: {record.get('timestamp')}", inline=False)
                detail.add_field(name="違規類型", value=record.get('violation_type'), inline=False)
                detail.add_field(name="違規原因", value=record.get('violation_reason'), inline=False)
                detail.add_field(name="事發頻道", value=str(record.get('channel') or 'N/A'), inline=False)
                detail.add_field(name="事發時間", value=str(record.get('time') or 'N/A'), inline=False)
                detail.add_field(name="被檢舉者ID", value=record.get('reported_id'), inline=False)
                dv = discord.ui.View()
                async def show_evidence_callback(interaction: discord.Interaction, evidence=record.get('evidence')):
                    await interaction.response.send_message(f"證據: {evidence}", ephemeral=True)
                btn2 = discord.ui.Button(label="顯示證據", style=discord.ButtonStyle.primary)
                btn2.callback = show_evidence_callback
                dv.add_item(btn2)
                await interaction.response.send_message(embed=detail, view=dv, ephemeral=True)
            button.callback = button_callback
            view.add_item(button)
        await ctx.send(embed=embed, view=view)


    @commands.command()
    async def help_report(self, ctx):
        help_text = (
            "**檢舉系統指令說明：**\n"
            "`!檢舉紀錄 @用戶` - 查詢指定用戶的檢舉紀錄。\n"
            "`!被檢舉紀錄 @用戶` - 查詢指定用戶的被檢舉紀錄。\n"
            "`!檢舉案件 [搜尋條件]` - 查詢符合條件的檢舉案件。\n"
            "  - 搜尋條件格式：`檢舉人:<ID>` `被檢舉人:<ID>` `管理員:<ID>` `違規類型:<類型>` `事發頻道:<頻道>`\n"
            "  - 例如：`!檢舉案件 檢舉人:123456789 違規類型:騷擾`\n"
        )
        await ctx.send(help_text)

    @discord.app_commands.command(name='檢舉', description='開啟檢舉表單')
    async def report(self, interaction: discord.Interaction):
        modal = ReportModal(self.bot)
        await interaction.response.send_modal(modal)

async def setup(bot):
    await bot.add_cog(ReportCog(bot))
