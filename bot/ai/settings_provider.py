from __future__ import annotations

"""Settings provider for AI configuration shared with the web dashboard.

This reads from the same Mongo kv_store used by web/routes/AI.py.
Falls back to sane defaults when Mongo is not available.
"""
from typing import Any, Dict, Optional

DEFAULT_AI_SETTINGS: Dict[str, Any] = {
    "enabled": True,
    "cf_model": None,
    "fallback_models": [],
    "mongo_history": True,
    "r2_archive": True,
    "max_tokens": 800,
    "temperature": 0.6,
}


def _get_kv_col():
    try:
        from web.db_mongo import get_note_db  # type: ignore
        db = get_note_db()
        return db["kv_store"]
    except Exception:
        return None


def get_global_ai_settings() -> Dict[str, Any]:
    col = _get_kv_col()
    if col is None:
        return dict(DEFAULT_AI_SETTINGS)
    try:
        doc = col.find_one({"_id": "ai_settings"}) or {}
        val = doc.get("val") or {}
        if not isinstance(val, dict):
            return dict(DEFAULT_AI_SETTINGS)
        merged = dict(DEFAULT_AI_SETTINGS)
        merged.update(val)
        return merged
    except Exception:
        return dict(DEFAULT_AI_SETTINGS)


DEFAULT_USER_PREFS: Dict[str, Any] = {
    "system_prompt": "你是『聊天咖啡廳』的 Discord 助理，請用繁體中文、簡潔直接地回答。",
    "style": "concise",
    "auto_thread": True,
    "reply_mode": "reply",
}


def get_user_ai_prefs(discord_id: Optional[int | str]) -> Dict[str, Any]:
    if not discord_id:
        return dict(DEFAULT_USER_PREFS)
    col = _get_kv_col()
    if col is None:
        return dict(DEFAULT_USER_PREFS)
    try:
        uid = str(discord_id)
        doc = col.find_one({"_id": f"ai_prefs:{uid}"}) or {}
        val = doc.get("val") or {}
        if not isinstance(val, dict):
            return dict(DEFAULT_USER_PREFS)
        merged = dict(DEFAULT_USER_PREFS)
        merged.update(val)
        return merged
    except Exception:
        return dict(DEFAULT_USER_PREFS)


__all__ = [
    "get_global_ai_settings",
    "get_user_ai_prefs",
]
