from __future__ import annotations
"""AI persistence utilities: MongoDB conversation history and Cloudflare R2 archiving.

Environment toggles (optional):
  - AI_HISTORY_MONGO=1  enable MongoDB storage (default: auto if web.db_mongo available)
  - AI_ARCHIVE_R2=1     enable R2 text archive for long outputs

Mongo collections:
  - ai_messages: per-message records for chat history

R2 keys:
  - ai/{guild_id}/{channel_id}/YYYY/MM/DD/{timestamp}-{suffix}.txt
"""

import os
import json
import datetime as _dt
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin

_mongo_ready = False
_r2_ready = False

# ---- Try Mongo helpers (via shim) ----
try:  # pragma: no cover - availability depends on deployment
    from web.db_mongo import get_note_db  # type: ignore
    _ = get_note_db  # silence linter
    _mongo_ready = True
except Exception:  # pragma: no cover
    get_note_db = None  # type: ignore
    _mongo_ready = False

# ---- Try R2 helpers ----
try:  # pragma: no cover - availability depends on deployment
    from Userfile.cloudflare.storage_cloudflare import (
        upload_bytes,
        generate_presigned_get,
        R2_PUBLIC_BASE,
    )  # type: ignore
    _r2_ready = True
except Exception:  # pragma: no cover
    def upload_bytes(*a, **k):  # type: ignore
        return False
    def generate_presigned_get(*a, **k):  # type: ignore
        return None
    R2_PUBLIC_BASE = None  # type: ignore
    _r2_ready = False

_MONGO_TOGGLE = os.getenv("AI_HISTORY_MONGO")
_R2_TOGGLE = os.getenv("AI_ARCHIVE_R2")


def is_mongo_enabled() -> bool:
    if _MONGO_TOGGLE is not None:
        return _MONGO_TOGGLE == "1"
    return _mongo_ready


def is_r2_enabled() -> bool:
    if _R2_TOGGLE is not None:
        return _R2_TOGGLE == "1"
    return _r2_ready


# ===== Mongo history =====

def _ai_messages_col():  # pragma: no cover
    if not is_mongo_enabled() or not get_note_db:
        raise RuntimeError("Mongo not available")
    db = get_note_db()
    col = db["ai_messages"]
    try:
        col.create_index([("channel_id", 1), ("ts", -1)])
        col.create_index([("guild_id", 1), ("ts", -1)])
    except Exception:
        pass
    return col


def _ai_tool_runs_col():  # pragma: no cover
    if not is_mongo_enabled() or not get_note_db:
        raise RuntimeError("Mongo not available")
    db = get_note_db()
    col = db["ai_tool_runs"]
    try:
        col.create_index([("created_at", -1)])
        col.create_index([("kind", 1), ("created_at", -1)])
        col.create_index([("channel_id", 1), ("created_at", -1)])
        col.create_index([("guild_id", 1), ("created_at", -1)])
    except Exception:
        pass
    return col


def save_ai_message(
    *,
    guild_id: int | None,
    channel_id: int | None,
    user_id: int | None,
    username: str | None,
    role: str,
    content: str,
    message_id: int | None = None,
    meta: Optional[Dict[str, Any]] = None,
) -> Optional[str]:
    """Insert one message into ai_messages; returns inserted id (str) or None."""
    if not is_mongo_enabled():
        return None
    try:
        col = _ai_messages_col()
        doc = {
            "guild_id": int(guild_id) if guild_id else None,
            "channel_id": int(channel_id) if channel_id else None,
            "user_id": int(user_id) if user_id else None,
            "username": username,
            "role": role,
            "content": content,
            "message_id": int(message_id) if message_id else None,
            "ts": _dt.datetime.utcnow(),
            "meta": meta or {},
        }
        res = col.insert_one(doc)
        return str(res.inserted_id)
    except Exception:
        return None


def get_recent_history_as_chat(
    channel_id: int,
    *,
    limit_pairs: int = 3,
) -> List[Dict[str, str]]:
    """Return recent chat messages as [{role, content}], up to ~2*limit_pairs items.

    If Mongo is disabled/unavailable, returns empty list.
    """
    if not is_mongo_enabled():
        return []
    try:
        col = _ai_messages_col()
        cur = (
            col.find({"channel_id": int(channel_id)})
            .sort("ts", -1)
            .limit(max(2 * limit_pairs, 2))
        )
        docs = list(cur)[::-1]  # oldest-first
        out: List[Dict[str, str]] = []
        for d in docs[-2 * limit_pairs :]:
            role = d.get("role") or "user"
            content = d.get("content") or ""
            if isinstance(content, str) and content.strip():
                # 保守截斷，避免 prompt 爆長
                if len(content) > 1500:
                    content = content[:1500] + "\n…(截斷)"
                out.append({"role": role, "content": content})
        return out
    except Exception:
        return []


# ===== R2 archive =====

def _r2_key_ext(prefix: str, *, guild_id: int | None, channel_id: int | None, suffix: str, ext: str = "txt") -> str:
    now = _dt.datetime.utcnow()
    y = now.strftime("%Y")
    m = now.strftime("%m")
    d = now.strftime("%d")
    ts = now.strftime("%Y%m%d-%H%M%S")
    g = str(guild_id or 0)
    c = str(channel_id or 0)
    clean_ext = (ext or "txt").lstrip(".")
    return f"{prefix}/{g}/{c}/{y}/{m}/{d}/{ts}-{suffix}.{clean_ext}"


def archive_text_to_r2(
    text: str,
    *,
    guild_id: int | None,
    channel_id: int | None,
    prefix: str = "ai",
    filename_tag: str = "reply",
) -> Optional[str]:
    """Upload plain text to R2 and return a public or presigned URL if enabled."""
    if not is_r2_enabled() or not text:
        return None
    try:
        key = _r2_key_ext(prefix, guild_id=guild_id, channel_id=channel_id, suffix=filename_tag, ext="txt")
        ok = upload_bytes(key, text.encode("utf-8"), content_type="text/plain; charset=utf-8")
        if not ok:
            return None
        if R2_PUBLIC_BASE:
            return f"{str(R2_PUBLIC_BASE).rstrip('/')}/{key}"
        url = generate_presigned_get(key, expires_in=3600)
        return url
    except Exception:
        return None


def archive_json_to_r2(
    obj: Any,
    *,
    guild_id: int | None,
    channel_id: int | None,
    prefix: str = "ai",
    filename_tag: str = "tool_run",
    pretty: bool = True,
) -> Optional[str]:
    """Upload JSON (obj) to R2 and return a public or presigned URL if enabled.

    - Serializes with ensure_ascii=False. If pretty=True, uses indent=2.
    - Stored with .json content type application/json; charset=utf-8.
    """
    if not is_r2_enabled() or obj is None:
        return None
    try:
        key = _r2_key_ext(prefix, guild_id=guild_id, channel_id=channel_id, suffix=filename_tag, ext="json")
        try:
            body = json.dumps(obj, ensure_ascii=False, indent=(2 if pretty else None))
        except Exception:
            body = str(obj)
        ok = upload_bytes(key, body.encode("utf-8"), content_type="application/json; charset=utf-8")
        if not ok:
            return None
        if R2_PUBLIC_BASE:
            return f"{str(R2_PUBLIC_BASE).rstrip('/')}/{key}"
        url = generate_presigned_get(key, expires_in=3600)
        return url
    except Exception:
        return None


# ===== Tool run share =====

def save_tool_run(
    *,
    kind: str,
    title: Optional[str] = None,
    description: Optional[str] = None,
    data: Dict[str, Any] | None = None,
    guild_id: int | None = None,
    channel_id: int | None = None,
    message_id: int | None = None,
    user_id: int | None = None,
    username: Optional[str] = None,
    schema_version: str | int | None = "1",
    question: Optional[str] = None,
) -> Optional[str]:
    """Persist a tool execution result and return its id as string (for share URL).

    Stored in collection ai_tool_runs with a compact index set.
    """
    if not is_mongo_enabled():
        return None
    try:
        col = _ai_tool_runs_col()
        doc = {
            "kind": (kind or "tool").strip(),
            "title": (title or "").strip() or None,
            "description": (description or "").strip() or None,
            "data": data or {},
            "guild_id": int(guild_id) if guild_id else None,
            "channel_id": int(channel_id) if channel_id else None,
            "message_id": int(message_id) if message_id else None,
            "user_id": int(user_id) if user_id else None,
            "username": username,
            "created_at": _dt.datetime.utcnow(),
        }
        # Optional normalized fields for downstream rendering/search
        try:
            if schema_version is not None:
                doc["schema_version"] = str(schema_version)
        except Exception:
            pass
        try:
            if question:
                doc["question"] = str(question).strip() or None
            elif isinstance(doc["data"], dict) and doc["data"].get("question"):
                q = str(doc["data"].get("question") or "").strip()
                if q:
                    doc["question"] = q
        except Exception:
            pass
        res = col.insert_one(doc)
        return str(res.inserted_id)
    except Exception:
        return None


def get_tool_run(run_id: str) -> Optional[Dict[str, Any]]:  # pragma: no cover
    if not is_mongo_enabled() or not run_id:
        return None
    try:
        from bson import ObjectId  # type: ignore
    except Exception:
        return None
    try:
        col = _ai_tool_runs_col()
        doc = col.find_one({"_id": ObjectId(str(run_id))})
        if not doc:
            return None
        # normalize _id to string for templates/api
        doc["id"] = str(doc.pop("_id"))
        return doc
    except Exception:
        return None


def build_dashboard_base_url() -> str:
    """Best-effort base URL used by the bot to generate share links.

    Checks several env vars, falling back to the primary dashboard domain.
    """
    return (
        os.environ.get('PUBLIC_BASE_URL')
        or os.environ.get('DASHBOARD_BASE_URL')
        or os.environ.get('WEB_BASE_URL')
        or os.environ.get('SITE_URL')
        or os.environ.get('BASE_URL')
        or 'https://dashboard.coffeeshoptw.com/'
    ).rstrip('/') + '/'


def build_tool_share_url(run_id: str) -> str:
    base = build_dashboard_base_url()
    return urljoin(base, f"ai/discord/{run_id}")


__all__ = [
    "is_mongo_enabled",
    "is_r2_enabled",
    "save_ai_message",
    "get_recent_history_as_chat",
    "archive_text_to_r2",
    "archive_json_to_r2",
    "save_tool_run",
    "get_tool_run",
    "build_tool_share_url",
]
