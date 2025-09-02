#!/usr/bin/env python3
"""
聊天咖啡廳 MCP Server
為 AI 提供 Discord 機器人、網站和社群相關資訊的 Model Context Protocol 服務器
"""

import asyncio
import json
import logging
from typing import Any, Dict, List, Optional
import os
import sys
import fnmatch
import re

# Add project root to sys.path
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import (
    Resource,
    Tool,
    TextContent,
    CallToolResult,
    ListResourcesResult,
    ListToolsResult,
    ReadResourceResult,
)

# Import bot modules
try:
    from config import Config
    from bot.insights_provider import collect_server_insights
    from web.db_mongo import get_cache as mongo_get_cache
except ImportError as e:
    logging.warning(f"MCP Server: 無法載入模組: {e}")
    Config = None
    collect_server_insights = None
    mongo_get_cache = None


class ChatCoffeeBotMCPServer:
    """聊天咖啡廳機器人 MCP 服務器"""
    
    def __init__(self):
        self.server = Server("chat-coffee-bot")
        self.bot = None
        self.setup_handlers()
        
    def setup_handlers(self):
        """設定 MCP 服務器處理程序"""
        
        @self.server.list_resources()
        async def list_resources() -> ListResourcesResult:
            """列出可用的資源"""
            resources = [
                Resource(
                    uri="coffee-bot://info/general",
                    name="機器人基本資訊",
                    description="聊天咖啡廳 Discord 機器人的基本資訊和功能介紹",
                    mimeType="application/json"
                ),
                Resource(
                    uri="coffee-bot://info/commands",
                    name="機器人指令列表",
                    description="所有可用的機器人指令和使用方法",
                    mimeType="application/json"
                ),
                Resource(
                    uri="coffee-bot://info/community",
                    name="社群資訊",
                    description="聊天咖啡廳社群和網站相關資訊",
                    mimeType="application/json"
                ),
                Resource(
                    uri="coffee-bot://info/features",
                    name="功能特色",
                    description="機器人的主要功能和特色介紹",
                    mimeType="application/json"
                )
            ]
            return ListResourcesResult(resources=resources)
            
        @self.server.read_resource()
        async def read_resource(uri: str) -> ReadResourceResult:
            """讀取指定資源的內容"""
            
            if uri == "coffee-bot://info/general":
                return ReadResourceResult(
                    contents=[
                        TextContent(
                            type="text",
                            text=json.dumps(await self._get_bot_general_info(), ensure_ascii=False, indent=2)
                        )
                    ]
                )
            elif uri == "coffee-bot://info/commands":
                return ReadResourceResult(
                    contents=[
                        TextContent(
                            type="text",
                            text=json.dumps(await self._get_bot_commands(), ensure_ascii=False, indent=2)
                        )
                    ]
                )
            elif uri == "coffee-bot://info/community":
                return ReadResourceResult(
                    contents=[
                        TextContent(
                            type="text",
                            text=json.dumps(await self._get_community_info(), ensure_ascii=False, indent=2)
                        )
                    ]
                )
            elif uri == "coffee-bot://info/features":
                return ReadResourceResult(
                    contents=[
                        TextContent(
                            type="text",
                            text=json.dumps(await self._get_features_info(), ensure_ascii=False, indent=2)
                        )
                    ]
                )
            else:
                raise ValueError(f"未知的資源 URI: {uri}")
                
        @self.server.list_tools()
        async def list_tools() -> ListToolsResult:
            """列出可用的工具"""
            tools = [
                Tool(
                    name="get_server_status",
                    description="獲取 Discord 伺服器狀態和統計資料",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "guild_id": {
                                "type": "string",
                                "description": "Discord 伺服器 ID，預設為聊天咖啡廳伺服器"
                            }
                        }
                    }
                ),
                Tool(
                    name="get_bot_stats",
                    description="獲取機器人運行統計資料",
                    inputSchema={
                        "type": "object",
                        "properties": {}
                    }
                ),
                Tool(
                    name="search_commands",
                    description="搜索特定功能的機器人指令",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "query": {
                                "type": "string",
                                "description": "搜索關鍵字，如：語音、檢舉、帳號等"
                            }
                        },
                        "required": ["query"]
                    }
                ),
                Tool(
                    name="get_website_info",
                    description="獲取聊天咖啡廳網站和相關服務資訊",
                    inputSchema={
                        "type": "object",
                        "properties": {}
                    }
                )
                ,
                Tool(
                    name="read_repo_file",
                    description="讀取專案內的文字檔案（受允許清單與大小限制保護）",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "path": {"type": "string", "description": "相對於專案根目錄的檔案路徑，如 bot/cogs/ai_chat_cog.py"},
                            "max_bytes": {"type": "integer", "description": "最大讀取位元組數（預設 120000）"}
                        },
                        "required": ["path"],
                    }
                ),
                Tool(
                    name="search_repo",
                    description="在專案中搜尋關鍵字（支援簡單萬用字元路徑過濾）",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "query": {"type": "string", "description": "要搜尋的文字或正則(預設為普通子字串)"},
                            "include": {"type": "string", "description": "路徑過濾，例如 bot/**/*.py 或 **/*.md"},
                            "max_results": {"type": "integer", "description": "最多回傳的比對筆數（預設 50）"},
                            "use_regex": {"type": "boolean", "description": "是否以正則搜尋（預設 False）"}
                        },
                        "required": ["query"],
                    }
                ),
                Tool(
                    name="list_repo_files",
                    description="列出專案檔案（受允許清單保護）",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "base": {"type": "string", "description": "起始目錄，相對於根目錄（預設 .）"},
                            "include": {"type": "string", "description": "路徑過濾，例如 bot/**/*.py 或 **/*.md"},
                            "max_results": {"type": "integer", "description": "最多回傳筆數（預設 200）"}
                        }
                    }
                ),
                Tool(
                    name="list_cogs",
                    description="列出 bot/cogs 下的 Cog 檔案與可能的指令名稱（靜態分析）",
                    inputSchema={
                        "type": "object",
                        "properties": {}
                    }
                ),
                Tool(
                    name="get_config_summary",
                    description="回傳安全化的 Config 設定摘要（不含敏感資訊）",
                    inputSchema={
                        "type": "object",
                        "properties": {}
                    }
                )
            ]
            return ListToolsResult(tools=tools)
            
        @self.server.call_tool()
        async def call_tool(name: str, arguments: Dict[str, Any]) -> CallToolResult:
            """執行指定的工具"""
            
            if name == "get_server_status":
                guild_id = arguments.get("guild_id", Config.GUILD_ID if Config else "541557358048837654")
                result = await self._get_server_status(guild_id)
                return CallToolResult(
                    content=[
                        TextContent(
                            type="text",
                            text=json.dumps(result, ensure_ascii=False, indent=2)
                        )
                    ]
                )
                
            elif name == "get_bot_stats":
                result = await self._get_bot_stats()
                return CallToolResult(
                    content=[
                        TextContent(
                            type="text",
                            text=json.dumps(result, ensure_ascii=False, indent=2)
                        )
                    ]
                )
                
            elif name == "search_commands":
                query = arguments.get("query", "")
                result = await self._search_commands(query)
                return CallToolResult(
                    content=[
                        TextContent(
                            type="text",
                            text=json.dumps(result, ensure_ascii=False, indent=2)
                        )
                    ]
                )
                
            elif name == "get_website_info":
                result = await self._get_website_info()
                return CallToolResult(
                    content=[
                        TextContent(
                            type="text",
                            text=json.dumps(result, ensure_ascii=False, indent=2)
                        )
                    ]
                )
            elif name == "read_repo_file":
                path = arguments.get("path", "")
                max_bytes = int(arguments.get("max_bytes", 120_000))
                result = self._read_repo_file(path, max_bytes=max_bytes)
                return CallToolResult(
                    content=[TextContent(type="text", text=json.dumps(result, ensure_ascii=False, indent=2))]
                )
            elif name == "search_repo":
                query = str(arguments.get("query", "")).strip()
                include = str(arguments.get("include", "")) or None
                max_results = int(arguments.get("max_results", 50))
                use_regex = bool(arguments.get("use_regex", False))
                result = self._search_repo(query=query, include=include, max_results=max_results, use_regex=use_regex)
                return CallToolResult(
                    content=[TextContent(type="text", text=json.dumps(result, ensure_ascii=False, indent=2))]
                )
            elif name == "list_repo_files":
                base = str(arguments.get("base", "."))
                include = str(arguments.get("include", "")) or None
                max_results = int(arguments.get("max_results", 200))
                result = self._list_repo_files(base=base, include=include, max_results=max_results)
                return CallToolResult(
                    content=[TextContent(type="text", text=json.dumps(result, ensure_ascii=False, indent=2))]
                )
            elif name == "list_cogs":
                result = self._list_cogs()
                return CallToolResult(
                    content=[TextContent(type="text", text=json.dumps(result, ensure_ascii=False, indent=2))]
                )
            elif name == "get_config_summary":
                result = self._get_config_summary()
                return CallToolResult(
                    content=[TextContent(type="text", text=json.dumps(result, ensure_ascii=False, indent=2))]
                )
            else:
                raise ValueError(f"未知的工具: {name}")

    async def _get_bot_general_info(self) -> Dict[str, Any]:
        """獲取機器人基本資訊"""
        return {
            "name": "聊天咖啡廳 Discord 機器人",
            "description": "功能豐富的 Discord 社群管理機器人，結合網頁後台管理系統",
            "version": "2.5.0",
            "author": "聊天咖啡廳團隊",
            "capabilities": [
                "語音頻道自動管理",
                "用戶資料庫管理", 
                "檢舉仲裁系統",
                "公告通知系統",
                "AI 智能對話",
                "支付整合功能",
                "網頁後台管理",
                "伺服器狀態監控"
            ],
            "programming_language": "Python",
            "framework": "discord.py 2.4.0+",
            "ai_features": {
                "provider": "Cloudflare Workers AI",
                "model": "@cf/openai/gpt-oss-120b",
                "capabilities": ["智能對話", "工具調用", "網頁搜索", "內容抓取"]
            }
        }

    async def _get_bot_commands(self) -> Dict[str, Any]:
        """獲取機器人指令資訊"""
        return {
            "公告功能": {
                "/公告": "發布公告到指定頻道",
                "說明": "管理員可使用此功能發布重要公告"
            },
            "帳號管理": {
                "/創建帳號": "創建一個新的用戶帳號",
                "/登入": "登入到您的帳號",
                "/使用者": "查看您的個人資料",
                "說明": "用戶帳號系統管理功能"
            },
            "語音頻道管理": {
                "/管理語音頻道": "管理您當前的語音頻道",
                "/set_channel_region": "設置語音頻道的區域",
                "/mute_user": "將指定用戶靜音",
                "/deafen_user": "將指定用戶禁聲",
                "說明": "語音頻道相關管理功能"
            },
            "用戶資訊": {
                "/搜尋使用者": "搜尋伺服器中的用戶",
                "說明": "查詢用戶相關資訊"
            },
            "檢舉系統": {
                "/檢舉紀錄": "查詢指定用戶的檢舉紀錄",
                "/被檢舉紀錄": "查詢指定用戶的被檢舉紀錄",
                "說明": "完整的檢舉仲裁系統"
            },
            "AI 對話": {
                "@機器人": "在公頻 @ 機器人開始 AI 對話",
                "/ai編輯": "編輯 AI 的上一則回覆", 
                "/ai回覆": "讓 AI 回覆特定訊息",
                "說明": "基於 Cloudflare Workers AI 的智能對話功能"
            },
            "聊天管理": {
                "/聊天": "發送訊息，可指定回覆目標",
                "/編輯聊天": "編輯機器人訊息",
                "說明": "聊天相關管理功能"
            },
            "輔助功能": {
                "/指令": "顯示所有可用的機器人指令",
                "說明": "查看完整指令列表"
            }
        }

    async def _get_community_info(self) -> Dict[str, Any]:
        """獲取社群資訊"""
        return {
            "社群名稱": "聊天咖啡廳",
            "Discord伺服器": {
                "邀請連結": "https://discord.gg/VzdeVzHfxB",
                "伺服器ID": "541557358048837654",
                "說明": "活躍的中文 Discord 社群，歡迎所有人加入討論"
            },
            "官方網站": {
                "網址": "https://www.coffeeshoptw.com/",
                "功能": ["用戶資訊展示", "社群動態", "相關連結"],
                "說明": "聊天咖啡廳官方網站，提供社群相關資訊"
            },
            "管理後台": {
                "網址": "https://dashboard.coffeeshoptw.com/",
                "功能": [
                    "機器人狀態監控",
                    "用戶管理",
                    "檢舉案件處理",
                    "伺服器統計",
                    "語音頻道管理"
                ],
                "權限": "僅限管理員存取",
                "說明": "網頁版管理介面，方便管理員進行各項管理作業"
            },
            "聯絡方式": {
                "Email": "contact@coffeeshoptw.com",
                "Discord": "在聊天咖啡廳伺服器內聯絡管理員"
            },
            "社群特色": [
                "友善的中文交流環境",
                "完整的機器人輔助系統",
                "活躍的語音頻道互動", 
                "定期的社群活動",
                "AI 智能對話服務"
            ]
        }

    async def _get_features_info(self) -> Dict[str, Any]:
        """獲取功能特色資訊"""
        return {
            "核心特色": {
                "AI 智能對話": {
                    "技術": "Cloudflare Workers AI",
                    "模型": "Llama 4 Scout 17B 16e Instruct",
                    "功能": [
                        "自然語言對話",
                        "Discord 格式優化",
                        "工具調用能力",
                        "網頁搜索整合",
                        "對話歷史管理"
                    ]
                },
                "語音頻道管理": {
                    "自動創建": "使用者加入指定頻道時自動創建專屬語音頻道",
                    "權限控制": "頻道創建者擁有管理權限",
                    "自動清理": "空頻道會自動刪除",
                    "區域設定": "支援語音品質優化"
                },
                "檢舉系統": {
                    "完整流程": "從檢舉提交到案件處理的完整流程",
                    "互動表單": "Discord 原生互動式檢舉表單",
                    "案件追蹤": "檢舉案件編號和狀態追蹤",
                    "管理員工具": "管理員專用的案件查詢和處理工具"
                }
            },
            "技術架構": {
                "後端": "Python + discord.py + Flask",
                "資料庫": "MongoDB + Redis 快取",
                "AI": "Cloudflare Workers AI",
                "部署": "Railway 平台自動部署",
                "監控": "完整的日誌和狀態監控"
            },
            "安全特性": {
                "權限分級": "細緻的權限控制系統",
                "資料保護": "用戶資料加密存儲",
                "API 安全": "完整的 API 認證和授權",
                "審計日誌": "所有操作都有完整記錄"
            }
        }

    async def _get_server_status(self, guild_id: str) -> Dict[str, Any]:
        """獲取伺服器狀態"""
        try:
            if collect_server_insights and self.bot:
                insights = collect_server_insights(self.bot, int(guild_id))
                return {
                    "status": "online",
                    "guild_id": guild_id,
                    "insights": insights,
                    "timestamp": insights.get("timestamp", "N/A")
                }
            else:
                # 從 MongoDB 快取獲取資料
                cache_data = {}
                if mongo_get_cache:
                    cache_data = mongo_get_cache("server_insights", {})
                
                return {
                    "status": "limited_info",
                    "guild_id": guild_id,
                    "message": "機器人實例不可用，返回快取資料",
                    "cached_data": cache_data
                }
        except Exception as e:
            return {
                "status": "error",
                "guild_id": guild_id,
                "error": str(e),
                "message": "無法獲取伺服器狀態"
            }

    async def _get_bot_stats(self) -> Dict[str, Any]:
        """獲取機器人統計資料"""
        try:
            stats = {
                "status": "running" if self.bot else "not_connected",
                "uptime": "N/A",
                "guilds": "N/A",
                "users": "N/A",
                "commands_processed": "N/A",
                "ai_conversations": "N/A"
            }
            
            if self.bot:
                stats.update({
                    "guilds": len(self.bot.guilds) if hasattr(self.bot, 'guilds') else "N/A",
                    "latency": f"{round(self.bot.latency * 1000)}ms" if hasattr(self.bot, 'latency') else "N/A"
                })
            
            # 嘗試從快取獲取更多統計資料
            if mongo_get_cache:
                cached_stats = mongo_get_cache("bot_stats", {})
                stats.update(cached_stats)
                
            return stats
        except Exception as e:
            return {
                "status": "error",
                "error": str(e),
                "message": "無法獲取機器人統計資料"
            }

    async def _search_commands(self, query: str) -> Dict[str, Any]:
        """搜索指令"""
        commands = await self._get_bot_commands()
        results = {}
        query_lower = query.lower()
        
        for category, category_commands in commands.items():
            category_results = {}
            for cmd, description in category_commands.items():
                if cmd == "說明":
                    continue
                if (query_lower in cmd.lower() or 
                    query_lower in description.lower() or
                    query_lower in category.lower()):
                    category_results[cmd] = description
            
            if category_results:
                results[category] = category_results
        
        return {
            "query": query,
            "results": results,
            "total_found": sum(len(cmds) for cmds in results.values())
        }

    async def _get_website_info(self) -> Dict[str, Any]:
        """獲取網站相關資訊"""
        return {
            "官方網站": {
                "網址": "https://www.coffeeshoptw.com/",
                "功能": [
                    "社群資訊展示",
                    "用戶資料查詢",
                    "最新消息發布",
                    "相關連結導航"
                ],
                "技術": "Flask + Bootstrap + MongoDB"
            },
            "管理後台": {
                "網址": "https://dashboard.coffeeshoptw.com/",
                "登入方式": "Discord OAuth2",
                "主要功能": [
                    "機器人狀態監控和控制",
                    "用戶管理和權限設定",
                    "檢舉案件查看和處理",
                    "伺服器數據統計圖表",
                    "語音頻道管理工具",
                    "支付系統管理"
                ],
                "存取權限": "需要伺服器管理員身分組"
            },
            "API 端點": {
                "機器人狀態": "/api/bot/status",
                "環境資訊": "/api/environment-info", 
                "成員資料": "/api/discord/members",
                "支付相關": "/pay/icashpay/*、/pay/paypal/*"
            },
            "支付整合": {
                "支援平台": ["iCashPay", "PayPal", "PayUNI"],
                "模式": "支援模擬和正式環境切換",
                "診斷工具": "內建 API 診斷端點"
            }
        }

    def set_bot_instance(self, bot):
        """設定機器人實例以獲取即時資料"""
        self.bot = bot

    # ---------------------
    # Repo helper functions
    # ---------------------
    @staticmethod
    def _project_root() -> str:
        return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    @staticmethod
    def _is_allowed_path(abs_path: str, root: str) -> bool:
        # 限制在專案根目錄底下，且副檔名屬於安全文本類型
        if not abs_path.startswith(root + os.sep):
            return False
        allowed_ext = {".py", ".md", ".txt", ".json", ".toml", ".yaml", ".yml", ".ini"}
        _, ext = os.path.splitext(abs_path)
        return ext.lower() in allowed_ext

    def _read_repo_file(self, path: str, *, max_bytes: int = 120_000) -> Dict[str, Any]:
        root = self._project_root()
        # Normalize path
        norm = os.path.normpath(path).lstrip("/\\")
        abs_path = os.path.abspath(os.path.join(root, norm))
        if not self._is_allowed_path(abs_path, root):
            return {"ok": False, "error": "path_not_allowed", "path": path}
        if not os.path.exists(abs_path) or not os.path.isfile(abs_path):
            return {"ok": False, "error": "not_found", "path": path}
        try:
            with open(abs_path, "rb") as f:
                data = f.read(max_bytes)
            try:
                text = data.decode("utf-8")
            except Exception:
                # fallback to latin-1 to avoid errors; still text-like
                text = data.decode("latin-1", "replace")
            return {
                "ok": True,
                "path": path,
                "size": os.path.getsize(abs_path),
                "truncated": os.path.getsize(abs_path) > len(data),
                "content": text,
            }
        except Exception as e:
            return {"ok": False, "error": str(e), "path": path}

    def _iter_files(self, base: str = "."):
        root = self._project_root()
        base_norm = os.path.normpath(base).lstrip("/\\")
        abs_base = os.path.abspath(os.path.join(root, base_norm))
        if not abs_base.startswith(root + os.sep):
            return
        for dirpath, _dirnames, filenames in os.walk(abs_base):
            for fn in filenames:
                abs_path = os.path.join(dirpath, fn)
                if self._is_allowed_path(abs_path, root):
                    rel = os.path.relpath(abs_path, root)
                    yield abs_path, rel

    def _list_repo_files(self, *, base: str = ".", include: Optional[str] = None, max_results: int = 200) -> Dict[str, Any]:
        try:
            items: List[str] = []
            for _abs, rel in self._iter_files(base):
                if include and not fnmatch.fnmatch(rel.replace("\\", "/"), include):
                    continue
                items.append(rel)
                if len(items) >= max_results:
                    break
            return {"ok": True, "count": len(items), "files": items}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def _search_repo(self, *, query: str, include: Optional[str] = None, max_results: int = 50, use_regex: bool = False) -> Dict[str, Any]:
        try:
            results: List[Dict[str, Any]] = []
            if not query:
                return {"ok": True, "matches": results}
            pattern = re.compile(query) if use_regex else None
            for abs_path, rel in self._iter_files("."):
                if include and not fnmatch.fnmatch(rel.replace("\\", "/"), include):
                    continue
                try:
                    with open(abs_path, "r", encoding="utf-8", errors="replace") as f:
                        for i, line in enumerate(f, start=1):
                            hay = line.rstrip("\n")
                            hit = (pattern.search(hay) is not None) if pattern else (query in hay)
                            if hit:
                                results.append({"file": rel, "line": i, "text": hay[:400]})
                                if len(results) >= max_results:
                                    return {"ok": True, "matches": results}
                except Exception:
                    continue
            return {"ok": True, "matches": results}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def _list_cogs(self) -> Dict[str, Any]:
        root = self._project_root()
        cogs_dir = os.path.join(root, "bot", "cogs")
        data: Dict[str, Any] = {"ok": True, "cogs": []}
        if not os.path.isdir(cogs_dir):
            return {"ok": False, "error": "cogs_dir_not_found"}
        for fn in os.listdir(cogs_dir):
            if not fn.endswith(".py"):
                continue
            rel = os.path.join("bot", "cogs", fn)
            path = os.path.join(cogs_dir, fn)
            entry: Dict[str, Any] = {"file": rel, "commands": []}
            try:
                with open(path, "r", encoding="utf-8", errors="replace") as f:
                    content = f.read()
                # naive scan for app_commands names
                for m in re.finditer(r"@discord\\.app_commands\\.command\\(name=['\"]([^'\"]+)['\"]", content):
                    entry["commands"].append(m.group(1))
                # context menu
                for m in re.finditer(r"@discord\\.app_commands\\.context_menu\\(name=['\"]([^'\"]+)['\"]", content):
                    entry["commands"].append(m.group(1))
            except Exception:
                pass
            data["cogs"].append(entry)
        data["count"] = len(data["cogs"])  # type: ignore[index]
        return data

    def _get_config_summary(self) -> Dict[str, Any]:
        try:
            cfg = Config if Config else None
            env = {
                "CLOUDFLARE_ACCOUNT_ID": bool(os.getenv("CLOUDFLARE_ACCOUNT_ID")),
                "CLOUDFLARE_API_TOKEN": bool(os.getenv("CLOUDFLARE_API_TOKEN")),
            }
            # Avoid exposing secrets; only booleans or safe constants
            summary = {
                "ok": True,
                "env_flags": env,
            }
            # Optional safe attributes from Config
            safe_keys = [
                "ENV", "DEBUG", "GUILD_ID", "BOT_PREFIX", "OAUTH_ENABLED",
            ]
            if cfg is not None:
                for k in safe_keys:
                    if hasattr(cfg, k):
                        try:
                            summary[k] = getattr(cfg, k)
                        except Exception:
                            pass
            return summary
        except Exception as e:
            return {"ok": False, "error": str(e)}

    async def run(self):
        """運行 MCP 服務器"""
        async with stdio_server() as (read_stream, write_stream):
            await self.server.run(
                read_stream,
                write_stream,
                self.server.create_initialization_options()
            )


# MCP Server 實例
mcp_server_instance = ChatCoffeeBotMCPServer()


def get_mcp_server():
    """獲取 MCP 服務器實例"""
    return mcp_server_instance


def main():
    """主程序入口"""
    import argparse
    parser = argparse.ArgumentParser(description="聊天咖啡廳 MCP Server")
    parser.add_argument("--stdio", action="store_true", help="使用 stdio 傳輸")
    args = parser.parse_args()
    
    if args.stdio:
        asyncio.run(mcp_server_instance.run())
    else:
        print("請使用 --stdio 參數運行 MCP 服務器")


if __name__ == "__main__":
    main()