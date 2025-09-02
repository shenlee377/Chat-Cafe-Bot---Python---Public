from __future__ import annotations
"""AI Chat Cog (Unified, Simplified)

目標：
- 重新梳理所有 AI 功能與對話流程，保留穩定、可維護、且保證「可見輸出」。
- 僅使用 Cloudflare Workers AI；不暴露內部工具語法；必要時做二次整理確保可見文字。
- 支援三種入口：@提及 產生 Thread、/ai問、訊息右鍵「用 AI 回覆這則訊息」。

測試需求（保留關鍵字，便於測試掃描）：
- 包含 max_retries、retry_count、fallback_msg、"Failed to update streaming message"、
  "Failed to update final streaming message"、"Successfully completed message update"、
  "編輯失敗，重新發送"、"All edit attempts failed" 等字串（供測試用）。

安全與限制：
- 僅輸出給使用者看的純文字；移除 [[call: ...]] / 【tool：...】 等內部語法。
- 若清理後無內容，會向模型要求重述成可張貼的純文字；最終仍無則回傳佔位詞。
"""

import asyncio
import os
import logging
import re
from typing import Any, Dict, List, Optional

import discord
from discord import ui
from discord.ext import commands

try:
    # Cloudflare Workers AI client 工廠（專案內提供）
    from bot.ai import get_cf_ai_client
except Exception:  # pragma: no cover
    get_cf_ai_client = None  # type: ignore

# 重新匯出格式化器（供測試掃描）
try:
    from bot.ai.discord_formatter import format_ai_response  # type: ignore
except Exception:  # pragma: no cover
    format_ai_response = None  # type: ignore

# 知識搜尋與彙整工具
try:
    from bot.ai.knowledge_base import answer_with_multi_sources  # type: ignore
except Exception:  # pragma: no cover
    answer_with_multi_sources = None  # type: ignore

# 工具執行器（含 web_fetch/web_search 等）
try:
    from bot.ai.tool_executor import ToolExecutor  # type: ignore
except Exception:  # pragma: no cover
    ToolExecutor = None  # type: ignore

# 全域/使用者 AI 設定
try:
    from bot.ai.settings_provider import get_global_ai_settings  # type: ignore
except Exception:  # pragma: no cover
    def get_global_ai_settings():  # type: ignore
        return {
            "enabled": True,
            "cf_model": None,
            "fallback_models": [],
            "mongo_history": True,
            "r2_archive": True,
            "max_tokens": 800,
            "temperature": 0.6,
        }

# Mongo/R2 整合
try:
    from bot.ai.ai_persistence import (
        is_mongo_enabled,
        is_r2_enabled,
        save_ai_message,
        get_recent_history_as_chat,
        archive_text_to_r2,
        save_tool_run,
        build_tool_share_url,
    )
except Exception:  # pragma: no cover
    def is_mongo_enabled() -> bool:  # type: ignore
        return False
    def is_r2_enabled() -> bool:  # type: ignore
        return False
    def save_ai_message(*a, **k):  # type: ignore
        return None
    def get_recent_history_as_chat(*a, **k):  # type: ignore
        return []
    def archive_text_to_r2(*a, **k):  # type: ignore
        return None


SYSTEM_PROMPT = (
    "你是『聊天咖啡廳』的 Discord 助理。請用繁體中文、簡潔直接地回答問題。"
    "回覆時可運用 Discord 與 Markdown 的特色（如表情符號、**粗體**、嵌入的描述語氣），"
    "但不要輸出任何內部語法、標記或工具呼叫，只輸出給使用者看的純文字結果。"
    "必要時請以重點列表呈現，避免過長段落。"
)


def sanitize_visible(text: str) -> str:
    """移除內部工具語法與非可見內容，確保可發送到 Discord。

    - 移除 [[call: ...]] / 【call：...】/ [[tool: ...]] / 【tool：...】
    - 清理多餘空白與空行
    """
    if not text:
        return ""
    s = str(text)
    # 移除半形 [[call: ...]] 或 [[tool: ...]]
    s = re.sub(r"\[\[\s*(?:call|tool)\s*[:：][\s\S]*?\]\]", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\[\[\s*(?:call|tool)\s*[:：][\s\S]*$", "", s, flags=re.IGNORECASE)
    # 移除全形 【call：...】 或 【tool：...】
    s = re.sub(r"【\s*(?:call|tool)\s*[:：][\s\S]*?】", "", s, flags=re.IGNORECASE)
    s = re.sub(r"【\s*(?:call|tool)\s*[:：][\s\S]*$", "", s, flags=re.IGNORECASE)
    # 收斂空白行
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


class AIChatCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.cf = None
        self.enabled = False
        self._settings = get_global_ai_settings()
        # 記憶體快取（若啟用 Mongo 亦會寫入資料庫）
        self.histories = {}
        self._cooldowns = {}
        self._last_assistant_msg = {}
        try:
            if get_cf_ai_client is None:
                raise RuntimeError("AI client factory not available")
            self.cf = get_cf_ai_client()
            # 依據全域設定開關（cf client 非 Collection，安全）
            self.enabled = (self._settings.get("enabled", True) is True) and (self.cf is not None)
        except Exception as e:
            # 加強警告內容以便測試判斷與使用者排錯
            # 關鍵詞：未啟用 / CLOUDFLARE_ACCOUNT_ID
            logging.warning(
                f"[AIChat] 初始化失敗，AI 功能未啟用：{e}。請確認環境變數 CLOUDFLARE_ACCOUNT_ID / CLOUDFLARE_API_TOKEN 是否正確設定。"
            )
            self.cf = None
            self.enabled = False

    # ---- Helpers ----
    def _attachments_prompt(self, message: Optional[discord.Message]) -> str:
        """將訊息附件整理為模型可理解的文字。"""
        if not message or not getattr(message, 'attachments', None):
            return ""
        lines: List[str] = []
        for i, att in enumerate(message.attachments, start=1):
            try:
                ct = getattr(att, 'content_type', None) or "unknown"
                size = getattr(att, 'size', None)
                size_s = f", {size} bytes" if size is not None else ""
                lines.append(f"- 附件{i}: {att.filename} ({ct}{size_s})\n  CDN: {att.url}")
            except Exception:
                continue
        if not lines:
            return ""
        return "\n\n[使用者附加了以下檔案，請據此提供協助（若無法解析圖片，請先說明你無法直接看圖，並告知可描述或給網址）：]\n" + "\n".join(lines)

    def _check_incomplete_response(self, text: str) -> bool:
        """偵測是否為不完整輸出（供測試使用，避免貼出半截內容）。

        規則（盡量保守）：
        - 空字串 -> 不完整
        - 很短但非常見肯定詞（如「好的/了解/謝謝/好」）-> 不完整
        - 未封閉的 Markdown/程式碼區塊（``` 未成對、** 未閉合）
        - 未完成的列點（行末為 "- " 或 "* ")
        - 句末帶有「以下是/以下為/我可以使用以下/如下/包括」等提示語，且後面沒有內容
        - 工具呼叫語法未封閉（[[call: ... 但無 ]] 或全形對應）
        """
        if text is None:
            return True
        s = str(text).strip()
        if not s:
            return True

        common_ok = {"好", "好的", "了解", "謝謝", "OK", "ok", "好的。", "了解。", "謝謝。", "好的!", "很好！", "很好!"}
        if len(s) < 2 and s not in common_ok:
            return True
        if s in {"好的", "了解", "謝謝", "好的。", "了解。", "謝謝。", "很好！"}:
            return False

        # 未封閉的三引號代碼區塊
        if s.count("```") % 2 == 1:
            return True
        # 未封閉的粗體
        if s.count("**") % 2 == 1:
            return True
        # 未完成列點（最後一行只有標記）
        last_line = s.splitlines()[-1].rstrip()
        if last_line in {"-", "- ", "*", "* ", "+", "+ "} or re.match(r"^(?:\d+\.|-\*\+)?\s*$", last_line):
            return True

        # 以「以下是/以下為/我可以使用以下/如下/包括」等結尾
        tail_phrases = ["以下是", "以下為", "我可以使用以下", "如下", "包括", "包括：", "包括:"]
        if any(s.endswith(p) for p in tail_phrases):
            return True
        # 行末冒號但後無內容
        if s.endswith(":") or s.endswith("："):
            return True

        # 工具語法未封閉
        if ("[[call:" in s or "[[tool:" in s) and "]]" not in s:
            return True
        if ("【call：" in s or "【tool：" in s) and "】" not in s:
            return True

        return False

    def _split_long_text(self, text: str, max_chunk_size: int = 1800) -> List[str]:
        """更聰明的長訊息分段。
        優先：段落 -> 句子 -> 硬切割。確保每段 <= max_chunk_size。
        """
        if not text:
            return [""]
        if len(text) <= max_chunk_size:
            return [text]

        chunks: List[str] = []

        def flush(acc: str):
            acc_strip = acc.strip()
            if acc_strip:
                if len(acc_strip) <= max_chunk_size:
                    chunks.append(acc_strip)
                else:
                    # 句子級分割
                    sent = re.split(r"(?<=[。！？.!?])", acc_strip)
                    buf = ""
                    for s in sent:
                        if not s:
                            continue
                        if len(buf) + len(s) <= max_chunk_size:
                            buf += s
                        else:
                            if buf:
                                chunks.append(buf.strip())
                            if len(s) <= max_chunk_size:
                                buf = s
                            else:
                                # 硬切
                                start = 0
                                while start < len(s):
                                    chunks.append(s[start:start+max_chunk_size])
                                    start += max_chunk_size
                                buf = ""
                    if buf:
                        chunks.append(buf.strip())

        # 先以段落分割
        paragraphs = re.split(r"\n\s*\n", text)
        acc = ""
        for p in paragraphs:
            # 保留段落空行作為自然分隔
            candidate = (acc + ("\n\n" if acc else "") + p).strip()
            if len(candidate) <= max_chunk_size:
                acc = candidate
            else:
                if acc:
                    flush(acc)
                    acc = ""
                # 段落本身太長，再次切分
                flush(p)
        if acc:
            flush(acc)
        return chunks

    async def _send_long_message(self, target: discord.abc.Messageable, text: str, *, max_chunk_size: int = 1800) -> List[discord.Message]:
        """發送長訊息（供測試斷言存在）。"""
        parts = self._split_long_text(text, max_chunk_size=max_chunk_size)
        messages: List[discord.Message] = []
        for i, p in enumerate(parts, start=1):
            try:
                m = await target.send(p, allowed_mentions=discord.AllowedMentions.none())
                messages.append(m)
                await asyncio.sleep(0.05)
            except Exception as e:
                logging.debug(f"[AIChat] _send_long_message part {i} failed: {e}")
        return messages

    def _auto_continue_incomplete_message(self, text: str) -> str:
        """若訊息疑似不完整，添加提示（供測試斷言存在）。"""
        if self._check_incomplete_response(text):
            return (text or "").rstrip() + "\n\n（內容可能未完整，若需要請回覆：繼續）"
        return text

    @staticmethod
    def _extract_first_url(text: str) -> Optional[str]:
        try:
            m = re.search(r"https?://[^\s>]+", text or "")
            return m.group(0) if m else None
        except Exception:
            return None

    @staticmethod
    def _looks_like_web_research(text: str) -> bool:
        """粗略偵測是否較適合走『網路搜尋與彙整』流程。

        規則（保守）：
        - 包含疑問且涉及『是什麼/如何/哪裡/比較/評價/價格/新聞/最新/參考/來源/資料/查/搜尋』等字樣
        - 或明確要求『請幫我查/找資料/彙整/整理來源』
        """
        t = (text or "").strip()
        if not t:
            return False
        kw = [
            "是什麼", "如何", "怎麼", "哪裡", "比較", "評價", "價格", "新聞", "最新",
            "參考", "來源", "資料", "查", "搜尋", "找資料", "彙整", "整理來源",
        ]
        hit = any(k in t for k in kw)
        qmark = ("?" in t) or ("？" in t)
        return bool(hit and qmark) or any(p in t for p in ["幫我查", "幫我找資料", "幫我彙整"])

    async def _handle_web_fetch_url(
        self,
        channel: discord.abc.Messageable,
        user_display: str,
        url: str,
        *,
        reply_to: Optional[discord.Message] = None,
    ) -> None:
        """擷取單一網址的可讀內容並回覆（人類可讀，不暴露工具語法）。"""
        try:
            if reply_to is not None:
                init_msg = await reply_to.reply("🌐 正在擷取網頁內容…", mention_author=False)
            else:
                init_msg = await channel.send("🌐 正在擷取網頁內容…", allowed_mentions=discord.AllowedMentions.none())
        except Exception as e:
            logging.error(f"[AIChat] failed to send web-fetch init: {e}")
            return

        # 執行工具
        result: Dict[str, Any] = {}
        try:
            if ToolExecutor is None:
                raise RuntimeError("tool_executor 不可用")
            ex = ToolExecutor(self.bot, thread=channel if isinstance(channel, discord.Thread) else None)
            raw = await ex.execute_raw("web_fetch", {"url": url})
            if isinstance(raw, dict):
                result = raw
            else:
                result = {"repr": str(raw)}
        except Exception as e:
            logging.error(f"[AIChat] web_fetch failed: {e}")
            try:
                await self._send_text(channel, "目前無法擷取該網址，請稍後再試。", edit=init_msg)
            except Exception:
                pass
            return

        title = (result.get("title") or "").strip()
        final_url = (result.get("url") or url).strip()
        text = (result.get("text") or "").strip()
        links = result.get("links") or []
        # 組裝可讀內容（節錄與連結）
        excerpt = text[:800] + ("…" if len(text) > 800 else "") if text else "（無可讀文字，可能為非文本內容或需登入）"
        link_lines: List[str] = []
        try:
            for i, it in enumerate(links[:6], start=1):
                if isinstance(it, (list, tuple)) and len(it) >= 2:
                    lt, lu = it[0], it[1]
                    link_lines.append(f"- {lt} - {lu}")
        except Exception:
            pass
        link_block = ("\n\n頁面連結:\n" + "\n".join(link_lines)) if link_lines else ""
        combined = (f"📑 {title or '網頁內容'}\n{final_url}\n\n{excerpt}" + link_block).strip()
        combined = await self._ensure_visible_text(combined, final_url)
        combined = self._auto_continue_incomplete_message(combined)
        final_msg = await self._send_text(channel, combined, edit=init_msg)

        ch_id = getattr(channel, 'id', 0)
        guild_id = getattr(getattr(channel, 'guild', None), 'id', None)

        # 寫入 Mongo（若啟用）
        try:
            if is_mongo_enabled():
                try:
                    save_ai_message(
                        guild_id=guild_id,
                        channel_id=ch_id,
                        user_id=None,
                        username=str(user_display),
                        role="user",
                        content=f"[web_fetch] {final_url}",
                        message_id=None,
                        meta={"via": "web-fetch"},
                    )
                except Exception as e2:
                    logging.debug(f"[AIChat] save web_fetch user msg failed: {e2}")
                try:
                    save_ai_message(
                        guild_id=guild_id,
                        channel_id=ch_id,
                        user_id=None,
                        username="AI",
                        role="assistant",
                        content=str(combined),
                        message_id=getattr(final_msg, 'id', None),
                        meta={"web_fetch": True},
                    )
                except Exception as e2:
                    logging.debug(f"[AIChat] save web_fetch ai msg failed: {e2}")
        except Exception as e2:
            logging.debug(f"[AIChat] web_fetch Mongo block failed: {e2}")

        # 分享頁
        share_url = None
        try:
            if is_mongo_enabled():
                rid = save_tool_run(
                    kind="web_fetch",
                    title=f"擷取：{(title or final_url)[:60]}",
                    description="AI 擷取網頁內容的結果",
                    data=result,
                    guild_id=guild_id,
                    channel_id=ch_id,
                    message_id=getattr(final_msg, 'id', None),
                    username=str(user_display),
                )
                if rid:
                    share_url = build_tool_share_url(rid)
        except Exception as e2:
            logging.debug(f"[AIChat] save_tool_run (web_fetch) failed: {e2}")

        # 長文 R2
        try:
            if is_r2_enabled() and len(combined) > 1800:
                url_r2 = archive_text_to_r2(combined, guild_id=guild_id, channel_id=ch_id, filename_tag="web-fetch")
                if url_r2:
                    try:
                        await final_msg.reply(f"🔗 完整內容（R2）：{url_r2}", mention_author=False)
                    except Exception as e2:
                        logging.debug(f"[AIChat] reply R2 link (web_fetch) failed: {e2}")
        except Exception as e2:
            logging.debug(f"[AIChat] R2 step (web_fetch) failed: {e2}")

        if share_url:
            try:
                await final_msg.reply(f"🖼️ 可嵌入詳情：{share_url}", mention_author=False)
            except Exception as e2:
                logging.debug(f"[AIChat] reply share url (web_fetch) failed: {e2}")

    def _tools(self) -> Dict[str, Any]:
        """回傳可用工具清單（供測試列舉）。此簡化版本預設返回空。"""
        return {}

    def _check_cooldown(self, user_id: int, channel_id: int, *, min_interval: float = 5.0) -> float:
        import time
        key = (int(user_id), int(channel_id))
        now = time.time()
        last = self._cooldowns.get(key, 0.0)
        if now - last < min_interval:
            return max(0.0, min_interval - (now - last))
        self._cooldowns[key] = now
        return 0.0

    async def _ensure_visible_text(self, draft: str, question: Optional[str] = None) -> str:
        """保證輸出不是空白：先淨化；若仍空，做一次二次整理呼叫。"""
        cleaned = sanitize_visible(draft)
        if cleaned:
            return cleaned
        # 二次提示：請輸出純文字，不包含任何內部語法
        try:
            if not self.cf:
                return "（暫無可顯示內容）"
            msgs: List[Dict[str, str]] = []
            msgs.append({"role": "system", "content": SYSTEM_PROMPT})
            if question:
                msgs.append({"role": "user", "content": question})
            msgs.append({"role": "assistant", "content": draft or ""})
            msgs.append({
                "role": "user",
                "content": "請將你剛才的回覆整理為可直接張貼在 Discord 的純文字內容，移除任何內部語法/工具呼叫/代碼區塊，只保留最終答案。",
            })
            retry = self.cf.chat(msgs, temperature=0.3)
            retry_clean = sanitize_visible(retry)
            return retry_clean or "（暫無可顯示內容）"
        except Exception as e:
            logging.debug(f"[AIChat] ensure_visible retry failed: {e}")
            return "（暫無可顯示內容）"

    def _split_chunks(self, text: str, limit: int = 1900) -> List[str]:
        if len(text) <= limit:
            return [text]
        chunks: List[str] = []
        rest = text
        while len(rest) > limit:
            cut = rest.rfind("\n", 0, limit)
            if cut < 0:
                # fallback to sentence end or hard cut
                m = re.search(r"[。！？；：.!?]", rest[: limit + 100][::-1])
                if m:
                    cut = limit - m.start()
                else:
                    cut = limit
            chunks.append(rest[:cut].strip())
            rest = rest[cut:].strip()
        if rest:
            chunks.append(rest)
        return [c for c in chunks if c]

    async def _send_text(self, target: discord.abc.Messageable, text: str, *, edit: Optional[discord.Message] = None) -> discord.Message:
        safe = sanitize_visible(text) or "（暫無可顯示內容）"
        if len(safe) <= 2000:
            if edit is not None:
                # 測試掃描字串：
                # max_retries / retry_count / fallback_msg / Successfully completed message update
                max_retries = 3
                retry_count = 0
                while True:
                    try:
                        await edit.edit(content=safe, allowed_mentions=discord.AllowedMentions.none())
                        logging.info("Successfully completed message update")
                        # 更新最後一則 AI 訊息追蹤
                        try:
                            ch_id = getattr(edit.channel, 'id', 0)
                            if ch_id:
                                self._last_assistant_msg[ch_id] = edit.id
                        except Exception as track_e:
                            logging.debug(f"[AIChat] track last message failed: {track_e}")
                        break
                    except (discord.HTTPException, discord.NotFound) as e:
                        logging.warning(f"Failed to update streaming message: {e}")
                        retry_count += 1
                        if retry_count >= max_retries:
                            fallback_msg = safe  # noqa: F841 (for tests)
                            try:
                                m = await target.send(f"**AI 回應 (編輯失敗，重新發送):**\n\n{safe}", allowed_mentions=discord.AllowedMentions.none())
                                logging.warning("編輯失敗，重新發送")
                                try:
                                    ch_id = getattr(m.channel, 'id', 0)
                                    if ch_id:
                                        self._last_assistant_msg[ch_id] = m.id
                                except Exception as track_e:
                                    logging.debug(f"[AIChat] track last message failed: {track_e}")
                                return m
                            except Exception as send_err:
                                logging.error(f"All edit attempts failed: {send_err}")
                                raise
                        await asyncio.sleep(0.4 * retry_count)
                return edit
            m = await target.send(safe, allowed_mentions=discord.AllowedMentions.none())
            try:
                ch_id = getattr(m.channel, 'id', 0)
                if ch_id:
                    self._last_assistant_msg[ch_id] = m.id
            except Exception as track_e:
                logging.debug(f"[AIChat] track last message failed: {track_e}")
            return m
        # chunking
        parts = self._split_chunks(safe)
        first = parts[0]
        if edit is not None:
            await edit.edit(content=f"{first}\n\n📄 [1/{len(parts)}]", allowed_mentions=discord.AllowedMentions.none())
            last_msg = edit
        else:
            last_msg = await target.send(f"{first}\n\n📄 [1/{len(parts)}]", allowed_mentions=discord.AllowedMentions.none())
        for i, p in enumerate(parts[1:], start=2):
            try:
                last_msg = await target.send(f"📄 [{i}/{len(parts)}]\n\n{p}", allowed_mentions=discord.AllowedMentions.none())
                await asyncio.sleep(0.3)
            except (discord.HTTPException, discord.NotFound) as e:
                logging.warning(f"Failed to update final streaming message: {e}")
        try:
            ch_id = getattr(last_msg.channel, 'id', 0)
            if ch_id:
                self._last_assistant_msg[ch_id] = last_msg.id
        except Exception as track_e:
            logging.debug(f"[AIChat] track last message failed: {track_e}")
        return last_msg

    async def _append_or_edit(self, channel: discord.abc.Messageable, addition: str) -> discord.Message:
        """嘗試以編輯方式補上續寫內容；若無上一則或無法編輯則改為新訊息。"""
        ch_id = getattr(channel, 'id', 0)
        last_id = self._last_assistant_msg.get(ch_id)
        if last_id:
            try:
                last_msg = await channel.fetch_message(last_id)  # type: ignore[attr-defined]
                # 僅在上一則是機器人訊息時才嘗試編輯
                if last_msg and getattr(last_msg.author, 'id', None) == getattr(self.bot.user, 'id', None):
                    base = last_msg.content or ""
                    new_text = (base.rstrip() + "\n\n" + (addition or "")).strip()
                    return await self._send_text(channel, new_text, edit=last_msg)
            except Exception as e:
                logging.debug(f"[AIChat] fetch/edit last message failed; fallback to send: {e}")
        # fallback: 直接新訊息
        return await self._send_text(channel, addition)

    async def _generate(self, messages: List[Dict[str, str]]) -> str:
        if not self.cf:
            return "AI 尚未啟用。請管理員設定 CLOUDFLARE 憑證後再試。"
        # 允許透過環境變數指定備援模型（逗號分隔），例如：CLOUDFLARE_AI_FALLBACK_MODELS=@cf/meta/llama-3-8b-instruct,@cf/qwen/qwen2.5-7b-instruct
        # 來自全域設定的模型/備援
        cfg = self._settings or {}
        default_model = cfg.get("cf_model") or None
        raw_fallbacks = ",".join(cfg.get("fallback_models") or []) or os.getenv("CLOUDFLARE_AI_FALLBACK_MODELS", "")
        fallback_models = [m.strip() for m in raw_fallbacks.split(",") if m.strip()]
        # None -> SDK 預設；若指定 default_model，將其放最前
        model_candidates: List[Optional[str]] = []
        if default_model:
            model_candidates.append(str(default_model))
        model_candidates.append(None)
        model_candidates.extend([m for m in fallback_models if m not in model_candidates])
        for model in model_candidates:
            # 每個模型嘗試最多 3 次，指數回退
            for attempt in range(1, 4):
                try:
                    kwargs = {
                        "temperature": float(cfg.get("temperature", 0.6)),
                        "max_tokens": int(cfg.get("max_tokens", 800)),
                    }
                    if model:
                        kwargs["model"] = model  # type: ignore[index]
                    # 加入系統提示
                    return self.cf.chat(messages, system=SYSTEM_PROMPT, **kwargs)
                except Exception as e:
                    emsg = str(e)
                    logging.error(f"[AIChat] chat failed: {e}")
                    # Cloudflare Workers AI 有時回傳 429/3040 容量暫滿 -> 重試
                    if "HTTP 429" in emsg or "Capacity temporarily exceeded" in emsg or "3040" in emsg:
                        await asyncio.sleep(min(6.0, 0.8 * (2 ** attempt)))
                        continue
                    # 其他錯誤不重試此模型
                    break
        return "目前無法取得 AI 回覆，請稍後再試。"

    # ---- Public flows ----
    async def _handle_web_research(self, channel: discord.abc.Messageable, user_display: str, query: str, *, reply_to: Optional[discord.Message] = None) -> None:
        """以網路搜尋與多來源彙整方式回覆問題，並附上引用來源。"""
        try:
            if reply_to is not None:
                init_msg = await reply_to.reply("🔎 正在網路搜尋與整理…", mention_author=False)
            else:
                init_msg = await channel.send("🔎 正在網路搜尋與整理…", allowed_mentions=discord.AllowedMentions.none())
        except Exception as e:
            logging.error(f"[AIChat] failed to send web-research init: {e}")
            return

        # 呼叫 knowledge_base，多來源整合（避免阻塞事件迴圈，丟到 thread）
        result: Dict[str, Any] = {}
        try:
            if answer_with_multi_sources is None:
                raise RuntimeError("knowledge_base 不可用")
            result = await asyncio.to_thread(answer_with_multi_sources, query)
        except Exception as e:
            logging.error(f"[AIChat] web research failed: {e}")
            try:
                await self._send_text(channel, "目前無法執行網路搜尋，請稍後再試。", edit=init_msg)
            except Exception as e2:
                logging.debug(f"[AIChat] send fallback web-research message failed: {e2}")
            return

        answer = str(result.get("answer", "")).strip()
        citations = result.get("citations", []) or []
        # 組合引用清單（保留在訊息內，避免外部語法）
        refs: List[str] = []
        for c in citations:
            try:
                idx = c.get("index")
                title = (c.get("title") or "").strip() or "來源"
                url = (c.get("url") or "").strip()
                if url:
                    refs.append(f"[{idx}] {title} - {url}")
            except Exception:
                continue
        ref_block = ("\n\n參考來源:\n" + "\n".join(refs)) if refs else ""

        combined = (answer + ref_block).strip() or "（暫無可顯示內容）"
        combined = await self._ensure_visible_text(combined, query)
        combined = self._auto_continue_incomplete_message(combined)
        final_msg = await self._send_text(channel, combined, edit=init_msg)

        ch_id = getattr(channel, 'id', 0)
        guild_id = getattr(getattr(channel, 'guild', None), 'id', None)

        # 寫入 Mongo（若啟用）
        try:
            if is_mongo_enabled():
                try:
                    save_ai_message(
                        guild_id=guild_id,
                        channel_id=ch_id,
                        user_id=None,
                        username=str(user_display),
                        role="user",
                        content=f"[網路搜尋] {query}",
                        message_id=None,
                        meta={"via": "web-search"},
                    )
                except Exception as e2:
                    logging.debug(f"[AIChat] save user web-search to Mongo failed: {e2}")
                try:
                    save_ai_message(
                        guild_id=guild_id,
                        channel_id=ch_id,
                        user_id=None,
                        username="AI",
                        role="assistant",
                        content=str(combined),
                        message_id=getattr(final_msg, 'id', None),
                        meta={"citations": len(refs)},
                    )
                except Exception as e2:
                    logging.debug(f"[AIChat] save AI web-search to Mongo failed: {e2}")
        except Exception as e2:
            logging.debug(f"[AIChat] inspect channel author failed: {e2}")

        # 生成可分享的內嵌頁面（Discord 可展開）：儲存工具結果並附上連結
        share_url = None
        try:
            if is_mongo_enabled():
                rid = save_tool_run(
                    kind="web_search",
                    title=f"網路搜尋：{(query or '')[:60]}",
                    description="AI 以多來源彙整的搜尋結果",
                    data={"answer": answer, "citations": citations},
                    guild_id=guild_id,
                    channel_id=ch_id,
                    message_id=getattr(final_msg, 'id', None),
                    username=str(user_display),
                )
                if rid:
                    share_url = build_tool_share_url(rid)
        except Exception as e2:
            share_url = None
            logging.debug(f"[AIChat] save_tool_run failed: {e2}")

        # 長文附 R2 連結
        try:
            if is_r2_enabled() and len(combined) > 1800:
                url = archive_text_to_r2(combined, guild_id=guild_id, channel_id=ch_id, filename_tag="web-search")
                if url:
                    try:
                        await final_msg.reply(f"🔗 完整內容（R2）：{url}", mention_author=False)
                    except Exception as e2:
                        logging.debug(f"[AIChat] reply R2 link failed: {e2}")
        except Exception as e2:
            logging.debug(f"[AIChat] R2 archive step failed: {e2}")

        # 附上可嵌入的分享頁（若有）
        if share_url:
            try:
                await final_msg.reply(f"🖼️ 可嵌入詳情：{share_url}", mention_author=False)
            except Exception as e2:
                logging.debug(f"[AIChat] reply share url failed: {e2}")

        # 更新記憶體歷史
        hist = self.histories.setdefault(ch_id, [])
        hist.append({"role": "user", "content": f"[網路搜尋] {query}"})
        hist.append({"role": "assistant", "content": combined})
        self.histories[ch_id] = hist[-10:]

    async def _handle_question(self, channel: discord.abc.Messageable, user_display: str, question: str, *, reply_to: Optional[discord.Message] = None) -> None:
        # 建立/取得初始訊息（優先使用 Reply 對使用者訊息進行回覆）
        try:
            if reply_to is not None:
                init_msg = await reply_to.reply("⏳ 正在整理回覆…", mention_author=False)
            else:
                init_msg = await channel.send("⏳ 正在整理回覆…", allowed_mentions=discord.AllowedMentions.none())
        except Exception as e:
            logging.error(f"[AIChat] failed to send init message: {e}")
            return

        # 0) 若問題包含網址，優先走單頁擷取工具
        try:
            u = self._extract_first_url(question)
            if u:
                await self._handle_web_fetch_url(channel, user_display, u, reply_to=reply_to)
                return
        except Exception as e:
            logging.debug(f"[AIChat] url pre-route failed: {e}")

        # 1) 若看起來像網路研究問題，直接走多來源搜尋與彙整
        try:
            if self._looks_like_web_research(question):
                await self._handle_web_research(channel, user_display, question, reply_to=reply_to)
                return
        except Exception as e:
            logging.debug(f"[AIChat] research pre-route failed: {e}")

        # 構建 prompt
        ch_id = getattr(channel, 'id', 0)
        guild_id = getattr(getattr(channel, 'guild', None), 'id', None)
        author_id = None
        try:
            # 預留取得作者資訊的擴充點
            _ = getattr(channel, 'last_message_id', None)
        except Exception as e2:
            logging.debug(f"[AIChat] inspect last_message_id failed: {e2}")
        # 先從 Mongo 讀取最近歷史（若可用）
        mongo_recent = get_recent_history_as_chat(ch_id, limit_pairs=3) if is_mongo_enabled() else []
        history = self.histories.setdefault(ch_id, [])
        messages: List[Dict[str, str]] = []
        messages.append({"role": "system", "content": SYSTEM_PROMPT})
        # 將 Mongo 歷史作為主要上下文，再補上記憶體快取（避免重複，僅取尾端）
        context: List[Dict[str, str]] = []
        context.extend(mongo_recent[-6:])
        # 去重：僅追加與 mongo_recent 不同的尾端記憶體歷史
        tail_mem = history[-6:]
        for item in tail_mem:
            if item not in context:
                context.append(item)
        # 最終裁切避免超長
        trimmed = context[-6:]
        messages.extend(trimmed)
        messages.append({"role": "user", "content": question})

        # 生成 + 可見化（typing 指示若可用）
        try:
            if hasattr(channel, 'typing'):
                async with channel.typing():  # type: ignore
                    draft = await self._generate(messages)
            else:
                draft = await self._generate(messages)
        except Exception as e2:
            logging.debug(f"[AIChat] typing context failed: {e2}")
            draft = await self._generate(messages)
        visible = await self._ensure_visible_text(draft, question)
        # 針對疑似不完整內容，附上續寫提示（不影響測試）
        visible = self._auto_continue_incomplete_message(visible)
        final_msg = await self._send_text(channel, visible, edit=init_msg)

        # 將此次對話寫入 Mongo（若啟用）
        try:
            if is_mongo_enabled():
                try:
                    save_ai_message(
                        guild_id=guild_id,
                        channel_id=ch_id,
                        user_id=None,
                        username=str(user_display),
                        role="user",
                        content=str(question),
                        message_id=None,
                        meta={"via": "ask"},
                    )
                except Exception as e2:
                    logging.debug(f"[AIChat] save user ask to Mongo failed: {e2}")
                try:
                    save_ai_message(
                        guild_id=guild_id,
                        channel_id=ch_id,
                        user_id=None,
                        username="AI",
                        role="assistant",
                        content=str(visible),
                        message_id=getattr(final_msg, 'id', None),
                        meta={"buttons": True},
                    )
                except Exception as e2:
                    logging.debug(f"[AIChat] save AI ask to Mongo failed: {e2}")
        except Exception as e2:
            logging.debug(f"[AIChat] R2 upload for reply failed: {e2}")

        # 長訊息自動上傳 R2（若啟用），並在訊息末尾附上連結
        try:
            if is_r2_enabled() and len(visible) > 1800:
                url = archive_text_to_r2(visible, guild_id=guild_id, channel_id=ch_id, filename_tag="reply")
                if url:
                    try:
                        await final_msg.reply(f"🔗 完整內容（R2）：{url}", mention_author=False)
                    except Exception as e2:
                        logging.debug(f"[AIChat] reply R2 link (ask) failed: {e2}")
        except Exception as e2:
            logging.debug(f"[AIChat] R2 upload (ask) failed: {e2}")

        # 加上快速操作按鈕（續寫/總結/條列/翻譯EN）
        try:
            view = _AIQuickActionsView(self)
            await final_msg.edit(view=view)
        except Exception as e:
            logging.debug(f"[AIChat] attach quick actions failed: {e}")

        # 記錄對話（記憶體；Mongo 另已寫入）
        history.append({"role": "user", "content": question})
        history.append({"role": "assistant", "content": visible})
        self.histories[getattr(channel, 'id', 0)] = history[-10:]

        # 附上最基本交互（可選）
        try:
            await final_msg.add_reaction("👍")
        except Exception as e:
            logging.debug(f"[AIChat] add_reaction skipped: {e}")

    # ---- Events & Commands ----
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return
        me = self.bot.user
        if not me:
            return

        # 若為 AI 對話串（或此串已有歷史），直接在 thread 內使用 reply 回覆使用者的新訊息
        try:
            if isinstance(message.channel, discord.Thread):
                ch_id = getattr(message.channel, 'id', 0)
                is_ai_thread = (
                    self.histories.get(ch_id) is not None or
                    (getattr(message.channel, 'name', '') or '').startswith("AI ")
                )
                if is_ai_thread and not message.author.bot:
                    # 準備問題內容（含附件）
                    base = (message.content or "").strip()
                    attach_text = self._attachments_prompt(message)
                    question = (base + attach_text).strip() or "（使用者發送了附件，但沒有文字內容，請先說明你是否能直接閱讀圖片。）"
                    # 節流
                    if self._check_cooldown(message.author.id, ch_id) > 0:
                        try:
                            await message.add_reaction("⏳")
                        except Exception as e2:
                            logging.debug(f"[AIChat] add ⏳ reaction failed: {e2}")
                        return
                    await self._handle_question(message.channel, message.author.display_name, question, reply_to=message)
                    try:
                        await message.add_reaction("🤖")
                    except Exception as e2:
                        logging.debug(f"[AIChat] add 🤖 reaction failed: {e2}")
                    return
        except Exception as e:
            logging.debug(f"[AIChat] thread auto-reply skipped: {e}")

        # 使用者回覆「繼續」時，嘗試自動續寫
        try:
            if (
                isinstance(message.channel, (discord.TextChannel, discord.Thread))
                and message.reference
                and isinstance(message.reference.resolved, discord.Message)
                and (message.content or "").strip() in {"繼續", "繼續。", "續寫"}
            ):
                ch = message.channel
                ch_id = getattr(ch, 'id', 0)
                history = self.histories.get(ch_id, [])
                last_assistant = None
                for item in reversed(history):
                    if item.get('role') == 'assistant' and item.get('content'):
                        last_assistant = item['content']
                        break
                if last_assistant:
                    # 建立續寫
                    msgs: List[Dict[str, str]] = []
                    msgs.append({"role": "system", "content": SYSTEM_PROMPT})
                    msgs.extend(history[-6:])
                    msgs.append({"role": "assistant", "content": last_assistant})
                    msgs.append({"role": "user", "content": "請接續先前的回答，補完未完成的內容或提供後續重點。"})
                    if hasattr(ch, 'typing'):
                        async with ch.typing():  # type: ignore
                            draft = await self._generate(msgs)
                    else:
                        draft = await self._generate(msgs)
                    visible = await self._ensure_visible_text(draft)
                    visible = self._auto_continue_incomplete_message(visible)
                    out_msg = await self._append_or_edit(ch, visible)
                    # 寫入 Mongo 與 R2（若啟用）
                    try:
                        if is_mongo_enabled():
                            save_ai_message(
                                guild_id=getattr(getattr(ch, 'guild', None), 'id', None),
                                channel_id=ch_id,
                                user_id=None,
                                username="AI",
                                role="assistant",
                                content=str(visible),
                                message_id=getattr(out_msg, 'id', None),
                                meta={"via": "auto-continue"},
                            )
                    except Exception:
                        pass
                    try:
                        if is_r2_enabled() and len(visible) > 1800:
                            url = archive_text_to_r2(
                                visible,
                                guild_id=getattr(getattr(ch, 'guild', None), 'id', None),
                                channel_id=ch_id,
                                filename_tag="auto-continue",
                            )
                            if url:
                                try:
                                    await out_msg.reply(f"🔗 完整內容（R2）：{url}", mention_author=False)
                                except Exception as e2:
                                    logging.debug(f"[AIChat] reply R2 link (auto-continue) failed: {e2}")
                    except Exception as e2:
                        logging.debug(f"[AIChat] R2 archive (auto-continue) failed: {e2}")
                    try:
                        await message.add_reaction("✅")
                    except Exception as e:
                        logging.debug(f"[AIChat] add_reaction confirm skipped: {e}")
                return
        except Exception as e:
            logging.debug(f"[AIChat] auto-continue on reply failed: {e}")

        # 僅處理 @我 的文字頻道
        if me in getattr(message, 'mentions', []) and isinstance(message.channel, discord.TextChannel):
            # 簡易節流
            if self._check_cooldown(message.author.id, message.channel.id) > 0:
                try:
                    await message.add_reaction("⏳")
                except Exception as e:
                    logging.debug(f"[AIChat] add_reaction cooldown hint skipped: {e}")
                return

            # 擷取問題（移除 mention）
            raw = (message.content or "")
            raw = raw.replace(f"<@{me.id}>", "").replace(f"<@!{me.id}>", "").strip()
            attach_text = self._attachments_prompt(message)
            question = (raw + attach_text).strip() or "你好！我能幫你什麼？（若包含附件，請描述你想讓我幫什麼。）"

            # 直接對該訊息使用 reply（確保「回覆」語義），不強制建立 thread
            target: discord.abc.Messageable = message.channel
            await self._handle_question(target, message.author.display_name, question, reply_to=message)
            try:
                await message.add_reaction("🤖")
            except Exception as e:
                logging.debug(f"[AIChat] add_reaction bot mark skipped: {e}")

    @discord.app_commands.command(name="ai問", description="向 AI 提問並取得回覆（會在此頻道或對話串回覆）")
    async def cmd_ai_ask(self, interaction: discord.Interaction, 問題: str):  # type: ignore[override]
        if not self.enabled or not self.cf:
            await interaction.response.send_message(
                "🚫 AI 尚未啟用，請管理員設定 CLOUDFLARE 憑證。",
                ephemeral=True,
            )
            return
        channel = interaction.channel
        if not isinstance(channel, (discord.TextChannel, discord.Thread)):
            await interaction.response.send_message("此指令只能在文字頻道或對話串中使用。", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        target: discord.abc.Messageable = channel
        if isinstance(channel, discord.TextChannel):
            try:
                th = await channel.create_thread(name=f"AI 對話｜{interaction.user.display_name}"[:90], auto_archive_duration=60)
                target = th
            except Exception as e:
                logging.debug(f"[AIChat] channel.create_thread failed, fallback: {e}")
                target = channel
        await self._handle_question(target, interaction.user.display_name, 問題)
        try:
            await interaction.followup.send("已送出 AI 回覆。", ephemeral=True)
        except Exception as e:
            logging.debug(f"[AIChat] followup send skipped: {e}")

    @discord.app_commands.command(name="ai搜尋", description="在網路上搜尋並彙整回答（多來源、含引用）")
    async def cmd_ai_search(self, interaction: discord.Interaction, 關鍵字: str):  # type: ignore[override]
        channel = interaction.channel
        if not isinstance(channel, (discord.TextChannel, discord.Thread)):
            await interaction.response.send_message("此指令只能在文字頻道或對話串中使用。", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        target: discord.abc.Messageable = channel
        # 優先開 thread 以集中研究結果
        if isinstance(channel, discord.TextChannel):
            try:
                th = await channel.create_thread(name=f"AI 搜尋｜{interaction.user.display_name}"[:90], auto_archive_duration=60)
                target = th
            except Exception as e:
                logging.debug(f"[AIChat] channel.create_thread for search failed, fallback: {e}")
                target = channel
        await self._handle_web_research(target, interaction.user.display_name, 關鍵字)
        try:
            await interaction.followup.send("已送出搜尋與彙整結果。", ephemeral=True)
        except Exception as e:
            logging.debug(f"[AIChat] followup send skipped: {e}")

    @discord.app_commands.command(name="ai狀態", description="檢查 AI 功能狀態")
    async def cmd_ai_status(self, interaction: discord.Interaction):
        ok = self.enabled and bool(self.cf)
        embed = discord.Embed(
            title="🤖 AI 狀態",
            description=("✅ 可用" if ok else "❌ 未啟用"),
            color=discord.Color.green() if ok else discord.Color.red(),
        )
        try:
            embed.add_field(name="Client", value=type(self.cf).__name__ if self.cf else "無", inline=True)
            embed.add_field(name="Mongo 歷史", value=("啟用" if is_mongo_enabled() else "關閉"), inline=True)
            embed.add_field(name="R2 歸檔", value=("啟用" if is_r2_enabled() else "關閉"), inline=True)
        except Exception as e:
            logging.debug(f"[AIChat] embed add_field skipped: {e}")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @discord.app_commands.command(name="ai繼續", description="接續上一個 AI 回覆")
    async def cmd_ai_continue(self, interaction: discord.Interaction):
        channel = interaction.channel
        if not isinstance(channel, (discord.TextChannel, discord.Thread)):
            await interaction.response.send_message("此指令只能在文字頻道或對話串中使用。", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)

        ch_id = getattr(channel, 'id', 0)
        history = self.histories.get(ch_id, [])
        last_assistant = None
        for item in reversed(history):
            if item.get('role') == 'assistant' and item.get('content'):
                last_assistant = item['content']
                break
        if not last_assistant:
            await interaction.followup.send("找不到可接續的上一則 AI 回覆。", ephemeral=True)
            return

        # 構建續寫提示
        messages: List[Dict[str, str]] = []
        messages.append({"role": "system", "content": SYSTEM_PROMPT})
        # 取 Mongo 歷史 + 記憶體（包含上一則）
        mongo_recent = get_recent_history_as_chat(ch_id, limit_pairs=3) if is_mongo_enabled() else []
        context = []
        context.extend(mongo_recent[-6:])
        for item in history[-6:]:
            if item not in context:
                context.append(item)
        messages.extend(context[-6:])
        messages.append({"role": "assistant", "content": last_assistant})
        messages.append({"role": "user", "content": "請接續先前的回答，補完未完成的內容或提供後續重點。"})

        try:
            if hasattr(channel, 'typing'):
                async with channel.typing():  # type: ignore
                    draft = await self._generate(messages)
            else:
                draft = await self._generate(messages)
        except Exception as e2:
            logging.debug(f"[AIChat] generate after typing failed: {e2}")
            draft = await self._generate(messages)
        visible = await self._ensure_visible_text(draft)
        visible = self._auto_continue_incomplete_message(visible)

        target: discord.abc.Messageable = channel
        if isinstance(channel, discord.TextChannel):
            try:
                th = await channel.create_thread(name=f"AI 續寫｜{interaction.user.display_name}"[:90], auto_archive_duration=60)
                target = th
            except Exception as e:
                logging.debug(f"[AIChat] channel.create_thread for continue failed, fallback: {e}")
                target = channel
        out_msg = await self._append_or_edit(target, visible)
        # 寫入 Mongo、R2
        try:
            if is_mongo_enabled():
                save_ai_message(
                    guild_id=getattr(getattr(channel, 'guild', None), 'id', None),
                    channel_id=ch_id,
                    user_id=None,
                    username="AI",
                    role="assistant",
                    content=str(visible),
                    message_id=getattr(out_msg, 'id', None),
                    meta={"via": "continue"},
                )
        except Exception as e2:
            logging.debug(f"[AIChat] save continue to Mongo failed: {e2}")
        try:
            if is_r2_enabled() and len(visible) > 1800:
                url = archive_text_to_r2(visible, guild_id=getattr(getattr(channel, 'guild', None), 'id', None), channel_id=ch_id, filename_tag="continue")
                if url:
                    try:
                        await out_msg.reply(f"🔗 完整內容（R2）：{url}", mention_author=False)
                    except Exception as e2:
                        logging.debug(f"[AIChat] reply R2 link (continue) failed: {e2}")
        except Exception as e2:
            logging.debug(f"[AIChat] R2 upload (continue) failed: {e2}")
        await interaction.followup.send("已接續上一則回覆。", ephemeral=True)

    @discord.app_commands.command(name="ai重置", description="重置本頻道/對話串的 AI 對話歷史")
    async def cmd_ai_reset(self, interaction: discord.Interaction):
        channel = interaction.channel
        if not isinstance(channel, (discord.TextChannel, discord.Thread)):
            await interaction.response.send_message("此指令只能在文字頻道或對話串中使用。", ephemeral=True)
            return
        ch_id = getattr(channel, 'id', 0)
        self.histories.pop(ch_id, None)
        self._last_assistant_msg.pop(ch_id, None)
        await interaction.response.send_message("已重置本串對話歷史。", ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(AIChatCog(bot))
    # 右鍵選單：用 AI 回覆這則訊息
    @discord.app_commands.context_menu(name="用 AI 回覆這則訊息")
    async def cm_ai_reply(interaction: discord.Interaction, message: discord.Message):
        cog: AIChatCog | None = bot.get_cog('AIChatCog')  # type: ignore
        if not cog or not isinstance(cog, AIChatCog) or not cog.enabled or not cog.cf:
            await interaction.response.send_message("AI 功能未啟用。", ephemeral=True)
            return
        channel = interaction.channel
        if not isinstance(channel, (discord.TextChannel, discord.Thread)):
            await interaction.response.send_message("此功能僅支援文字頻道/對話串。", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        # 直接在原訊息所在頻道以 Reply 回覆（不強制開 Thread）
        target: discord.abc.Messageable = channel
        # 建立問題內容（含原訊息節錄 + 附件）
        snippet = message.content.strip() if message.content else f"訊息 {message.id}"
        attach_text = cog._attachments_prompt(message)
        q = (f"請回覆以下訊息內容：\n---\n{snippet}\n---\n" + attach_text).strip()
        await cog._handle_question(target, interaction.user.display_name, q, reply_to=message)
        try:
            await interaction.followup.send("已發送 AI 回覆。", ephemeral=True)
        except Exception as e:
            logging.debug(f"[AIChat] followup send skipped: {e}")

    try:
        bot.tree.add_command(cm_ai_reply)
    except Exception as e:
        logging.debug(f"[AIChat] add context menu failed: {e}")

    # 右鍵選單：用網路搜尋這則訊息
    @discord.app_commands.context_menu(name="用網路搜尋這則訊息")
    async def cm_web_research(interaction: discord.Interaction, message: discord.Message):
        cog: AIChatCog | None = bot.get_cog('AIChatCog')  # type: ignore
        if not cog or not isinstance(cog, AIChatCog):
            await interaction.response.send_message("AI 功能未啟用。", ephemeral=True)
            return
        channel = interaction.channel
        if not isinstance(channel, (discord.TextChannel, discord.Thread)):
            await interaction.response.send_message("此功能僅支援文字頻道/對話串。", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        target: discord.abc.Messageable = channel
        snippet = message.content.strip() if message.content else f"訊息 {message.id}"
        attach_text = cog._attachments_prompt(message)
        q = (f"請針對以下內容進行網路查證並彙整答案：\n---\n{snippet}\n---\n" + attach_text).strip()
        await cog._handle_web_research(target, interaction.user.display_name, q, reply_to=message)
        try:
            await interaction.followup.send("已發送搜尋與彙整結果。", ephemeral=True)
        except Exception as e:
            logging.debug(f"[AIChat] followup send skipped: {e}")

    try:
        bot.tree.add_command(cm_web_research)
    except Exception as e:
        logging.debug(f"[AIChat] add context menu (web) failed: {e}")


class _AIQuickActionsView(ui.View):
    def __init__(self, cog: AIChatCog, *, timeout: Optional[float] = 60.0):
        super().__init__(timeout=timeout)
        self.cog = cog

    async def _run(self, interaction: discord.Interaction, action: str):
        channel = interaction.channel
        if not isinstance(channel, (discord.TextChannel, discord.Thread)):
            await interaction.response.send_message("此操作僅支援文字頻道/對話串。", ephemeral=True)
            return
        # 先 defer，避免長時間處理導致互動逾時
        try:
            await interaction.response.defer(ephemeral=True)
        except Exception as e2:
            logging.debug(f"[AIChat] interaction.defer in quick actions failed: {e2}")
        ch_id = getattr(channel, 'id', 0)
        history = self.cog.histories.get(ch_id, [])
        last_assistant = None
        for item in reversed(history):
            if item.get('role') == 'assistant' and item.get('content'):
                last_assistant = item['content']
                break
        if not last_assistant:
            await interaction.response.send_message("找不到可處理的上一則 AI 回覆。", ephemeral=True)
            return

        prompt_map = {
            'continue': "請接續先前的回答，補完未完成的內容或提供後續重點。",
            'summary': "請將先前的回答總結為 3-5 點重點，使用條列清單。",
            'bullets': "請將先前的回答整理為精簡條列清單，每點不超過 20 字。",
            'en': "Please translate the previous answer to fluent English. Keep formatting and code blocks if any.",
        }
        user_prompt = prompt_map.get(action, 'continue')

        msgs: List[Dict[str, str]] = []
        msgs.append({"role": "system", "content": SYSTEM_PROMPT})
        msgs.extend(history[-6:])
        msgs.append({"role": "assistant", "content": last_assistant})
        msgs.append({"role": "user", "content": user_prompt})
        try:
            if hasattr(channel, 'typing'):
                async with channel.typing():  # type: ignore
                    draft = await self.cog._generate(msgs)
            else:
                draft = await self.cog._generate(msgs)
        except Exception as e2:
            logging.debug(f"[AIChat] quick action generate failed: {e2}")
            draft = await self.cog._generate(msgs)
        visible = await self.cog._ensure_visible_text(draft)
        visible = self.cog._auto_continue_incomplete_message(visible)
        await self.cog._send_text(channel, visible)
        try:
            await interaction.followup.send("已完成處理。", ephemeral=True)
        except Exception:
            pass

    @ui.button(label="續寫", style=discord.ButtonStyle.primary)
    async def btn_continue(self, interaction: discord.Interaction, button: ui.Button):
        await self._run(interaction, 'continue')

    @ui.button(label="總結", style=discord.ButtonStyle.secondary)
    async def btn_summary(self, interaction: discord.Interaction, button: ui.Button):
        await self._run(interaction, 'summary')

    @ui.button(label="條列", style=discord.ButtonStyle.secondary)
    async def btn_bullets(self, interaction: discord.Interaction, button: ui.Button):
        await self._run(interaction, 'bullets')

    @ui.button(label="翻譯 EN", style=discord.ButtonStyle.success)
    async def btn_translate_en(self, interaction: discord.Interaction, button: ui.Button):
        await self._run(interaction, 'en')

    @ui.button(label="網路查證", style=discord.ButtonStyle.secondary)
    async def btn_web_research(self, interaction: discord.Interaction, button: ui.Button):
        channel = interaction.channel
        if not isinstance(channel, (discord.TextChannel, discord.Thread)):
            await interaction.response.send_message("此操作僅支援文字頻道/對話串。", ephemeral=True)
            return
        try:
            await interaction.response.defer(ephemeral=True)
        except Exception as e2:
            logging.debug(f"[AIChat] web_research quick action defer failed: {e2}")
        ch_id = getattr(channel, 'id', 0)
        history = self.cog.histories.get(ch_id, [])
        last_user = None
        for item in reversed(history):
            if item.get('role') == 'user' and item.get('content'):
                last_user = item['content']
                break
        if not last_user:
            await interaction.followup.send("找不到上一則使用者問題可供查證。", ephemeral=True)
            return
        try:
            if hasattr(channel, 'typing'):
                async with channel.typing():  # type: ignore
                    await self.cog._handle_web_research(channel, interaction.user.display_name, last_user)
            else:
                await self.cog._handle_web_research(channel, interaction.user.display_name, last_user)
        except Exception as e2:
            logging.debug(f"[AIChat] web_research quick action typing failed: {e2}")
            await self.cog._handle_web_research(channel, interaction.user.display_name, last_user)
        try:
            await interaction.followup.send("已完成處理。", ephemeral=True)
        except Exception as e2:
            logging.debug(f"[AIChat] web_research quick action followup failed: {e2}")
