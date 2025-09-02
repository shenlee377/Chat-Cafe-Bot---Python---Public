from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any, Callable, Dict, Optional
import os

try:
    from bot.ai import knowledge_base as kb  # web tools
    from bot.ai.action_router import BotActionRouter, ActionContext
    from bot.mcp_server import get_mcp_server  # MCP integration
except Exception:  # pragma: no cover
    kb = None  # type: ignore
    BotActionRouter = None  # type: ignore
    ActionContext = None  # type: ignore
    get_mcp_server = None  # type: ignore

# Optional deps
try:  # type: ignore
    import requests  # network fetch for website API
except Exception:  # pragma: no cover
    requests = None  # type: ignore

# Optional persistence for tool run sharing
try:  # pragma: no cover - import lazily
    from bot.ai.ai_persistence import is_mongo_enabled, save_tool_run, build_tool_share_url
except Exception:  # pragma: no cover
    def is_mongo_enabled() -> bool:  # type: ignore
        return False
    def save_tool_run(*a, **k):  # type: ignore
        return None
    def build_tool_share_url(*a, **k):  # type: ignore
        return ""


class ToolExecutor:
    """Encapsulates tool registry and a light [[call: ...]] parser.

    Contract:
    - init with bot and optional Discord thread/channel for context
    - parse(content) -> (name, args) or None
    - execute(name, args) -> str (pretty-printed) or error text
    - try_handle(content) -> str | None (detect + execute)
    """

    def __init__(self, bot: Any, *, thread: Any | None = None):
        self.bot = bot
        self.thread = thread
        self._tools: Dict[str, Callable[..., Any]] = {}
        self._init_tools()

    def _init_tools(self) -> None:
        # Knowledge base tools
        if kb is not None:
            self._tools.update({
                "web_search": kb.web_search,
                "web_fetch": kb.web_fetch,
                "web_answer": kb.answer_with_web_context,
            })
            # Enhanced multi-source answer
            if hasattr(kb, "answer_with_multi_sources"):
                self._tools["web_answer_multi"] = kb.answer_with_multi_sources  # type: ignore[attr-defined]

        # Website fetch that carries requester Discord ID to backend
        def _get_requester_discord_id() -> str | None:
            thread = self.thread
            if thread is None:
                return None
            try:
                did = getattr(thread, 'owner_id', None)
                if not did and getattr(thread, 'owner', None):
                    did = getattr(thread.owner, 'id', None)  # type: ignore[attr-defined]
                return str(did) if did else None
            except Exception:
                return None

        def _site_fetch(url: str, base: str | None = None) -> dict:
            """Fetch website/backoffice pages with user context.

            - Accepts absolute URL or path. If path, will join with base (env DASHBOARD_BASE_URL or https://dashboard.coffeeshoptw.com).
            - Appends discord_id=<requester> to query string for personalization/authorization.
            - Returns same structure as kb.web_fetch.
            """
            if kb is None:
                return {"ok": False, "error": "kb_unavailable"}
            # Determine requester
            requester = _get_requester_discord_id()
            if not requester:
                return {"ok": False, "error": "no_requester", "hint": "僅支援在對話串中使用（需可識別發起者）。"}

            try:
                from urllib.parse import urlparse, urlunparse, urlencode, parse_qsl
            except Exception:
                return {"ok": False, "error": "urlparse_unavailable"}

            u = (url or "").strip()
            if not u:
                return {"ok": False, "error": "empty_url"}

            # If relative/path-only, join with base
            parsed = urlparse(u)
            if not parsed.scheme:
                b = (base or os.getenv('DASHBOARD_BASE_URL') or 'https://dashboard.coffeeshoptw.com').rstrip('/')
                if not u.startswith('/'):
                    u = '/' + u
                u = f"{b}{u}"
                parsed = urlparse(u)

            # Append discord_id into query string
            q = dict(parse_qsl(parsed.query, keep_blank_values=True))
            if 'discord_id' not in q:
                q['discord_id'] = requester
            new_q = urlencode(q, doseq=True)
            parsed = parsed._replace(query=new_q)
            final_url = urlunparse(parsed)

            try:
                return kb.web_fetch(final_url)
            except Exception as e:
                return {"ok": False, "error": "fetch_failed", "message": str(e)[:200], "url": final_url}

        # Register site_fetch tool
        self._tools["site_fetch"] = _site_fetch

        # Insights provider (lazy import to avoid cycles)
        try:
            from bot import insights_provider  # noqa
            thread = self.thread
            if thread and getattr(thread, 'guild', None):
                gid = thread.guild.id  # type: ignore[assignment]
                self._tools["get_server_insights"] = lambda: insights_provider.collect_server_insights(self.bot, gid)  # type: ignore[misc]
        except Exception as e_insights:  # pragma: no cover
            logging.debug(f"[ToolExecutor] insights_provider unavailable: {e_insights}")

        # Bot action router
        async def _bot_action(payload: Dict[str, Any] | None = None):
            if BotActionRouter is None or ActionContext is None:
                return {"ok": False, "error": "bot_action_unavailable"}
            thread = self.thread
            ctx = ActionContext(
                bot=self.bot,
                guild=getattr(thread, 'guild', None) if thread else None,
                channel=thread,
                author=getattr(thread, 'owner', None) if getattr(thread, '__class__', None).__name__ == 'Thread' else None,
            )
            router = BotActionRouter(ctx)
            return await router.handle(payload or {})
        self._tools["bot_action"] = _bot_action

        # MCP tools (optional)
        if get_mcp_server is not None:
            try:
                mcp_server = get_mcp_server()
                mcp_server.set_bot_instance(self.bot)

                async def _mcp_get_server_status(guild_id: str = None):
                    thread = self.thread
                    if not guild_id and thread and getattr(thread, 'guild', None):
                        guild_id = str(thread.guild.id)
                    elif not guild_id:
                        guild_id = "541557358048837654"  # Default guild
                    return await mcp_server._get_server_status(guild_id)

                async def _mcp_get_bot_stats():
                    return await mcp_server._get_bot_stats()

                async def _mcp_search_commands(query: str):
                    return await mcp_server._search_commands(query)

                async def _mcp_get_website_info():
                    return await mcp_server._get_website_info()

                self._tools.update({
                    "mcp_get_server_status": _mcp_get_server_status,
                    "mcp_get_bot_stats": _mcp_get_bot_stats,
                    "mcp_search_commands": _mcp_search_commands,
                    "mcp_get_website_info": _mcp_get_website_info,
                })

                # Repo utilities
                async def _mcp_read_repo_file(path: str, max_bytes: int | None = None):
                    return mcp_server._read_repo_file(path, max_bytes=max(1, int(max_bytes)) if max_bytes else 120_000)

                async def _mcp_search_repo(query: str, include: str | None = None, max_results: int | None = None, use_regex: bool | None = None):
                    return mcp_server._search_repo(query=query, include=include or None, max_results=int(max_results) if max_results else 50, use_regex=bool(use_regex))

                async def _mcp_list_repo_files(base: str | None = None, include: str | None = None, max_results: int | None = None):
                    return mcp_server._list_repo_files(base=base or ".", include=include or None, max_results=int(max_results) if max_results else 200)

                async def _mcp_list_cogs():
                    return mcp_server._list_cogs()

                async def _mcp_get_config_summary():
                    return mcp_server._get_config_summary()

                self._tools.update({
                    "mcp_read_repo_file": _mcp_read_repo_file,
                    "mcp_search_repo": _mcp_search_repo,
                    "mcp_list_repo_files": _mcp_list_repo_files,
                    "mcp_list_cogs": _mcp_list_cogs,
                    "mcp_get_config_summary": _mcp_get_config_summary,
                })
            except Exception as e:
                logging.warning(f"[ToolExecutor] MCP tools not available: {e}")

        # Spotify status (privacy-gated)
        async def _spotify_status_check(consent: bool = False, detail: str | None = None):
            """Fetch the caller's Spotify status via dashboard public endpoints.

            Privacy: Requires explicit consent=True. Returns a consent_required notice otherwise.
            detail: "minimal" | "full" (default full fetches player state too)
            """
            # Ensure thread context exists
            thread = self.thread
            if thread is None:
                return {"ok": False, "error": "no_thread_context"}
            # Determine requesting Discord user (prefer thread owner)
            discord_id = None
            try:
                # discord.Thread has owner_id attribute
                discord_id = getattr(thread, 'owner_id', None)
                # Fallback to owner object
                if not discord_id and getattr(thread, 'owner', None):
                    discord_id = getattr(thread.owner, 'id', None)  # type: ignore[attr-defined]
            except Exception:
                discord_id = None
            if not discord_id:
                return {"ok": False, "error": "no_requester", "hint": "僅支援對話串中使用（需可識別發起者）。"}

            # Lookup website user_id via Mongo spotify_links by discord_id
            col = None
            try:
                from Userfile.mongodb.db_mongo import get_note_db as _g1  # type: ignore
                col = _g1()['spotify_links']
            except Exception:
                try:
                    from web.db_mongo import get_note_db as _g2  # type: ignore
                    col = _g2()['spotify_links']
                except Exception:
                    col = None
            if col is None:
                return {"ok": False, "error": "db_unavailable", "hint": "伺服器端資料庫不可用，稍後再試。"}

            # Try both string and int formats
            doc = col.find_one({'discord_id': str(discord_id)}) or col.find_one({'discord_id': discord_id})
            if not doc:
                return {
                    "ok": False,
                    "error": "not_linked",
                    "hint": "尚未連結 Spotify，請前往網站設定頁完成連結。",
                }
            panel_uid = doc.get('user_id')
            if not panel_uid:
                return {"ok": False, "error": "no_user_id", "hint": "找不到網站使用者識別，請重新連結 Spotify。"}

            panel_url = f"https://dashboard.coffeeshoptw.com/spotify/panel?user={panel_uid}"
            if not consent:
                return {
                    "ok": True,
                    "consent_required": True,
                    "notice": "此操作會透過公開唯讀介面查詢，資訊可能被他人看到。請確認是否同意後再試。",
                    "panel_url": panel_url,
                    "how_to_proceed": "再次呼叫 spotify_status_check 並傳入 consent=true。",
                }

            # Network fetch
            if requests is None:
                return {"ok": False, "error": "requests_missing"}
            base = "https://dashboard.coffeeshoptw.com/spotify"
            try:
                timeout = 8.0
                status_resp = requests.get(f"{base}/status", params={"user": panel_uid}, timeout=timeout)
                status_json = {}
                try:
                    status_json = status_resp.json() if status_resp.ok else {"error": status_resp.status_code}
                except Exception:
                    status_json = {"error": "bad_json", "status": status_resp.status_code}

                player_json = None
                if (detail or 'full') != 'minimal':
                    p = requests.get(f"{base}/player/state", params={"user": panel_uid}, timeout=timeout)
                    try:
                        player_json = p.json() if p.ok else {"error": p.status_code}
                    except Exception:
                        player_json = {"error": "bad_json"}

                # Pick a compact summary
                summary = {
                    "linked": bool(status_json.get('linked')),
                    "display_name": status_json.get('display_name') or None,
                    "product": status_json.get('product') or None,
                }
                if isinstance(player_json, dict):
                    item = (player_json.get('item') or {})
                    device = (player_json.get('device') or {})
                    if item:
                        artists = ", ".join(a.get('name') for a in (item.get('artists') or [])[:3] if a.get('name'))
                        summary.update({
                            "now_playing": item.get('name'),
                            "artists": artists or None,
                            "is_playing": player_json.get('is_playing'),
                            "device": device.get('name') or None,
                        })

                return {
                    "ok": True,
                    "panel_url": panel_url,
                    "status": status_json,
                    "player": player_json,
                    "summary": summary,
                }
            except Exception as e:  # network error
                return {"ok": False, "error": "network", "message": str(e)[:200]}

        # Register tool
        self._tools["spotify_status_check"] = _spotify_status_check

    @staticmethod
    def parse(content: str) -> Optional[tuple[str, Dict[str, Any]]]:
        # Accept variations:
        # - [[CALL: name {..}]] / [[call:name]] / [[call: name]]
        # - [[tool: name {..}]]
        # - 【CALL：name {..}】 / 【tool：name {..}】 (full-width brackets/colon)
        # Optional JSON args; absent -> {}
        patterns = [
            r"\[\[\s*(?:call|tool)\s*[:：]\s*([a-zA-Z0-9_]+)\s*(\{[\s\S]*?\})?\s*\]\]",
            r"【\s*(?:call|tool)\s*[:：]\s*([a-zA-Z0-9_]+)\s*(\{[\s\S]*?\})?\s*】",
        ]
        m = None
        for p in patterns:
            m = re.search(p, content, flags=re.IGNORECASE)
            if m:
                break
        if not m:
            return None
        name = (m.group(1) or "").strip()
        args_text = (m.group(2) or "{}").strip()
        try:
            args = json.loads(args_text)
            if not isinstance(args, dict):
                args = {}
        except Exception:
            args = {}
        return name, args

    async def execute(self, name: str, args: Dict[str, Any]) -> str:
        fn = self._tools.get(name)
        if not fn:
            return f"[工具錯誤] 未知工具：{name}"
        try:
            result = fn(**args)
            if asyncio.iscoroutine(result):
                result = await result
        except TypeError:
            key = "query" if "query" in args else ("url" if "url" in args else None)
            try:
                result = fn(args.get(key, "")) if key else fn("")
                if asyncio.iscoroutine(result):
                    result = await result
            except Exception as e:  # pragma: no cover
                return f"[工具錯誤] {name}: {e}"
        except Exception as e:
            return f"[工具錯誤] {name}: {e}"
        # After success: optionally persist and build share link for known tools
        share_url = None
        try:
            if is_mongo_enabled():
                kind = name
                title = {
                    "web_search": "網路搜尋",
                    "web_fetch": "網頁擷取",
                    "web_answer": "網路回答",
                    "web_answer_multi": "多來源回答",
                }.get(name, name)
                # Basic channel/guild/message are unknown at this layer; keep None
                # Try extract question from result
                q = None
                try:
                    if isinstance(result, dict):
                        q = (result.get('question') or None)
                except Exception:
                    q = None
                rid = save_tool_run(
                    kind=str(kind),
                    title=str(title),
                    description=f"工具 {name} 執行結果",
                    data=result if isinstance(result, (dict, list, str, int, float, bool, type(None))) else {"repr": str(result)},
                    question=q if isinstance(q, str) else None,
                    schema_version="1",
                )
                if rid:
                    share_url = build_tool_share_url(rid)
        except Exception:
            share_url = None
        # Pretty print small results
        try:
            txt = json.dumps(result, ensure_ascii=False)
            if len(txt) > 1200:
                txt = txt[:1200] + "..."
            # If we have a share link, append a short hint
            if share_url:
                return f"{txt}\n\n🖼️ 可嵌入詳情：{share_url}"
            return txt
        except Exception:
            base = str(result)
            if share_url:
                return f"{base}\n\n🖼️ 可嵌入詳情：{share_url}"
            return base

    async def execute_raw(self, name: str, args: Dict[str, Any]) -> Any:
        """Execute tool and return the raw python object (dict/list/str...).

        不做字串化與截斷，便於上層直接用結構化結果產生 Embed。
        """
        fn = self._tools.get(name)
        if not fn:
            return {"ok": False, "error": "unknown_tool", "name": name}
        try:
            result = fn(**args)
            if asyncio.iscoroutine(result):
                result = await result
            # Save for share (raw path) — 不改變回傳型別
            try:
                if is_mongo_enabled():
                    save_tool_run(
                        kind=name,
                        title=name,
                        description=f"工具 {name} 執行結果 (raw)",
                        data=result if isinstance(result, (dict, list, str, int, float, bool, type(None))) else {"repr": str(result)},
                    )
            except Exception:
                pass
            return result
        except TypeError:
            key = "query" if "query" in args else ("url" if "url" in args else None)
            try:
                result = fn(args.get(key, "")) if key else fn("")
                if asyncio.iscoroutine(result):
                    result = await result
                try:
                    if is_mongo_enabled():
                        save_tool_run(
                            kind=name,
                            title=name,
                            description=f"工具 {name} 執行結果 (raw)",
                            data=result if isinstance(result, (dict, list, str, int, float, bool, type(None))) else {"repr": str(result)},
                        )
                except Exception:
                    pass
                return result
            except Exception as e:  # pragma: no cover
                return {"ok": False, "error": "exec_type_error", "name": name, "message": str(e)[:200]}
        except Exception as e:
            return {"ok": False, "error": "exec_error", "name": name, "message": str(e)[:200]}

    async def try_handle(self, content: str) -> Optional[str]:
        parsed = self.parse(content)
        if not parsed:
            return None
        name, args = parsed
        return await self.execute(name, args)

    async def try_handle_structured(self, content: str) -> Optional[tuple[str, Any]]:
        """Like try_handle，但回傳 (tool_name, raw_result)。"""
        parsed = self.parse(content)
        if not parsed:
            return None
        name, args = parsed
        res = await self.execute_raw(name, args)
        return name, res
