from __future__ import annotations
"""A minimal, safe bot action router for AI tool-calls.

This module exposes a small set of actions that the AI can invoke to perform
useful, low-risk operations on behalf of the user, roughly substituting some
slash commands.

Design goals:
- Safe by default: only non-destructive or admin-gated actions are exposed.
- Context-aware: uses the current guild/channel/author context when possible.
- Compact outputs: return short text and structured payloads for the AI.
- Discord-native: utilize Discord features like embeds, reactions, and server context.

Tool interface contract (used by AIChatCog._tools):
- The callable is async and accepts a dict: {"name": str, "args": dict}
- Returns a JSON-serializable object; AIChatCog will stringify it.

Supported actions (name -> args -> description):
- ping -> {} -> Returns bot latency.
- send_message -> {content: str, channel_id?: int|"here"} -> Send a message as the bot.
- server_insights -> {} -> Returns summarized server insights.
- user_info -> {user_id?: int|"self"} -> Returns basic info of a member.
- add_reaction -> {message_id: int, emoji: str} -> Add reaction to a message.
- channel_info -> {channel_id?: int|"here"} -> Get channel information.
- role_info -> {role_name: str} -> Get role information from current server.
- reloadslash [admin] -> {} -> Sync slash commands globally, returns count.

Note: This router performs side-effects for some actions (e.g., send_message).
The returned value includes a short confirmation string for the AI to narrate.
"""

from dataclasses import dataclass
from typing import Any, Dict, Optional
import logging


try:
    import discord  # type: ignore
except Exception:  # pragma: no cover
    discord = None  # type: ignore

try:
    from bot import insights_provider  # type: ignore
except Exception:  # pragma: no cover
    insights_provider = None  # type: ignore


LOG = logging.getLogger(__name__)


@dataclass
class ActionContext:
    bot: Any
    guild: Any | None
    channel: Any | None
    author: Any | None

    @property
    def is_admin(self) -> bool:
        try:
            if self.author and getattr(self.author, 'guild_permissions', None):
                return bool(self.author.guild_permissions.administrator)
        except Exception:
            pass
        return False


class BotActionRouter:
    def __init__(self, ctx: ActionContext):
        self.ctx = ctx

    async def handle(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        name = (payload or {}).get("name")
        args = (payload or {}).get("args") or {}
        if not isinstance(args, dict):
            args = {}

        if name == "ping":
            return await self._ping()
        if name == "send_message":
            return await self._send_message(**args)
        if name == "server_insights":
            return await self._server_insights()
        if name == "user_info":
            return await self._user_info(**args)
        if name == "add_reaction":
            return await self._add_reaction(**args)
        if name == "channel_info":
            return await self._channel_info(**args)
        if name == "role_info":
            return await self._role_info(**args)
        if name == "reloadslash":
            return await self._reloadslash()

        return {"ok": False, "error": f"unknown_action: {name}"}

    async def _ping(self) -> Dict[str, Any]:
        try:
            latency_ms = round(getattr(self.ctx.bot, 'latency', 0.0) * 1000)
        except Exception:
            latency_ms = -1
        return {"ok": True, "message": f"Pong {latency_ms} ms", "latency_ms": latency_ms}

    async def _send_message(self, content: str = "", channel_id: Optional[int | str] = None) -> Dict[str, Any]:
        if not content or not isinstance(content, str):
            return {"ok": False, "error": "content_required"}
        content = content.strip()
        if len(content) > 1800:
            content = content[:1800] + "..."

        channel = None
        try:
            if channel_id in (None, "here"):
                channel = self.ctx.channel
            else:
                # Lookup by id in current bot cache
                cid = int(channel_id)  # may raise
                if hasattr(self.ctx.bot, 'get_channel'):
                    channel = self.ctx.bot.get_channel(cid)
        except Exception:
            channel = None

        if not channel:
            return {"ok": False, "error": "channel_not_found"}

        try:
            msg = await channel.send(content, allowed_mentions=getattr(discord, 'AllowedMentions', None).none() if discord else None)
            jump_url = getattr(msg, 'jump_url', None)
            return {"ok": True, "message": "message_sent", "jump_url": jump_url}
        except Exception as e:
            return {"ok": False, "error": f"send_failed: {e}"}

    async def _server_insights(self) -> Dict[str, Any]:
        if insights_provider is None:
            return {"ok": False, "error": "insights_unavailable"}
        if not self.ctx.guild:
            return {"ok": False, "error": "guild_not_available"}
        try:
            data = insights_provider.collect_server_insights(self.ctx.bot, int(self.ctx.guild.id))
            # Keep payload compact
            compact = {
                "server": data.get("server_info"),
                "message_summary": data.get("message_summary"),
                "online_stats": data.get("online_stats"),
                "updated_at": data.get("export_generated_at"),
            }
            return {"ok": True, "message": "server_insights", "data": compact}
        except Exception as e:
            return {"ok": False, "error": f"insights_failed: {e}"}

    async def _user_info(self, user_id: Any | None = None) -> Dict[str, Any]:
        member = None
        try:
            if (user_id in (None, "self")) and self.ctx.author:
                member = self.ctx.author
            elif user_id is not None and self.ctx.guild:
                uid = int(user_id)
                member = self.ctx.guild.get_member(uid)
        except Exception:
            member = None

        if not member:
            return {"ok": False, "error": "member_not_found"}

        try:
            info = {
                "id": member.id,
                "name": getattr(member, 'name', str(member)),
                "joined_at": getattr(getattr(member, 'joined_at', None), 'strftime', lambda *_: None)("%Y-%m-%d") if getattr(member, 'joined_at', None) else None,
                "roles": [r.name for r in getattr(member, 'roles', []) if getattr(r, 'name', '') != "@everyone"],
                "status": str(getattr(member, 'status', 'unknown')),
            }
            return {"ok": True, "message": "user_info", "data": info}
        except Exception as e:
            return {"ok": False, "error": f"user_info_failed: {e}"}

    async def _add_reaction(self, message_id: Any = None, emoji: str = "👍") -> Dict[str, Any]:
        """Add a reaction to a message."""
        if not message_id:
            return {"ok": False, "error": "message_id_required"}
        
        if not self.ctx.channel:
            return {"ok": False, "error": "channel_not_available"}
        
        try:
            msg_id = int(message_id)
            message = await self.ctx.channel.fetch_message(msg_id)
            await message.add_reaction(emoji)
            return {"ok": True, "message": "reaction_added", "emoji": emoji}
        except (discord.NotFound, ValueError):
            return {"ok": False, "error": "message_not_found"}
        except Exception as e:
            return {"ok": False, "error": f"reaction_failed: {e}"}

    async def _channel_info(self, channel_id: Any = None) -> Dict[str, Any]:
        """Get information about a channel."""
        channel = None
        try:
            if channel_id in (None, "here"):
                channel = self.ctx.channel
            else:
                # Lookup by id in current bot cache
                cid = int(channel_id)  # may raise
                if hasattr(self.ctx.bot, 'get_channel'):
                    channel = self.ctx.bot.get_channel(cid)
        except Exception:
            channel = None

        if not channel:
            return {"ok": False, "error": "channel_not_found"}

        try:
            info = {
                "id": channel.id,
                "name": getattr(channel, 'name', str(channel)),
                "type": str(getattr(channel, 'type', 'unknown')),
                "category": getattr(getattr(channel, 'category', None), 'name', None),
                "member_count": len(getattr(channel, 'members', [])),
                "topic": getattr(channel, 'topic', None),
                "created_at": getattr(getattr(channel, 'created_at', None), 'strftime', lambda *_: None)("%Y-%m-%d") if getattr(channel, 'created_at', None) else None,
            }
            return {"ok": True, "message": "channel_info", "data": info}
        except Exception as e:
            return {"ok": False, "error": f"channel_info_failed: {e}"}

    async def _role_info(self, role_name: str = "") -> Dict[str, Any]:
        """Get information about a role in the current server."""
        if not role_name or not self.ctx.guild:
            return {"ok": False, "error": "role_name_required_or_no_guild"}
        
        try:
            # Find role by name (case-insensitive)
            role = None
            for r in self.ctx.guild.roles:
                if r.name.lower() == role_name.lower():
                    role = r
                    break
            
            if not role:
                return {"ok": False, "error": "role_not_found"}
            
            info = {
                "id": role.id,
                "name": role.name,
                "color": str(role.color),
                "member_count": len(role.members),
                "position": role.position,
                "mentionable": role.mentionable,
                "permissions": {
                    "administrator": role.permissions.administrator,
                    "manage_guild": role.permissions.manage_guild,
                    "manage_channels": role.permissions.manage_channels,
                    "manage_messages": role.permissions.manage_messages,
                },
                "created_at": role.created_at.strftime("%Y-%m-%d") if role.created_at else None,
            }
            return {"ok": True, "message": "role_info", "data": info}
        except Exception as e:
            return {"ok": False, "error": f"role_info_failed: {e}"}

    async def _reloadslash(self) -> Dict[str, Any]:
        if not self.ctx.is_admin:
            return {"ok": False, "error": "admin_required"}
        try:
            tree = getattr(self.ctx.bot, 'tree', None)
            if not tree:
                return {"ok": False, "error": "tree_unavailable"}
            cmds = await tree.sync()
            return {"ok": True, "message": "slash_synced", "count": len(cmds)}
        except Exception as e:
            return {"ok": False, "error": f"sync_failed: {e}"}
