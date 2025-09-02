from __future__ import annotations
"""AI Tool Bridge Cog

目的：
- 讓 Discord 指令觸發「工具型 AI」產生資料（如 web_search / web_answer_multi / MCP）。
- 把結果儲存並提供分享頁（或 R2 JSON 連結）。
- 之後由「回覆型 AI」讀取該 JSON，輸出人類可讀摘要回覆使用者。

最小流程（/ai查證）
1) 執行 web_answer_multi(query)
2) 儲存 tool_run（含 guild/channel/message，方便頁面顯示與 Discord 跳轉）
3) 擷取分享頁 JSON（或直接用結果），交給 Cloudflare AI 生成簡潔回覆
4) 在 Discord 回覆：AI 摘要 + 分享頁連結
"""
import asyncio
import json
import logging
from typing import Any, Dict, Optional

import discord
from discord import app_commands
from discord.ext import commands

try:
    from bot.ai import get_cf_ai_client
except Exception:  # pragma: no cover
    get_cf_ai_client = None  # type: ignore

try:
    from bot.ai.tool_executor import ToolExecutor
except Exception:  # pragma: no cover
    ToolExecutor = None  # type: ignore

try:
    from bot.ai.ai_persistence import (
        save_tool_run,
        build_tool_share_url,
        archive_json_to_r2,
        is_mongo_enabled,
        is_r2_enabled,
    )
except Exception:  # pragma: no cover
    def save_tool_run(*a, **k):  # type: ignore
        return None
    def build_tool_share_url(*a, **k):  # type: ignore
        return ""
    def archive_json_to_r2(*a, **k):  # type: ignore
        return None
    def is_mongo_enabled() -> bool:  # type: ignore
        return False
    def is_r2_enabled() -> bool:  # type: ignore
        return False


class AIToolBridgeCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        try:
            self.cf = get_cf_ai_client() if get_cf_ai_client else None
        except Exception as e:  # pragma: no cover
            self.cf = None
            logging.warning(f"[AIToolBridge] Cloudflare AI client init failed: {e}")

    async def _run_web_answer_multi(self, channel: discord.abc.Messageable, query: str, *, ctx_msg: Optional[discord.Message]) -> Dict[str, Any]:
        """使用 ToolExecutor 取得多來源搜尋/彙整的結構化結果。"""
        if ToolExecutor is None:
            return {"ok": False, "error": "tool_executor_missing"}
        exec_ = ToolExecutor(self.bot, thread=getattr(ctx_msg, 'thread', None) or getattr(ctx_msg, 'channel', None))
        try:
            # 直接呼叫 underlying kb via ToolExecutor
            res = await exec_.execute_raw('web_answer_multi', {"query": query})
            if isinstance(res, dict):
                return res
            return {"ok": True, "data": res}
        except Exception as e:
            return {"ok": False, "error": "exec_failed", "message": str(e)[:200]}

    @staticmethod
    def _build_share(channel: discord.abc.Messageable, raw: Dict[str, Any], ctx_msg: Optional[discord.Message]) -> Dict[str, str | None]:
        """將結果儲存到 ai_tool_runs 並回傳分享頁/JSON 雲端連結。"""
        guild_id = None
        channel_id = None
        message_id = None
        try:
            if getattr(channel, 'guild', None):
                guild_id = int(channel.guild.id)  # type: ignore[attr-defined]
            channel_id = int(getattr(channel, 'id', 0))
            if ctx_msg is not None:
                message_id = int(getattr(ctx_msg, 'id', 0))
        except Exception:
            pass

        run_id = save_tool_run(
            kind='web_answer_multi',
            title=f"網路查證：{(raw.get('question') or '')[:30] if isinstance(raw, dict) else ''}",
            description="AI 以多來源彙整的搜尋結果",
            data=raw if isinstance(raw, (dict, list, str, int, float, bool, type(None))) else {"repr": str(raw)},
            guild_id=guild_id,
            channel_id=channel_id,
            message_id=message_id,
            user_id=None,
            username=None,
        )
        share_url = build_tool_share_url(run_id) if run_id else None

        r2_url = None
        if is_r2_enabled():
            try:
                r2_url = archive_json_to_r2(
                    raw,
                    guild_id=guild_id,
                    channel_id=channel_id,
                    prefix="ai",
                    filename_tag="tool_run",
                    pretty=True,
                )
            except Exception:
                r2_url = None

        return {"run_id": run_id, "share_url": share_url, "r2_url": r2_url}

    async def _fetch_json_via_http(self, url: str) -> Optional[dict]:
        try:
            import requests  # type: ignore
        except Exception:
            return None
        def _do_get() -> Optional[dict]:
            try:
                r = requests.get(url, timeout=10)
                if not r.ok:
                    return None
                return r.json()
            except Exception:
                return None
        return await asyncio.to_thread(_do_get)

    def _ai_summarize(self, data: dict, question: str | None = None) -> str:
        if not self.cf:
            return "（AI 未啟用，無法產生摘要）"
        sys_prompt = (
            "你會收到一段 JSON，代表從網路多來源彙整的搜尋結果。"
            "請用繁體中文、簡潔條列出關鍵結論，並附上最重要的 3~5 筆來源（標題或網址）。"
            "避免重複與贅述，不要輸出任何內部工具語法。"
        )
        user_prompt = "以下是 JSON：\n" + json.dumps(data, ensure_ascii=False)[:16000]
        if question:
            user_prompt = f"原始問題：{question}\n\n" + user_prompt
        try:
            return self.cf.chat([
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": user_prompt},
            ], temperature=0.4)
        except Exception as e:
            return f"（AI 摘要失敗: {e}）"

    @app_commands.command(name="ai查證", description="使用工具進行網路查證，並由 AI 摘要回覆")
    @app_commands.describe(問題="要查證的問題或主題")
    async def ai_verify(self, interaction: discord.Interaction, 問題: str):
        await interaction.response.defer(thinking=True)
        channel = interaction.channel or interaction.user
        base_msg = None
        try:
            base_msg = await channel.send(f"🔎 正在進行網路查證：{問題[:80]}…")
        except Exception:
            base_msg = None

        # 1) 執行工具
        raw = await self._run_web_answer_multi(channel, 問題, ctx_msg=getattr(interaction, 'message', None))
        if not isinstance(raw, dict):
            raw = {"ok": True, "data": raw}

        # 2) 建立分享頁 / R2 JSON
        share = self._build_share(channel, raw, ctx_msg=getattr(interaction, 'message', None))
        share_url = share.get('share_url')

        # 3) 取回 JSON 並請 AI 摘要
        json_obj = raw
        if share_url:
            # 取分享頁 JSON（完整 doc）
            json_url = share_url + ("?format=json")
            doc = await self._fetch_json_via_http(json_url)
            if isinstance(doc, dict) and ('data' in doc):
                json_obj = doc.get('data') or doc

        summary = self._ai_summarize(json_obj, 問題)

        # 4) 回覆使用者
        tail = f"\n\n🖼️ 詳細結果：{share_url}" if share_url else ""
        out = (summary or "(無摘要)").strip() + tail
        try:
            if base_msg:
                await base_msg.edit(content=out[:1990])
            else:
                await channel.send(out[:1990])
        except Exception:
            # fallback 新訊息
            try:
                await channel.send(out[:1990])
            except Exception:
                pass
        try:
            await interaction.followup.send("✅ 完成", ephemeral=True)
        except Exception:
            pass


async def setup(bot: commands.Bot):
    await bot.add_cog(AIToolBridgeCog(bot))
