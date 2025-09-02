from __future__ import annotations
from flask import Blueprint, render_template, request, jsonify, session
import logging
import json
from web.decorators import login_required, admin_required

# 可根據需要切換：使用 Mongo 快取或檔案儲存
try:
    from web.db_mongo import get_note_db
except Exception:  # 降級：用簡單記憶體暫存
    get_note_db = None  # type: ignore
    _MEM_KV: dict[str, dict] = {}

bp = Blueprint('ai_settings', __name__, url_prefix='/ai')

# ---- 基礎資料模型 ----
DEFAULT_AI_SETTINGS = {
    "enabled": True,
    "cf_model": None,  # 以 Bot 端預設為主，這裡可覆寫
    "fallback_models": [],
    "mongo_history": True,
    "r2_archive": True,
    "max_tokens": 800,
    "temperature": 0.6,
}

# 使用者偏好（每個使用者）
DEFAULT_USER_PREFS = {
    "system_prompt": "你是『聊天咖啡廳』的 Discord 助理，請用繁體中文、簡潔直接地回答。",
    "style": "concise",  # concise|friendly|formal
    "auto_thread": True,
    "reply_mode": "reply",  # reply|followup
}

def _sanitize_ai_settings(data: dict | None) -> dict:
    """Validate and normalize incoming AI settings payload.

    - Only allow known keys
    - Clamp numeric ranges
    - Ensure types are correct
    """
    payload = dict(data or {})
    out = dict(DEFAULT_AI_SETTINGS)
    # enabled
    if isinstance(payload.get("enabled"), bool):
        out["enabled"] = payload["enabled"]
    # cf_model
    cm = payload.get("cf_model")
    if cm is None or isinstance(cm, str):
        out["cf_model"] = (cm or None)
    # fallback_models
    fbs = payload.get("fallback_models")
    if isinstance(fbs, list):
        out["fallback_models"] = [str(x).strip() for x in fbs if str(x).strip()]
    # toggles
    for k in ("mongo_history", "r2_archive"):
        if isinstance(payload.get(k), bool):
            out[k] = payload[k]
    # temperature (0~2)
    try:
        t = float(payload.get("temperature", out["temperature"]))
        if t < 0:
            t = 0.0
        if t > 2:
            t = 2.0
        out["temperature"] = t
    except Exception as e:
        logging.debug(f"[AI.settings] invalid temperature: {e}")
    # max_tokens (positive int, soft cap 32768)
    try:
        mt = int(payload.get("max_tokens", out["max_tokens"]))
        if mt < 1:
            mt = 1
        if mt > 32768:
            mt = 32768
        out["max_tokens"] = mt
    except Exception as e:
        logging.debug(f"[AI.settings] invalid max_tokens: {e}")
    return out


def _sanitize_user_prefs(data: dict | None) -> dict:
    payload = dict(data or {})
    out = dict(DEFAULT_USER_PREFS)
    # system_prompt (limit length)
    sp = payload.get("system_prompt")
    if isinstance(sp, str):
        sp = sp.strip()
        if len(sp) > 2000:
            sp = sp[:2000]
        out["system_prompt"] = sp
    # style
    style = str(payload.get("style", out["style"]))
    if style in {"concise", "friendly", "formal"}:
        out["style"] = style
    # auto_thread
    if isinstance(payload.get("auto_thread"), bool):
        out["auto_thread"] = payload["auto_thread"]
    # reply_mode
    rm = str(payload.get("reply_mode", out["reply_mode"]))
    if rm in {"reply", "followup"}:
        out["reply_mode"] = rm
    return out

def _get_kv():
    if get_note_db:
        try:
            return get_note_db()["kv_store"]
        except Exception:
            pass
    return None


def _kv_get(key: str):
    col = _get_kv()
    if col is not None:
        doc = col.find_one({"_id": key}) or {}
        return doc.get("val")
    # memory fallback
    return _MEM_KV.get(key)


def _kv_set(key: str, val):
    col = _get_kv()
    if col is not None:
        col.update_one({"_id": key}, {"$set": {"val": val}}, upsert=True)
        return True
    _MEM_KV[key] = val
    return True


# ---- 頁面 ----
@bp.route('/settings')
@login_required
def ai_settings_page():
    return render_template('ai/AI_settings.html')


# ---- API：全域 AI 設定 ----
@bp.route('/api/settings', methods=['GET'])
@admin_required
def get_ai_settings():
    raw = _kv_get('ai_settings') or {}
    merged = {**DEFAULT_AI_SETTINGS, **(raw or {})}
    return jsonify(merged)


@bp.route('/api/settings', methods=['POST'])
@admin_required
def update_ai_settings():
    data = request.json or {}
    sanitized = _sanitize_ai_settings(data)
    _kv_set('ai_settings', sanitized)
    return jsonify({"ok": True, "saved": sanitized})


# ---- API：使用者偏好 ----
@bp.route('/api/prefs', methods=['GET'])
@login_required
def get_user_prefs():
    uid = str(session.get('user_id') or session.get('discord_id') or 'guest')
    raw = _kv_get(f'ai_prefs:{uid}') or {}
    merged = {**DEFAULT_USER_PREFS, **(raw or {})}
    return jsonify(merged)


@bp.route('/api/prefs', methods=['POST'])
@login_required
def update_user_prefs():
    uid = str(session.get('user_id') or session.get('discord_id') or 'guest')
    data = request.json or {}
    sanitized = _sanitize_user_prefs(data)
    _kv_set(f'ai_prefs:{uid}', sanitized)
    return jsonify({"ok": True, "saved": sanitized})


# ---- AI 工具結果（可供 Discord 內嵌的簡潔頁） ----
@bp.route('/discord/<run_id>')
def ai_discord_share(run_id: str):
    """Render a single tool run for Discord embed.

    - Public, read-only; only shows minimal info and a JSON block.
    - If query includes format=json, returns raw JSON.
    - format=markdown|md 以 Markdown 文字回傳（便於複製貼上）
    - format=text 純文字回傳
    """
    try:
        from bot.ai.ai_persistence import get_tool_run  # type: ignore
    except Exception:
        get_tool_run = None  # type: ignore

    doc = None
    if get_tool_run is not None:
        try:
            doc = get_tool_run(run_id)
        except Exception:
            doc = None

    # Fallback: if this is a web_search with empty mapping data, try to populate results now
    try:
        if doc and isinstance(doc, dict) and str(doc.get('kind') or '').lower() == 'web_search':
            data = doc.get('data')
            if isinstance(data, dict):
                lst = data.get('results') or data.get('sources') or data.get('citations') or data.get('items') or []
                def _has_entry(x):
                    if isinstance(x, dict):
                        t = (x.get('title') or '').strip()
                        u = (x.get('url') or '').strip()
                        return bool(t or u)
                    return isinstance(x, str) and bool(x.strip())
                need_fallback = (not isinstance(lst, list)) or (not any(_has_entry(it) for it in lst))
                if need_fallback:
                    try:
                        from bot.ai.knowledge_base import web_search as _kb_search  # type: ignore
                        q = (data.get('question') or doc.get('title') or '').strip()
                        if q:
                            # Strip common prefixes
                            for pref in ('網路搜尋：', '網路查證：', 'WEB_SEARCH', 'web_search', '搜尋：', 'Search:', 'Search '):
                                if q.startswith(pref):
                                    q = q[len(pref):].strip()
                                    break
                            res = _kb_search(q, limit=6)
                            if isinstance(res, list) and res:
                                data['results'] = res
                    except Exception:
                        pass
    except Exception:
        pass

    fmt = (request.args.get('format') or '').lower()
    if fmt == 'json':
        # Optional: download as attachment
        download = (request.args.get('download') or '').lower() in {'1','true','yes'}
        full = (request.args.get('full') or '').lower() in {'1','true','yes'}
        if download:
            from flask import Response
            payload = (doc if full else (doc.get('data') if (doc and 'data' in doc) else doc)) or {"ok": False, "error": "not_found"}
            try:
                body = json.dumps(payload, ensure_ascii=False, indent=2)
            except Exception:
                body = str(payload)
            fname = f"ai_tool_run_{run_id}{'_full' if full else ''}.json"
            resp = Response(body, mimetype='application/json; charset=utf-8')
            resp.headers['Content-Disposition'] = f'attachment; filename="{fname}"'
            resp.headers['X-Content-Type-Options'] = 'nosniff'
            return resp
        return jsonify(doc or {"ok": False, "error": "not_found"})

    # Helper: render brief text/markdown for common kinds
    def _render_human_markdown(d: dict) -> str:
        if not d:
            return "(not_found)"
        data = d.get('data') or {}
        kind = (d.get('kind') or '').lower()
        title = (d.get('title') or 'AI 工具結果').strip()
        desc = (d.get('description') or '').strip()
        lines: list[str] = []
        if title:
            lines.append(f"# {title}")
        if desc:
            lines.append(desc)
        # 1) 多來源回答
        if isinstance(data, dict) and (data.get('answer') or kind in {'web_answer_multi','web_multi'}):
            q = (data.get('question') or '').strip()
            if q:
                lines.append(f"> 問題：{q}")
            ans = (data.get('answer') or '').strip()
            if ans:
                lines.append("")
                lines.append(ans)
            cites = data.get('citations') or []
            if isinstance(cites, list) and cites:
                lines.append("")
                lines.append("## 參考來源")
                for i, c in enumerate(cites, 1):
                    ct = (c.get('title') if isinstance(c, dict) else None) or '來源'
                    cu = (c.get('url') if isinstance(c, dict) else None) or ''
                    if cu:
                        lines.append(f"- [{ct}]({cu})")
                    else:
                        lines.append(f"- {ct}")
            return "\n".join(lines).strip()
        # 2) 單頁擷取
        if isinstance(data, dict) and (data.get('url') or data.get('text')):
            url = (data.get('url') or '').strip()
            page_title = (data.get('title') or url or '').strip()
            if page_title:
                lines.append(f"## {page_title}")
            if url:
                lines.append(f"🔗 {url}")
            txt = (data.get('text') or '').strip()
            if txt:
                lines.append("")
                lines.append(txt[:1600] + ('…' if len(txt) > 1600 else ''))
            return "\n".join(lines).strip()
        # 3) 搜尋清單
        if isinstance(d.get('data'), list):
            lines.append("## 搜尋結果")
            for it in d['data'][:10]:
                if isinstance(it, dict):
                    t = (it.get('title') or it.get('url') or str(it)).strip()
                    u = (it.get('url') or '').strip()
                    if u:
                        lines.append(f"- [{t}]({u})")
                    else:
                        lines.append(f"- {t}")
                else:
                    lines.append(f"- {str(it)}")
            return "\n".join(lines).strip()
        # 3.1) web_search with mapping data
        if kind == 'web_search' and isinstance(data, dict):
            lst = data.get('results') or data.get('sources') or data.get('citations') or data.get('items') or []
            q = (data.get('question') or d.get('question') or '').strip() if isinstance(d, dict) else ''
            if q:
                lines.append(f"> 問題：{q}")
            lines.append("## 搜尋結果")
            if isinstance(lst, list) and lst:
                for it in lst[:10]:
                    if isinstance(it, dict):
                        t = (it.get('title') or it.get('url') or '').strip()
                        u = (it.get('url') or '').strip()
                        if u:
                            lines.append(f"- [{t or u}]({u})")
                        elif t:
                            lines.append(f"- {t}")
                    elif isinstance(it, str):
                        if it.startswith('http://') or it.startswith('https://'):
                            lines.append(f"- {it}")
                        else:
                            lines.append(f"- {it}")
            else:
                lines.append("(此搜尋目前沒有可用連結)")
            return "\n".join(lines).strip()
        # 4) web_answer (single page)
        if kind == 'web_answer' and isinstance(data, dict):
            q = (data.get('question') or '').strip()
            if q:
                lines.append(f"> 問題：{q}")
            summ = (data.get('summary') or '').strip()
            if summ:
                lines.append("")
                lines.append(summ)
            page = data.get('page') or {}
            if isinstance(page, dict):
                u = (page.get('url') or '').strip()
                t = (page.get('title') or u).strip()
                if u or t:
                    lines.append("")
                    lines.append(f"來源：[{t}]({u})" if u else f"來源：{t}")
            return "\n".join(lines).strip()
        # 5) get_server_insights (compact)
        if kind == 'get_server_insights' and isinstance(data, dict):
            s = data.get('data') or data
            lines.append("## 伺服器摘要")
            sv = s.get('server') or {}
            if isinstance(sv, dict):
                name = sv.get('name') or ''
                mid = sv.get('id') or ''
                mc = sv.get('member_count') or ''
                lines.append(f"- 名稱：{name}")
                lines.append(f"- ID：{mid}")
                lines.append(f"- 成員：{mc}")
            if s.get('updated_at'):
                lines.append(f"- 更新時間：{s.get('updated_at')}")
            return "\n".join(lines).strip()
        # 6) MCP family
        if kind.startswith('mcp_'):
            if isinstance(data, dict) and data.get('path') and data.get('content'):
                lines.append(f"## 檔案：{data.get('path')}")
                content = str(data.get('content') or '')
                lines.append("")
                lines.append(content[:4000] + ('…' if len(content) > 4000 else ''))
                return "\n".join(lines).strip()
            try:
                return json.dumps(data, ensure_ascii=False, indent=2)
            except Exception:
                return str(data)
        # 7) bot_action
        if kind == 'bot_action' and isinstance(data, dict):
            msg = (data.get('message') or 'bot_action').strip()
            lines.append(f"## 動作\n{msg}")
            if isinstance(data.get('data'), dict):
                lines.append("")
                lines.append("### 資料")
                for k, v in data['data'].items():
                    vv = v if isinstance(v, (str, int, float)) else json.dumps(v, ensure_ascii=False)
                    lines.append(f"- {k}：{vv}")
            return "\n".join(lines).strip()
        # 4) 其他：回傳 JSON 摘要
        try:
            return json.dumps(data if data is not None else d, ensure_ascii=False, indent=2)
        except Exception:
            return str(data if data is not None else d)

    if fmt in {"markdown", "md", "text"}:
        from flask import Response
        md = _render_human_markdown(doc or {})
        mime = 'text/markdown; charset=utf-8' if fmt in {"markdown", "md"} else 'text/plain; charset=utf-8'
        return Response(md, mimetype=mime)

    # 預先產生可顯示的漂亮 JSON 文本，避免模板層參數不支援
    pretty_json: str | None = None
    try:
        if doc and isinstance(doc.get('data'), (dict, list)):
            pretty_json = json.dumps(doc['data'], ensure_ascii=False, indent=2)
        elif doc and doc.get('data') is not None:
            pretty_json = str(doc.get('data'))
    except Exception:
        pretty_json = None

    # Compute Discord jump URL if possible
    discord_jump_url = None
    try:
        if doc and doc.get('guild_id') and doc.get('channel_id') and doc.get('message_id'):
            discord_jump_url = f"https://discord.com/channels/{doc.get('guild_id')}/{doc.get('channel_id')}/{doc.get('message_id')}"
    except Exception:
        discord_jump_url = None

    return render_template('ai/AI_Discord.html', tool_run=doc, pretty_json=pretty_json, discord_jump_url=discord_jump_url)


@bp.route('/discord/<run_id>/export', methods=['POST', 'GET'])
def ai_discord_export_json(run_id: str):
    """Export a tool run's JSON to R2 and return the URL.

    - If R2 is disabled/unavailable, returns 400 with error json.
    - By default uploads only the `data` field; add `?full=1` or body {full:true} to upload the full doc.
    - Response: { ok: true, url: "..." }
    """
    try:
        from bot.ai.ai_persistence import get_tool_run, archive_json_to_r2, is_r2_enabled  # type: ignore
    except Exception:
        get_tool_run = None  # type: ignore
        archive_json_to_r2 = None  # type: ignore
        is_r2_enabled = lambda: False  # type: ignore

    if not is_r2_enabled():
        return jsonify({"ok": False, "error": "r2_disabled"}), 400

    doc = None
    if get_tool_run is not None:
        try:
            doc = get_tool_run(run_id)
        except Exception:
            doc = None
    if not doc:
        return jsonify({"ok": False, "error": "not_found"}), 404

    # Parse flags
    full_flag = False
    if request.method == 'GET':
        full_flag = (request.args.get('full') or '').lower() in {'1','true','yes'}
    else:
        body = request.json or {}
        full_flag = bool(body.get('full'))

    payload = doc if full_flag else (doc.get('data') if 'data' in doc else doc)

    guild_id = doc.get('guild_id') if isinstance(doc.get('guild_id'), int) else None
    channel_id = doc.get('channel_id') if isinstance(doc.get('channel_id'), int) else None

    url = None
    if archive_json_to_r2 is not None:
        try:
            url = archive_json_to_r2(
                payload,
                guild_id=guild_id,
                channel_id=channel_id,
                prefix="ai",
                filename_tag=("tool_run_full" if full_flag else "tool_run"),
                pretty=True,
            )
        except Exception:
            url = None

    if not url:
        return jsonify({"ok": False, "error": "upload_failed"}), 500
    return jsonify({"ok": True, "url": url})
