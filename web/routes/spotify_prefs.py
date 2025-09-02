import logging
from datetime import datetime
from flask import Blueprint, jsonify, request, session
from web.decorators import login_required

bp = Blueprint('spotify_prefs', __name__, url_prefix='/api/spotify')
logger = logging.getLogger('web_app')

# Mongo helpers (lazy import to avoid startup issues)

def _col():
    try:
        from Userfile.mongodb.db_mongo import get_note_db
        return get_note_db()['spotify_prefs']
    except Exception as e:
        logger.error(f"Spotify Prefs Mongo 取得失敗: {e}")
        return None

def _links_col():
    try:
        from Userfile.mongodb.db_mongo import get_note_db
        return get_note_db()['spotify_links']
    except Exception:
        return None

DEFAULT_PREFS = {
    'show_in_site': True,
    'allow_sp_now_share': True,
    'mask_song_title': False,
    'share_recent': True,
    'party_allow_join': True,
    'party_allow_follow_playback': True,
    'party_allow_control': False,
    'party_max_members': 10,
    'party_auto_end': True,
    'rate_limit': 3,
    'block_dm_requests': False,
    'custom_status_template': '',
    'commands': {},
    'party_blacklist': []
}


def _get_uid():
    return session.get('user_id') or session.get('account')


def _merge_prefs(doc):
    prefs = dict(DEFAULT_PREFS)
    if not doc:
        return prefs
    for k, v in doc.items():
        if k in prefs:
            prefs[k] = v
    # 清理型別
    prefs['party_max_members'] = max(2, min(50, int(prefs.get('party_max_members') or 10)))
    prefs['rate_limit'] = max(1, min(30, int(prefs.get('rate_limit') or 3)))
    if not isinstance(prefs.get('commands'), dict):
        prefs['commands'] = {}
    if not isinstance(prefs.get('party_blacklist'), list):
        prefs['party_blacklist'] = []
    return prefs


@bp.route('/prefs')
@login_required
def get_prefs():
    uid = _get_uid()
    if not uid:
        return jsonify({'error': 'NOT_LOGIN'}), 401
    col = _col()
    doc = col.find_one({'user_id': uid}) if col is not None else None
    prefs = _merge_prefs(doc.get('prefs') if doc else {})
    updated_at = doc.get('updated_at') if doc else None
    return jsonify({'prefs': prefs, 'updated_at': updated_at})


@bp.route('/prefs/save', methods=['POST'])
@login_required
def save_prefs():
    uid = _get_uid()
    if not uid:
        return jsonify({'error': 'NOT_LOGIN'}), 401
    col = _col()
    if col is None:
        return jsonify({'error': 'DB_UNAVAILABLE'}), 503
    data = request.get_json(force=True, silent=True) or {}
    prefs_in = data.get('prefs') or {}
    merged = _merge_prefs(prefs_in)
    now = datetime.utcnow().isoformat()
    prev_doc = col.find_one({'user_id': uid}) if col is not None else None
    prev_prefs = _merge_prefs(prev_doc.get('prefs') if prev_doc else {}) if prev_doc else None
    col.update_one({'user_id': uid}, {'$set': {'user_id': uid, 'prefs': merged, 'updated_at': now}}, upsert=True)
    # 發送變更通知（僅在有差異且允許時）
    try:
        from web.db_mongo import get_user_by_account, get_user_by_discord_id
        udoc = get_user_by_account(uid) or (session.get('discord_id') and get_user_by_discord_id(session.get('discord_id'))) or {}
        prefs_settings = (udoc.get('notifications') or {})
        allow = True
        if not getattr(__import__('config').Config, 'ALWAYS_DM_IGNORE_PREFS', False):
            if not prefs_settings.get('dm_enabled', True):
                allow = False
            if not prefs_settings.get('spotify_alerts', True):
                allow = False
        if allow and prev_prefs:
            diffs = []
            for k, v in merged.items():
                if k in ('party_blacklist','commands','custom_status_template'):  # 節制長字串或複雜結構
                    continue
                old_v = prev_prefs.get(k)
                if old_v != v:
                    diffs.append(f"{k}: {old_v} -> {v}")
                if len(diffs) >= 8:
                    diffs.append('...')
                    break
            if diffs:
                msg = "Spotify 偏好已更新:\n" + '\n'.join(diffs)
                discord_id = (udoc.get('discord') or {}).get('id') or session.get('discord_id')
                if discord_id:
                    try:
                        from web.routes.settings_advanced import enqueue_notify
                        enqueue_notify(str(discord_id), msg, category='spotify', test=False)
                    except Exception:
                        pass
    except Exception:
        pass
    return jsonify({'ok': True, 'updated_at': now})


@bp.route('/prefs/commands/enabled')
@login_required
def list_enabled_commands():
    uid = _get_uid()
    if not uid:
        return jsonify({'error': 'NOT_LOGIN'}), 401
    col = _col()
    doc = col.find_one({'user_id': uid}) if col is not None else None
    prefs = _merge_prefs(doc.get('prefs') if doc else {})
    enabled = [name for name, on in prefs['commands'].items() if on not in (False, 0, '0')]
    return jsonify({'enabled': enabled})


# 簡單提供給 bot (若未來需要在 bot 啟動時查詢)
@bp.route('/prefs/raw')
@login_required
def raw_prefs():
    uid = _get_uid()
    col = _col()
    doc = col.find_one({'user_id': uid}) if (uid and col is not None) else None
    return jsonify(doc or {})
