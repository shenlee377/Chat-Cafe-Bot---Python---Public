"""Server Insights Cog

提供伺服器活動摘要與匯出功能，整合 `metrics_cog.py` 寫入的 Mongo 快取：
  - message_metrics: by_minute / by_hour 訊息量
  - member_activity_metrics: 成員留存 / 活躍資料
  - announcement_events: 公告事件 (近期)
  - message_heatmap: 週/小時熱度矩陣 buckets => "weekday:hour" => count
  - recent_threads: 最近建立 threads

Slash 指令：
  /server_insights              -> 顯示摘要（ephemeral）
  /server_insights_export json  -> 匯出完整 JSON
  /server_insights_export excel -> 匯出 Excel

權限：目前只檢查必須在 guild 使用；若想限制管理員，可將 _can_use 改成檢查 manage_guild。

Excel 結構：
  Summary        摘要統計
  MemberActivity 成員活動 / 留存
  Heatmap        週(欄) x 時(列) 訊息熱度

注意：資料可能受限於快取刷新頻率 (預設 30 秒寫入)。
"""

from __future__ import annotations
import logging
import io
import json
import datetime as _dt
from typing import Dict, Any, List

import discord
from discord.ext import commands
from discord import app_commands, Interaction

from bot.insights_provider import collect_server_insights

LOG = logging.getLogger(__name__)


def _utcnow():  # 減少直接引用，便於測試
    return _dt.datetime.utcnow()


class ServerInsightsCog(commands.Cog):
    """伺服器洞察/統計匯出。"""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        LOG.info("ServerInsightsCog initialized")
    def cog_unload(self):  # 當 cog 被卸載 (例如 /reload 或動態重新載入) 時，移除已註冊的 group，避免下次重複註冊
        try:
            if self.bot and self.bot.tree.get_command(self.export_group.name):
                self.bot.tree.remove_command(self.export_group.name, type=discord.AppCommandType.chat_input)
                LOG.info("ServerInsightsCog: 已移除 export_group (卸載清理)")
        except Exception as e:
            LOG.debug(f"ServerInsightsCog: cog_unload 移除 export_group 失敗: {e}")

    async def _can_use(self, interaction: Interaction) -> bool:
        # 需要在 guild 內使用；若要限制管理員可加：interaction.user.guild_permissions.manage_guild
        return interaction.guild is not None

    # ----------------------- 資料聚合 -----------------------
    def build_insights_data(self, guild: discord.Guild) -> Dict[str, Any]:
        return collect_server_insights(self.bot, guild.id)

    # ----------------------- SUMMARY 指令 -----------------------
    @app_commands.command(name="server_insights", description="顯示伺服器最近的訊息與成員活動摘要")
    async def server_insights(self, interaction: Interaction):
        if not await self._can_use(interaction):
            return await interaction.response.send_message("此指令僅能在伺服器使用。", ephemeral=True)
        guild = interaction.guild
        assert guild is not None
        data = self.build_insights_data(guild)
        msg_sum = data['message_summary']
        member_act = data['member_activity']
        lines = [
            f"訊息量 -> 60分鐘: {msg_sum['last_60_min']} / 24小時: {msg_sum['last_24h']}",
            f"活躍成員(24h): {member_act['active_24h']} / 目前成員: {data['server_info']['member_count']}",
            f"公告事件(暫存): {len(data['announcement_events'])}",
            f"最近 Threads: {len(data['recent_threads'])}",
            f"Heatmap buckets: {len(data['heatmap'])}",
        ]
        if data.get('cache_updated_at'):
            lines.append(f"快取更新: {data['cache_updated_at']}")
        await interaction.response.send_message("Server Insights 摘要:\n" + "\n".join(lines), ephemeral=True)

    # ----------------------- EXPORT 指令 -----------------------
    export_group = app_commands.Group(name="server_insights_export", description="匯出伺服器洞察資料")

    @export_group.command(name="json", description="匯出洞察 JSON")
    async def export_json(self, interaction: Interaction):
        if not await self._can_use(interaction):
            return await interaction.response.send_message("此指令僅能在伺服器使用。", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        guild = interaction.guild
        assert guild is not None
        data = self.build_insights_data(guild)
        raw = json.dumps(data, ensure_ascii=False, indent=2)
        if len(raw) < 1800:  # 可直接貼文字
            await interaction.followup.send(content="```json\n" + raw[:1990] + "\n```", ephemeral=True)
        else:
            buf = io.BytesIO(raw.encode('utf-8'))
            buf.seek(0)
            filename = f"server_insights_{guild.id}.json"
            await interaction.followup.send(content="JSON 資料附件：", file=discord.File(buf, filename=filename), ephemeral=True)

    @export_group.command(name="excel", description="匯出洞察 Excel 報表")
    async def export_excel(self, interaction: Interaction):
        if not await self._can_use(interaction):
            return await interaction.response.send_message("此指令僅能在伺服器使用。", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        guild = interaction.guild
        assert guild is not None
        data = self.build_insights_data(guild)
        try:
            from openpyxl import Workbook
        except Exception as e:  # 若環境缺少 openpyxl
            return await interaction.followup.send(f"無法匯出：openpyxl 未安裝 ({e})", ephemeral=True)

        wb = Workbook()
        # Summary sheet
        ws = wb.active
        ws.title = 'Summary'
        ws.append(['Server Name', data['server_info']['name']])
        ws.append(['Server ID', data['server_info']['id']])
        ws.append(['Members', data['server_info']['member_count']])
        ws.append(['Created At', data['server_info'].get('created_at')])
        ws.append([])
        ws.append(['Message (60m)', data['message_summary']['last_60_min']])
        ws.append(['Message (24h)', data['message_summary']['last_24h']])
        ws.append(['Active Members (24h)', data['member_activity']['active_24h']])
        ws.append(['Announcements (cached)', len(data['announcement_events'])])
        ws.append(['Recent Threads', len(data['recent_threads'])])
        ws.append(['Heatmap Buckets', len(data['heatmap'])])
        ws.append(['Cache Updated', data.get('cache_updated_at')])
        ws.append(['Export Generated', data.get('export_generated_at')])

        # MemberActivity sheet
        ws2 = wb.create_sheet('MemberActivity')
        rows = data['member_activity']['rows']
        ws2.append(['user_id', 'first_join_at', 'last_active_at', 'msg_count', 'react_count', 'removed_at'])
        for r in rows:
            ws2.append([
                r.get('user_id'), r.get('first_join_at'), r.get('last_active_at'),
                r.get('msg_count'), r.get('react_count'), r.get('removed_at')
            ])

        # Heatmap sheet (列: Hour 0-23, 欄: Weekday 0-6)
        ws3 = wb.create_sheet('Heatmap')
        header = ['Hour'] + [f'D{d}' for d in range(7)]  # D0..D6
        ws3.append(header)
        heat = data['heatmap']
        for hour in range(24):
            row = [hour]
            for wd in range(7):
                key = f"{wd}:{hour}"
                row.append(heat.get(key, 0))
            ws3.append(row)

        # Auto width (basic)
        for sheet in (ws, ws2, ws3):
            for col in sheet.columns:
                max_len = 0
                first_cell = col[0]
                col_letter = first_cell.column_letter
                for c in col:
                    try:
                        if c.value is not None:
                            max_len = max(max_len, len(str(c.value)))
                    except Exception:
                        pass
                sheet.column_dimensions[col_letter].width = min(max_len + 2, 50)

        out = io.BytesIO()
        wb.save(out)
        out.seek(0)
        filename = f"server_insights_{guild.id}.xlsx"
        await interaction.followup.send(content="Excel 報表：", file=discord.File(out, filename=filename), ephemeral=True)

    @export_group.command(name="csv", description="匯出部分統計為 CSV (Summary + MemberActivity)")
    async def export_csv(self, interaction: Interaction):
        if not await self._can_use(interaction):
            return await interaction.response.send_message("此指令僅能在伺服器使用。", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        guild = interaction.guild; assert guild is not None
        data = self.build_insights_data(guild)
        # Compose CSV lines
        lines: List[str] = []
        lines.append("Section,Key,Value")
        msg = data['message_summary']
        lines.append(f"Message,last_60_min,{msg['last_60_min']}")
        lines.append(f"Message,last_24h,{msg['last_24h']}")
        lines.append(f"Info,MemberCount,{data['server_info']['member_count']}")
        lines.append(f"Member,Active24h,{data['member_activity']['active_24h']}")
        lines.append("MemberActivity,user_id,first_join_at,last_active_at,msg_count,react_count,removed_at")
        for r in data['member_activity']['rows'][:5000]:  # safety limit
            lines.append(
                "MemberActivity," + ",".join([
                    str(r.get('user_id','')), str(r.get('first_join_at','')),
                    str(r.get('last_active_at','')), str(r.get('msg_count','')),
                    str(r.get('react_count','')), str(r.get('removed_at',''))
                ])
            )
        raw = "\n".join(lines)
        buf = io.BytesIO(raw.encode('utf-8'))
        buf.seek(0)
        filename = f"server_insights_{guild.id}.csv"
        await interaction.followup.send(content="CSV 報表：", file=discord.File(buf, filename=filename), ephemeral=True)

    @export_group.command(name="pdf", description="匯出洞察 PDF 摘要")
    async def export_pdf(self, interaction: Interaction):
        if not await self._can_use(interaction):
            return await interaction.response.send_message("此指令僅能在伺服器使用。", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        guild = interaction.guild; assert guild is not None
        data = self.build_insights_data(guild)
        try:
            from reportlab.lib.pagesizes import letter
            from reportlab.platypus import SimpleDocTemplate, Paragraph, Table, TableStyle
            from reportlab.lib import colors
            from reportlab.lib.styles import getSampleStyleSheet
        except Exception as e:
            return await interaction.followup.send(f"無法匯出：reportlab 未安裝 ({e})", ephemeral=True)

        buf = io.BytesIO()
        doc = SimpleDocTemplate(buf, pagesize=letter)
        styles = getSampleStyleSheet()
        elems = []
        elems.append(Paragraph(f"Server Insights - {data['server_info']['name']}", styles['Title']))
        elems.append(Paragraph(f"Generated: {data['export_generated_at']}", styles['Normal']))
        # Summary table
        summary_rows = [
            ['Metric', 'Value'],
            ['Message 60m', data['message_summary']['last_60_min']],
            ['Message 24h', data['message_summary']['last_24h']],
            ['Active Members 24h', data['member_activity']['active_24h']],
            ['Announcements', len(data['announcement_events'])],
            ['Recent Threads', len(data['recent_threads'])],
            ['Heatmap Buckets', len(data['heatmap'])],
        ]
        try:
            t = Table(summary_rows, repeatRows=1)
            t.setStyle(TableStyle([
                ('GRID', (0,0), (-1,-1), 0.5, colors.grey),
                ('BACKGROUND', (0,0), (-1,0), colors.darkblue),
                ('TEXTCOLOR', (0,0), (-1,0), colors.whitesmoke),
                ('FONTNAME', (0,0), (-1,0), 'Helvetica-Bold'),
            ]))
            elems.append(t)
        except Exception:
            pass
        # (Optional) limit member rows for PDF
        try:
            rows_pdf = data['member_activity']['rows'][:40]
            if rows_pdf:
                elems.append(Paragraph('Member Activity (first 40)', styles['Heading2']))
                mr = [['user_id','last_active','msg','react']]
                for r in rows_pdf:
                    mr.append([r.get('user_id'), r.get('last_active_at'), r.get('msg_count'), r.get('react_count')])
                mt = Table(mr, repeatRows=1)
                mt.setStyle(TableStyle([
                    ('GRID', (0,0), (-1,-1), 0.25, colors.lightgrey),
                    ('BACKGROUND', (0,0), (-1,0), colors.grey),
                    ('TEXTCOLOR', (0,0), (-1,0), colors.whitesmoke),
                ]))
                elems.append(mt)
        except Exception:
            pass
        try:
            doc.build(elems)
        except Exception as e:
            return await interaction.followup.send(f"建立 PDF 失敗: {e}", ephemeral=True)
        buf.seek(0)
        filename = f"server_insights_{guild.id}.pdf"
        await interaction.followup.send(content="PDF 報表：", file=discord.File(buf, filename=filename), ephemeral=True)


async def setup(bot: commands.Bot):  # discord.py 擴充載入入口
    cog = ServerInsightsCog(bot)
    await bot.add_cog(cog)
    # 避免重複註冊：若已存在同名指令群組則跳過
    try:
        existing = bot.tree.get_command(cog.export_group.name)
        if existing:
            LOG.info(f"ServerInsightsCog: export_group 已存在，跳過新增 (id={getattr(existing,'id',None)})")
        else:
            bot.tree.add_command(cog.export_group)
            LOG.info("ServerInsightsCog: export_group 已新增")
    except Exception as e:
        LOG.warning(f"新增 export group 失敗: {e}")
    LOG.info("ServerInsightsCog loaded")
