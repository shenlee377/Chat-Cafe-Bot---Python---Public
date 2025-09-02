"""Shared Server Insights data aggregation.

This module centralizes collection of server (guild) insights so both:
  - Discord slash commands (server_insights_cog)
  - Flask download routes (web/routes/download.py)
can reuse identical logic without duplication.

Data sources (Mongo cache written by metrics_cog):
  message_metrics (by_minute, by_hour, updated_at)
  member_activity_metrics (members, updated_at)
  announcement_events (list)
  recent_threads (list)
  message_heatmap (buckets)

Fallbacks: if cache or guild not available, fields degrade gracefully.
"""
from __future__ import annotations
import datetime as _dt
from typing import Dict, Any
import logging

try:  # Lazy import for environments where discord not yet installed
    import discord  # type: ignore
except Exception:  # pragma: no cover
    discord = None  # type: ignore

try:
    from web.db_mongo import get_cache as mongo_get_cache  # type: ignore
except Exception:  # pragma: no cover
    def mongo_get_cache(*a, **k):  # type: ignore
        return None

LOG = logging.getLogger(__name__)


def _utcnow():
    return _dt.datetime.utcnow()


def collect_server_insights(bot, guild_id: int) -> Dict[str, Any]:
    """Collect insights for a guild id.

    bot: discord.Client (or subclass) expected to have get_guild.
    Returns a dictionary even if guild not found (with error flag).
    """
    now = _utcnow()
    guild = None
    if bot and hasattr(bot, 'get_guild'):
        try:
            guild = bot.get_guild(int(guild_id))  # type: ignore[arg-type]
        except Exception:
            guild = None
    if not guild:
        return {
            'error': 'guild_not_found',
            'guild_id': guild_id,
            'export_generated_at': now.isoformat()
        }

    hour_ago = now - _dt.timedelta(hours=1)
    day_ago = now - _dt.timedelta(hours=24)

    msg_metrics = mongo_get_cache('message_metrics') or {}
    by_minute = msg_metrics.get('by_minute') or {}
    by_hour = msg_metrics.get('by_hour') or {}
    last_60 = 0
    last_24h = 0
    try:
        for k, v in by_minute.items():
            try:
                ts = _dt.datetime.strptime(k, '%Y-%m-%dT%H:%M')
            except Exception:
                continue
            if ts >= hour_ago:
                last_60 += int(v or 0)
            if ts >= day_ago:
                last_24h += int(v or 0)
    except Exception:
        pass

    member_metrics = mongo_get_cache('member_activity_metrics') or {}
    members_meta = member_metrics.get('members') if isinstance(member_metrics, dict) else {}
    active_24h = 0
    retention_rows = []
    if isinstance(members_meta, dict):
        for uid, meta in members_meta.items():
            last_active = meta.get('last_active_at')
            la_dt = None
            if last_active:
                try:
                    la_dt = _dt.datetime.fromisoformat(last_active)
                except Exception:
                    la_dt = None
            if la_dt and la_dt >= day_ago:
                active_24h += 1
            retention_rows.append({
                'user_id': uid,
                'first_join_at': meta.get('first_join_at'),
                'last_active_at': meta.get('last_active_at'),
                'msg_count': meta.get('msg_count', 0),
                'react_count': meta.get('react_count', 0),
                'removed_at': meta.get('removed_at')
            })

    announcement_events = mongo_get_cache('announcement_events') or []
    recent_threads = mongo_get_cache('recent_threads') or []
    heatmap_cache = mongo_get_cache('message_heatmap') or {}
    heatmap_buckets = heatmap_cache.get('buckets') if isinstance(heatmap_cache, dict) else {}

    try:
        online_count = sum(1 for m in guild.members if m.status != discord.Status.offline)  # type: ignore[attr-defined]
        bot_count = sum(1 for m in guild.members if m.bot)  # type: ignore[attr-defined]
    except Exception:
        online_count = bot_count = 0

    insights = {
        'server_info': {
            'id': guild.id,
            'name': guild.name,
            'member_count': guild.member_count,
            'created_at': guild.created_at.replace(tzinfo=None).isoformat() if getattr(guild, 'created_at', None) else None,
        },
        'message_summary': {
            'last_60_min': last_60,
            'last_24h': last_24h,
            'by_minute_size': len(by_minute),
            'by_hour_size': len(by_hour),
        },
        'member_activity': {
            'active_24h': active_24h,
            'rows': retention_rows,
            'updated_at': member_metrics.get('updated_at') if isinstance(member_metrics, dict) else None,
        },
        'announcement_events': announcement_events if isinstance(announcement_events, list) else [],
        'recent_threads': recent_threads if isinstance(recent_threads, list) else [],
        'heatmap': heatmap_buckets if isinstance(heatmap_buckets, dict) else {},
        'online_stats': {
            'online_members': online_count,
            'bot_count': bot_count,
            'human_count': (guild.member_count - bot_count) if guild.member_count is not None else None
        },
        'cache_updated_at': msg_metrics.get('updated_at') if isinstance(msg_metrics, dict) else None,
        'export_generated_at': now.isoformat()
    }
    return insights
