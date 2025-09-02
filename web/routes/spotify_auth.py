import os, time, logging, base64
from datetime import datetime, timedelta
from urllib.parse import urlencode
import requests
from flask import Blueprint, session, redirect, request, jsonify, render_template, Response
from flask import stream_with_context
import json
from config import Config
from datetime import datetime as _dt

def _user_notify_allowed(user_doc: dict) -> bool:
    try:
        prefs = (user_doc or {}).get('notifications') or {}
        if getattr(Config, 'ALWAYS_DM_IGNORE_PREFS', False):
            return True
        if not prefs.get('dm_enabled', True):
            return False
        return prefs.get('spotify_alerts', True)
    except Exception:
        return True

def _enqueue_spotify_dm(discord_id: str, message: str):
    if not discord_id:
        return
    try:
        from web.routes.settings_advanced import enqueue_notify
        enqueue_notify(str(discord_id), message, category='spotify', test=False)
    except Exception:
        pass

def _get_user_doc_for(uid: str):
    try:
        from web.db_mongo import get_user_by_account, get_user_by_discord_id
        doc = get_user_by_account(uid)
        if not doc and session.get('discord_id'):
            doc = get_user_by_discord_id(session.get('discord_id'))
        return doc or {}
    except Exception:
        return {}

bp = Blueprint('spotify_auth', __name__, url_prefix='/spotify')
logger = logging.getLogger('web_app')

SPOTIFY_AUTH_BASE = 'https://accounts.spotify.com/authorize'
SPOTIFY_TOKEN_URL = 'https://accounts.spotify.com/api/token'
SPOTIFY_API_BASE = 'https://api.spotify.com/v1'

# 預設 scopes（當未在 Config 中顯式設定時使用）。
# 為了支援播放狀態與控制，加入：
# - user-read-playback-state（讀取目前播放狀態與裝置）
# - user-read-currently-playing（讀取目前播放曲目）
# - user-modify-playback-state（播放/暫停/跳轉/裝置轉移等）
BASIC_SCOPES_FALLBACK = 'user-read-email user-read-private playlist-read-private playlist-read-collaborative user-library-read user-follow-read user-read-recently-played user-read-playback-state user-read-currently-playing user-modify-playback-state'

# Mongo helper
def _links_col():
    from Userfile.mongodb.db_mongo import get_note_db
    return get_note_db()['spotify_links']

def _now_iso():
    return datetime.utcnow().isoformat()

def _cfg():
    return Config()

# ============ User preferences storage (Mongo) for panel order ============
def _prefs_col():
    try:
        from Userfile.mongodb.db_mongo import get_note_db
        return get_note_db()['user_prefs']
    except Exception:
        return None

def _save_panel_order(uid: str, order: list, mode: str):
    col = _prefs_col()
    if not col or not uid:
        return False
    try:
        col.update_one(
            {'user_id': uid},
            {'$set': {f'spotify_panel.order.{mode}': order, 'updated_at': _now_iso()}, '$setOnInsert': {'created_at': _now_iso()}},
            upsert=True
        )
        return True
    except Exception:
        return False

def _get_panel_order(uid: str, mode: str):
    col = _prefs_col()
    if not col or not uid:
        return []
    try:
        doc = col.find_one({'user_id': uid}, {'spotify_panel': 1}) or {}
        return (((doc.get('spotify_panel') or {}).get('order') or {}).get(mode)) or []
    except Exception:
        return []

# ============ Volume preference storage ============
def _save_volume_pref(uid: str, vol: int):
    col = _prefs_col()
    if not col or not uid:
        return False
    try:
        vol = int(max(0, min(100, int(vol))))
        col.update_one(
            {'user_id': uid},
            {'$set': {'spotify_panel.volume_percent': vol, 'updated_at': _now_iso()}, '$setOnInsert': {'created_at': _now_iso()}},
            upsert=True
        )
        return True
    except Exception:
        return False

def _get_volume_pref(uid: str):
    col = _prefs_col()
    if not col or not uid:
        return None
    try:
        doc = col.find_one({'user_id': uid}, {'spotify_panel': 1}) or {}
        vol = ((doc.get('spotify_panel') or {}).get('volume_percent'))
        try:
            if vol is None:
                return None
            return int(max(0, min(100, int(vol))))
        except Exception:
            return None
    except Exception:
        return None

def _build_auth_url(state: str):
    cfg = _cfg()
    scopes = getattr(cfg, 'SPOTIFY_SCOPES', BASIC_SCOPES_FALLBACK)
    params = {
        'client_id': cfg.SPOTIFY_CLIENT_ID,
        'response_type': 'code',
        'redirect_uri': cfg.SPOTIFY_REDIRECT_URI,
        'scope': scopes,
        'state': state,
        'show_dialog': 'false'
    }
    return f"{SPOTIFY_AUTH_BASE}?{urlencode(params)}"

def _exchange_code(code: str, redirect_uri: str):
    cfg = _cfg()
    auth_header = base64.b64encode(f"{cfg.SPOTIFY_CLIENT_ID}:{cfg.SPOTIFY_CLIENT_SECRET}".encode()).decode()
    headers = {'Authorization': f'Basic {auth_header}', 'Content-Type': 'application/x-www-form-urlencoded'}
    data = {
        'grant_type': 'authorization_code',
        'code': code,
        'redirect_uri': redirect_uri
    }
    r = requests.post(SPOTIFY_TOKEN_URL, data=data, headers=headers, timeout=20)
    if r.status_code >= 400:
        raise RuntimeError(f"Token exchange failed: {r.status_code} {r.text[:200]}")
    return r.json()

def _refresh(refresh_token: str):
    cfg = _cfg()
    auth_header = base64.b64encode(f"{cfg.SPOTIFY_CLIENT_ID}:{cfg.SPOTIFY_CLIENT_SECRET}".encode()).decode()
    headers = {'Authorization': f'Basic {auth_header}', 'Content-Type': 'application/x-www-form-urlencoded'}
    data = {'grant_type': 'refresh_token', 'refresh_token': refresh_token}
    r = requests.post(SPOTIFY_TOKEN_URL, data=data, headers=headers, timeout=20)
    if r.status_code >= 400:
        raise RuntimeError(f"Refresh failed: {r.status_code} {r.text[:200]}")
    return r.json()

def _api_get(path: str, token: str, params=None):
    r = requests.get(
        f"{SPOTIFY_API_BASE}{path}",
        headers={'Authorization': f'Bearer {token}'},
        params=params or {},
        timeout=15
    )
    if r.status_code == 401:
        raise PermissionError('TOKEN_EXPIRED')
    if r.status_code == 204:
        return {}
    if r.status_code >= 400:
        raise RuntimeError(f"API {r.status_code}: {r.text[:150]}")
    try:
        if not r.content or not r.content.strip():
            return {}
        return r.json()
    except Exception:
        return {}

def _api_send(method: str, path: str, token: str, json_body=None, params=None):
    r = requests.request(
        method,
        f"{SPOTIFY_API_BASE}{path}",
        headers={'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'},
        json=json_body,
        params=params or {},
        timeout=15
    )
    if r.status_code == 204:
        return {'ok': True}
    if r.status_code == 401:
        raise PermissionError('TOKEN_EXPIRED')
    if r.status_code >= 400:
        raise RuntimeError(f"API {r.status_code}: {r.text[:160]}")
    try:
        return r.json()
    except Exception:
        return {'ok': True}


def _ensure_token(doc):
    if not doc:
        return None
    exp_at = doc.get('token_expires_at')
    if exp_at:
        try:
            exp_dt = datetime.fromisoformat(exp_at)
            if exp_dt <= datetime.utcnow() + timedelta(seconds=30) and doc.get('refresh_token'):
                # refresh
                try:
                    ref_json = _refresh(doc['refresh_token'])
                    access_token = ref_json.get('access_token')
                    expires_in = ref_json.get('expires_in', 3600)
                    new_exp = (datetime.utcnow() + timedelta(seconds=expires_in)).isoformat()
                    _links_col().update_one({'user_id': doc['user_id']}, {'$set': {'access_token': access_token, 'token_expires_at': new_exp, 'updated_at': _now_iso()}})
                    doc['access_token'] = access_token
                    doc['token_expires_at'] = new_exp
                except Exception as e:
                    logger.error(f"Refresh token 失敗: {e}")
        except Exception:
            pass
    return doc


def _map_player_error(msg: str):
    """將 Spotify 播放控制錯誤訊息字串映射為統一錯誤碼與提示。"""
    low = (msg or '').lower()
    if 'no active device' in low:
        return 'NO_ACTIVE_DEVICE', '找不到作用中的播放裝置，請在官方 App 播放一首歌或使用裝置列表轉移播放。'
    if 'premium' in low and 'required' in low:
        return 'PREMIUM_REQUIRED', '此操作需要 Spotify Premium 方案。'
    if 'insufficient client scope' in low or 'scope' in low:
        return 'MISSING_SCOPE', '授權 scope 不足，請在設定頁解除連結後重新授權並勾選所有播放相關權限。'
    if 'restriction' in low:
        return 'RESTRICTED', 'Spotify 限制此曲目或操作（可能因版權 / 裝置限制）。'
    return 'API_ERROR', ''


def _get_logged_in_account():
    return session.get('user_id') or session.get('account')


@bp.after_request
def _no_cache(resp):
    """避免 Cloudflare/瀏覽器快取 /spotify 下的動態 JSON，並標示 Cookie 影響內容。"""
    try:
        resp.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
        resp.headers['Pragma'] = 'no-cache'
        # 以 Cookie 做為變體，避免共用快取
        prev_vary = resp.headers.get('Vary')
        if prev_vary:
            if 'Cookie' not in prev_vary:
                resp.headers['Vary'] = prev_vary + ', Cookie'
        else:
            resp.headers['Vary'] = 'Cookie'
    except Exception:
        pass
    return resp


@bp.route('/status')
def status():
    """狀態端點（支援分享唯讀模式）。
    若帶 ?user= 參數且與目前登入使用者不同，允許以唯讀方式查看該使用者的連結狀態與基本資訊。
    """
    target_user = request.args.get('user')
    viewer_uid = _get_logged_in_account()
    col = _links_col()

    # 分享 / 唯讀模式：當指定 user 且與登入者不同或未登入
    if target_user and (not viewer_uid or target_user != viewer_uid):
        doc = _ensure_token(col.find_one({'user_id': target_user}))
        if not doc:
            return jsonify({'logged_in': True, 'linked': False, 'view_only': True, 'target_user': target_user})
        info = doc.get('cached_user') or {}
        return jsonify({
            'logged_in': True,           # 對前端顯示流程而言視為已可使用（即使未登入）
            'linked': True,
            'display_name': info.get('display_name'),
            'id': info.get('id'),
            'product': info.get('product'),
            'updated_at': doc.get('updated_at'),
            'view_only': True,
            'target_user': target_user
        })

    # 原本擁有者模式
    if not viewer_uid:
        return jsonify({'logged_in': False})
    doc = _ensure_token(col.find_one({'user_id': viewer_uid}))
    if not doc:
        return jsonify({'logged_in': True, 'linked': False})
    info = doc.get('cached_user') or {}
    return jsonify({
        'logged_in': True,
        'linked': True,
        'display_name': info.get('display_name'),
        'id': info.get('id'),
        'product': info.get('product'),
        'updated_at': doc.get('updated_at'),
        'view_only': False,
        'target_user': viewer_uid
    })


@bp.route('/oauth/start')
def oauth_start():
    uid = _get_logged_in_account()
    if not uid:
        return redirect('/auth/login?message=請先登入後再連結 Spotify')
    state = os.urandom(8).hex()
    session['spotify_oauth_state'] = state
    return redirect(_build_auth_url(state))


@bp.route('/callback')
def oauth_callback():
    err = request.args.get('error')
    state = request.args.get('state')
    code = request.args.get('code')
    if err:
        return redirect(f"/settings?error=Spotify 授權失敗: {err}")
    if not code or state != session.get('spotify_oauth_state'):
        return redirect('/settings?error=授權狀態不符或缺少 code')
    uid = _get_logged_in_account()
    if not uid:
        return redirect('/auth/login?error=登入已失效，請重試授權')
    try:
        cfg = _cfg()
        token_json = _exchange_code(code, cfg.SPOTIFY_REDIRECT_URI)
        access_token = token_json.get('access_token')
        refresh_token = token_json.get('refresh_token')
        expires_in = token_json.get('expires_in', 3600)
        granted_scopes = token_json.get('scope')  # 空白分隔字串
        exp_at = (datetime.utcnow() + timedelta(seconds=expires_in)).isoformat()
        # 抓取使用者資訊
        me = _api_get('/me', access_token)
        update = {
            'user_id': uid,
            'discord_id': session.get('discord_id'),
            'access_token': access_token,
            'refresh_token': refresh_token,
            'token_expires_at': exp_at,
            'cached_user': me,
            'product': me.get('product'),
            'scopes': granted_scopes,
            'updated_at': _now_iso()
        }
        col = _links_col()
        if not col.find_one({'user_id': uid}):
            update['created_at'] = _now_iso()
        col.update_one({'user_id': uid}, {'$set': update}, upsert=True)
        # 發送綁定通知
        try:
            udoc = _get_user_doc_for(uid)
            if _user_notify_allowed(udoc):
                discord_id = (udoc.get('discord') or {}).get('id') or session.get('discord_id')
                disp = (update.get('cached_user') or {}).get('display_name') or (update.get('cached_user') or {}).get('id')
                scopes = (update.get('scopes') or '')[:120]
                _enqueue_spotify_dm(discord_id, f"Spotify 已連結成功：{disp}\n授權範圍: {scopes}")
        except Exception:
            pass
        return redirect('/settings?message=Spotify 已成功連結')
    except Exception as e:
        logger.error(f"[SpotifyAuth] 授權流程失敗: {e}")
        return redirect(f"/settings?error=授權失敗: {e}")


@bp.route('/unlink', methods=['POST'])
def unlink():
    uid = _get_logged_in_account()
    if not uid:
        return jsonify({'error': 'NOT_LOGGED_IN'}), 401
    _links_col().delete_one({'user_id': uid})
    # 發送解除通知
    try:
        udoc = _get_user_doc_for(uid)
        if _user_notify_allowed(udoc):
            discord_id = (udoc.get('discord') or {}).get('id') or session.get('discord_id')
            _enqueue_spotify_dm(discord_id, "您已解除 Spotify 連結。若非本人操作請重新授權並檢查帳號安全。")
    except Exception:
        pass
    return jsonify({'ok': True})


# 提供一些基本資料端點（不涉及播放）
@bp.route('/me')
def me():
    """使用者資訊（支援唯讀查看他人）。"""
    target_user = request.args.get('user')
    viewer_uid = _get_logged_in_account()

    # 唯讀模式
    if target_user and (not viewer_uid or target_user != viewer_uid):
        doc = _links_col().find_one({'user_id': target_user})
        if not doc:
            return jsonify({'error': 'NOT_LINKED'}), 404
        doc = _ensure_token(doc)
        try:
            data = _api_get('/me', doc['access_token'])
            # 不更新 cached_user 以避免非本人造成更新時間跳動
            return jsonify(data)
        except PermissionError:
            return jsonify({'error': 'TOKEN_EXPIRED'}), 401
        except Exception as e:
            return jsonify({'error': 'API_ERROR', 'message': str(e)}), 500

    # 擁有者模式
    if not viewer_uid:
        return jsonify({'error': 'NOT_LOGGED_IN'}), 401
    doc = _links_col().find_one({'user_id': viewer_uid})
    if not doc:
        return jsonify({'error': 'NOT_LINKED'}), 404
    doc = _ensure_token(doc)
    try:
        data = _api_get('/me', doc['access_token'])
        _links_col().update_one({'user_id': viewer_uid}, {'$set': {'cached_user': data, 'updated_at': _now_iso()}})
        return jsonify(data)
    except PermissionError:
        return jsonify({'error': 'TOKEN_EXPIRED'}), 401
    except Exception as e:
        return jsonify({'error': 'API_ERROR', 'message': str(e)}), 500


@bp.route('/playlists')
def playlists():
    target_user = request.args.get('user')
    viewer_uid = _get_logged_in_account()
    # 唯讀
    if target_user and (not viewer_uid or target_user != viewer_uid):
        doc = _ensure_token(_links_col().find_one({'user_id': target_user}))
        if not doc:
            return jsonify({'error': 'NOT_LINKED'}), 404
        try:
            data = _api_get('/me/playlists', doc['access_token'], params={'limit': 20})
            return jsonify(data)
        except PermissionError:
            return jsonify({'error': 'TOKEN_EXPIRED'}), 401
        except RuntimeError as e:
            return jsonify({'error': 'API_ERROR', 'message': str(e)}), 400
        except Exception as e:
            return jsonify({'error': 'API_ERROR', 'message': str(e)}), 500
    # 擁有者
    if not viewer_uid:
        return jsonify({'error': 'NOT_LOGGED_IN'}), 401
    doc = _ensure_token(_links_col().find_one({'user_id': viewer_uid}))
    if not doc:
        return jsonify({'error': 'NOT_LINKED'}), 404
    try:
        data = _api_get('/me/playlists', doc['access_token'], params={'limit': 20})
        return jsonify(data)
    except PermissionError:
        return jsonify({'error': 'TOKEN_EXPIRED'}), 401
    except RuntimeError as e:
        return jsonify({'error': 'API_ERROR', 'message': str(e), 'hint': '請嘗試在設定頁解除連結後重新授權，確保勾選播放與清單相關 scopes。'}), 400
    except Exception as e:
        return jsonify({'error': 'API_ERROR', 'message': str(e)}), 500


@bp.route('/library/tracks')
def library_tracks():
    target_user = request.args.get('user')
    viewer_uid = _get_logged_in_account()
    if target_user and (not viewer_uid or target_user != viewer_uid):
        doc = _ensure_token(_links_col().find_one({'user_id': target_user}))
        if not doc:
            return jsonify({'error': 'NOT_LINKED'}), 404
        try:
            data = _api_get('/me/tracks', doc['access_token'], params={'limit': 20})
            return jsonify(data)
        except PermissionError:
            return jsonify({'error': 'TOKEN_EXPIRED'}), 401
        except RuntimeError as e:
            return jsonify({'error': 'API_ERROR', 'message': str(e)}), 400
        except Exception as e:
            return jsonify({'error': 'API_ERROR', 'message': str(e)}), 500
    if not viewer_uid:
        return jsonify({'error': 'NOT_LOGGED_IN'}), 401
    doc = _ensure_token(_links_col().find_one({'user_id': viewer_uid}))
    if not doc:
        return jsonify({'error': 'NOT_LINKED'}), 404
    try:
        data = _api_get('/me/tracks', doc['access_token'], params={'limit': 20})
        return jsonify(data)
    except PermissionError:
        return jsonify({'error': 'TOKEN_EXPIRED'}), 401
    except RuntimeError as e:
        return jsonify({'error': 'API_ERROR', 'message': str(e), 'hint': '可能缺少 user-library-read scope，請重新授權。'}), 400
    except Exception as e:
        return jsonify({'error': 'API_ERROR', 'message': str(e)}), 500


@bp.route('/following/artists')
def following_artists():
    target_user = request.args.get('user')
    viewer_uid = _get_logged_in_account()
    if target_user and (not viewer_uid or target_user != viewer_uid):
        doc = _ensure_token(_links_col().find_one({'user_id': target_user}))
        if not doc:
            return jsonify({'error': 'NOT_LINKED'}), 404
        try:
            data = _api_get('/me/following', doc['access_token'], params={'type': 'artist', 'limit': 20})
            return jsonify(data)
        except PermissionError:
            return jsonify({'error': 'TOKEN_EXPIRED'}), 401
        except RuntimeError as e:
            return jsonify({'error': 'API_ERROR', 'message': str(e)}), 400
        except Exception as e:
            return jsonify({'error': 'API_ERROR', 'message': str(e)}), 500
    if not viewer_uid:
        return jsonify({'error': 'NOT_LOGGED_IN'}), 401
    doc = _ensure_token(_links_col().find_one({'user_id': viewer_uid}))
    if not doc:
        return jsonify({'error': 'NOT_LINKED'}), 404
    try:
        data = _api_get('/me/following', doc['access_token'], params={'type': 'artist', 'limit': 20})
        return jsonify(data)
    except PermissionError:
        return jsonify({'error': 'TOKEN_EXPIRED'}), 401
    except RuntimeError as e:
        return jsonify({'error': 'API_ERROR', 'message': str(e), 'hint': '可能缺少 user-follow-read scope，請重新授權。'}), 400
    except Exception as e:
        return jsonify({'error': 'API_ERROR', 'message': str(e)}), 500

# ====================== 播放控制 / Player 狀態 =========================

def _current_doc():
    uid = _get_logged_in_account()
    if not uid:
        return None, (jsonify({'error': 'NOT_LOGGED_IN'}), 401)
    col = _links_col()
    doc = _ensure_token(col.find_one({'user_id': uid}))
    if not doc:
        return None, (jsonify({'error': 'NOT_LINKED'}), 404)
    return doc, None

@bp.route('/token')
def token_for_sdk():
    """提供 Web Playback SDK 暫時 access_token（不回傳 refresh_token）。"""
    doc, err = _current_doc()
    if err:
        return err
    return jsonify({'access_token': doc.get('access_token'), 'expires_at': doc.get('token_expires_at')})

@bp.route('/player/state')
def player_state():
    target_user = request.args.get('user')
    viewer_uid = _get_logged_in_account()
    if target_user and (not viewer_uid or target_user != viewer_uid):
        doc = _ensure_token(_links_col().find_one({'user_id': target_user}))
        if not doc:
            return jsonify({'error': 'NOT_LINKED'}), 404
        try:
            data = _api_get('/me/player', doc['access_token'])
            return jsonify(data)
        except PermissionError:
            return jsonify({'error': 'TOKEN_EXPIRED'}), 401
        except RuntimeError as e:
            return jsonify({'error': 'API_ERROR', 'message': str(e)}), 400
    doc, err = _current_doc()
    if err: return err
    try:
        data = _api_get('/me/player', doc['access_token'])
        return jsonify(data)
    except PermissionError:
        return jsonify({'error': 'TOKEN_EXPIRED'}), 401
    except RuntimeError as e:
        return jsonify({'error': 'API_ERROR', 'message': str(e)}), 400

@bp.route('/player/state_debug')
def player_state_debug():
    """診斷用：回傳 /me/player 原始狀態碼與前 500 字。生產可移除。"""
    doc, err = _current_doc()
    if err: return err
    import requests
    r = requests.get(f"{SPOTIFY_API_BASE}/me/player", headers={'Authorization': f"Bearer {doc['access_token']}"}, timeout=15)
    return jsonify({
        'status_code': r.status_code,
        'raw': r.text[:500],
        'hint': '204=未播放或無啟用裝置；需要先在 Spotify App 播放一首歌。'
    })

@bp.route('/player/stream')
def player_stream():
    """Server-Sent Events: 近即時推播 /me/player 狀態。
    - 支援唯讀分享：?user=<ownerId>
    - 會自動套用 _ensure_token 以處理 refresh_token。
    - 播放中時約 1 秒推一次；暫停時延長至 3 秒；並每 15 秒送一次 keepalive ping。
    注意：此為長連線，部署環境需允許長時間回應（建議關閉反向代理緩衝）。
    """
    target_user = request.args.get('user')
    viewer_uid = _get_logged_in_account()

    # 判定唯讀分享或擁有者模式
    if target_user and (not viewer_uid or target_user != viewer_uid):
        doc = _ensure_token(_links_col().find_one({'user_id': target_user}))
        if not doc:
            return jsonify({'error': 'NOT_LINKED'}), 404
    else:
        doc, err = _current_doc()
        if err:
            return err

    def _sse_format(data: dict, event: str | None = None):
        try:
            payload = json.dumps(data, ensure_ascii=False)
        except Exception:
            payload = '{}'
        if event:
            return f"event: {event}\ndata: {payload}\n\n"
        return f"data: {payload}\n\n"

    @stream_with_context
    def event_stream():
        last_payload = None
        last_ping = time.time()
        while True:
            try:
                # 每圈先確保 token 新鮮
                _ensure_token(doc)
                data = _api_get('/me/player', doc['access_token'])
            except PermissionError:
                # Token 過期；通知前端並關閉
                yield _sse_format({'error': 'TOKEN_EXPIRED'}, event='error')
                break
            except Exception as e:
                # API 短暫錯誤，回退等待再試
                yield _sse_format({'error': 'API_ERROR', 'message': str(e)[:160]}, event='warn')
                time.sleep(3.0)
                continue

            try:
                cur = data or {}
                ser = json.dumps(cur, ensure_ascii=False)
                if ser != last_payload:
                    last_payload = ser
                    yield f"data: {ser}\n\n"
            except Exception:
                pass

            # keepalive（部分代理需要）
            now = time.time()
            if now - last_ping > 15:
                last_ping = now
                # 使用注釋行或 ping 事件皆可；這裡採注釋，兼容性較佳
                yield ": ping\n\n"

            # 動態節流
            try:
                is_playing = bool((data or {}).get('is_playing'))
                interval = 1.0 if is_playing else 3.0
            except Exception:
                interval = 3.0
            time.sleep(interval)

    headers = {
        'Content-Type': 'text/event-stream; charset=utf-8',
        'Cache-Control': 'no-cache',
        # 關閉反向代理緩衝，確保即時送出（若使用 Nginx/Cloudflare 仍需外部設定）
        'X-Accel-Buffering': 'no'
    }
    return Response(event_stream(), headers=headers)

@bp.route('/player/current')
def player_current():
    target_user = request.args.get('user')
    viewer_uid = _get_logged_in_account()
    if target_user and (not viewer_uid or target_user != viewer_uid):
        doc = _ensure_token(_links_col().find_one({'user_id': target_user}))
        if not doc:
            return jsonify({'error': 'NOT_LINKED'}), 404
        try:
            data = _api_get('/me/player/currently-playing', doc['access_token'])
            return jsonify(data)
        except PermissionError:
            return jsonify({'error': 'TOKEN_EXPIRED'}), 401
        except RuntimeError as e:
            return jsonify({'error': 'API_ERROR', 'message': str(e)}), 400
    doc, err = _current_doc()
    if err: return err
    try:
        data = _api_get('/me/player/currently-playing', doc['access_token'])
        return jsonify(data)
    except PermissionError:
        return jsonify({'error': 'TOKEN_EXPIRED'}), 401
    except RuntimeError as e:
        return jsonify({'error': 'API_ERROR', 'message': str(e)}), 400

@bp.route('/player/play', methods=['POST'])
def player_play():
    doc, err = _current_doc()
    if err: return err
    body = request.get_json(silent=True) or {}
    # 允許以 query 或 JSON 指定 device_id，便於 Web Playback SDK 直接播放到瀏覽器裝置
    device_id = request.args.get('device_id') or body.get('device_id')
    try:
        params = {'device_id': device_id} if device_id else None
        res = _api_send('PUT', '/me/player/play', doc['access_token'], json_body=(body if body else None), params=params)
        return jsonify({'ok': True, 'detail': res})
    except PermissionError:
        return jsonify({'error': 'TOKEN_EXPIRED'}), 401
    except RuntimeError as e:
            code, hint = _map_player_error(str(e))
            return jsonify({'error': code, 'message': str(e), 'hint': hint}), 400

@bp.route('/player/pause', methods=['POST'])
def player_pause():
    doc, err = _current_doc()
    if err: return err
    try:
        res = _api_send('PUT', '/me/player/pause', doc['access_token'])
        return jsonify({'ok': True, 'detail': res})
    except PermissionError:
        return jsonify({'error': 'TOKEN_EXPIRED'}), 401
    except RuntimeError as e:
            code, hint = _map_player_error(str(e))
            return jsonify({'error': code, 'message': str(e), 'hint': hint}), 400

@bp.route('/player/next', methods=['POST'])
def player_next():
    doc, err = _current_doc()
    if err: return err
    try:
        res = _api_send('POST', '/me/player/next', doc['access_token'])
        return jsonify({'ok': True, 'detail': res})
    except PermissionError:
        return jsonify({'error': 'TOKEN_EXPIRED'}), 401
    except RuntimeError as e:
            code, hint = _map_player_error(str(e))
            return jsonify({'error': code, 'message': str(e), 'hint': hint}), 400

@bp.route('/player/previous', methods=['POST'])
def player_previous():
    doc, err = _current_doc()
    if err: return err
    try:
        res = _api_send('POST', '/me/player/previous', doc['access_token'])
        return jsonify({'ok': True, 'detail': res})
    except PermissionError:
        return jsonify({'error': 'TOKEN_EXPIRED'}), 401
    except RuntimeError as e:
            code, hint = _map_player_error(str(e))
            return jsonify({'error': code, 'message': str(e), 'hint': hint}), 400

@bp.route('/player/seek', methods=['POST'])
def player_seek():
    doc, err = _current_doc()
    if err: return err
    body = request.get_json(silent=True) or {}
    pos = body.get('position_ms')
    if pos is None:
        return jsonify({'error': 'MISSING_POSITION'}), 400
    try:
        res = _api_send('PUT', '/me/player/seek', doc['access_token'], params={'position_ms': int(pos)})
        return jsonify({'ok': True, 'detail': res})
    except PermissionError:
        return jsonify({'error': 'TOKEN_EXPIRED'}), 401
    except RuntimeError as e:
            code, hint = _map_player_error(str(e))
            return jsonify({'error': code, 'message': str(e), 'hint': hint}), 400

@bp.route('/player/volume', methods=['POST'])
def player_volume():
    doc, err = _current_doc()
    if err: return err
    body = request.get_json(silent=True) or {}
    vol = body.get('volume_percent')
    if vol is None:
        return jsonify({'error': 'MISSING_VOLUME'}), 400
    # 先保存偏好，不論後續是否成功設定 Spotify 音量
    try:
        _save_volume_pref(doc.get('user_id'), vol)
    except Exception:
        pass
    try:
        res = _api_send('PUT', '/me/player/volume', doc['access_token'], params={'volume_percent': int(vol)})
        return jsonify({'ok': True, 'detail': res, 'saved': True})
    except PermissionError:
        return jsonify({'error': 'TOKEN_EXPIRED', 'saved': True}), 401
    except RuntimeError as e:
        code, hint = _map_player_error(str(e))
        return jsonify({'error': code, 'message': str(e), 'hint': hint, 'saved': True}), 400

@bp.route('/prefs/volume', methods=['GET', 'POST'])
def volume_pref():
    """讀取/儲存使用者偏好的面板音量（不直接呼叫 Spotify API）。
    GET -> { volume_percent: number|null }
    POST body { volume_percent } -> { ok: true }
    僅限已登入使用者（擁有者）使用。
    """
    try:
        uid = _get_logged_in_account()
        if not uid:
            return jsonify({'error': 'NOT_LOGGED_IN'}), 401
        if request.method == 'GET':
            v = _get_volume_pref(uid)
            return jsonify({'volume_percent': v})
        body = request.get_json(silent=True) or {}
        vol = body.get('volume_percent')
        if vol is None:
            return jsonify({'error': 'MISSING_VOLUME'}), 400
        ok = _save_volume_pref(uid, vol)
        return jsonify({'ok': bool(ok)})
    except Exception as e:
        try:
            logger.error(f"[Spotify] /prefs/volume error: {e}")
        except Exception:
            pass
        # 安全回退，避免 500 影響前端體驗
        if request.method == 'GET':
            return jsonify({'volume_percent': None})
        return jsonify({'ok': False})

@bp.route('/player/queue/add', methods=['POST'])
def player_queue_add():
    doc, err = _current_doc()
    if err: return err
    body = request.get_json(silent=True) or {}
    uri = body.get('uri')
    if not uri:
        return jsonify({'error': 'MISSING_URI'}), 400
    try:
        res = _api_send('POST', '/me/player/queue', doc['access_token'], params={'uri': uri})
        return jsonify({'ok': True, 'detail': res})
    except PermissionError:
        return jsonify({'error': 'TOKEN_EXPIRED'}), 401
    except RuntimeError as e:
            code, hint = _map_player_error(str(e))
            return jsonify({'error': code, 'message': str(e), 'hint': hint}), 400

@bp.route('/player/devices')
def player_devices():
    doc, err = _current_doc()
    if err: return err
    try:
        data = _api_get('/me/player/devices', doc['access_token'])
        return jsonify(data)
    except PermissionError:
        return jsonify({'error': 'TOKEN_EXPIRED'}), 401
    except RuntimeError as e:
        return jsonify({'error': 'API_ERROR', 'message': str(e)}), 400

@bp.route('/player/transfer', methods=['POST'])
def player_transfer():
    doc, err = _current_doc()
    if err: return err
    body = request.get_json(silent=True) or {}
    device_id = body.get('device_id')
    if not device_id:
        return jsonify({'error': 'MISSING_DEVICE_ID'}), 400
    try:
        res = _api_send('PUT', '/me/player', doc['access_token'], json_body={'device_ids': [device_id], 'play': bool(body.get('play', False))})
        return jsonify({'ok': True, 'detail': res})
    except PermissionError:
        return jsonify({'error': 'TOKEN_EXPIRED'}), 401
    except RuntimeError as e:
            code, hint = _map_player_error(str(e))
            return jsonify({'error': code, 'message': str(e), 'hint': hint}), 400

@bp.route('/panel')
def spotify_panel():
    """Spotify 控制台頁面，可帶 ?user= 參數進入分享唯讀模式。"""
    target_user = request.args.get('user')
    viewer = _get_logged_in_account()
    # 若未帶 user 且未登入，導向登入頁（公開分享頁仍可免登入）
    if not (target_user or '').strip() and not viewer:
        try:
            session['next'] = request.url
        except Exception:
            pass
        return redirect('/auth/login?message=請先登入以使用 Spotify 面板')
    # 若無指定 user，預設目標為自己（需登入）
    if not target_user:
        target_user = viewer
    is_owner = (viewer and target_user and viewer == target_user)

    # 預先計算初始狀態（SSR fallback），避免前端首次 /status 失敗導致空白
    initial = {}
    try:
        col = _links_col()
        # 分享唯讀模式：當指定 user 且與登入者不同或未登入
        if target_user and (not viewer or target_user != viewer):
            doc = _ensure_token(col.find_one({'user_id': target_user}))
            if not doc:
                initial = {'logged_in': True, 'linked': False, 'view_only': True, 'target_user': target_user}
            else:
                info = (doc.get('cached_user') or {})
                initial = {
                    'logged_in': True,
                    'linked': True,
                    'display_name': info.get('display_name') or info.get('id'),
                    'id': info.get('id'),
                    'product': info.get('product') or doc.get('product'),
                    'updated_at': doc.get('updated_at'),
                    'view_only': True,
                    'target_user': target_user
                }
        else:
            # 擁有者或未帶 user
            if not viewer:
                initial = {'logged_in': False, 'linked': False, 'view_only': False, 'target_user': target_user}
            else:
                doc = _ensure_token(col.find_one({'user_id': viewer}))
                if not doc:
                    initial = {'logged_in': True, 'linked': False, 'view_only': False, 'target_user': viewer}
                else:
                    info = (doc.get('cached_user') or {})
                    initial = {
                        'logged_in': True,
                        'linked': True,
                        'display_name': info.get('display_name') or info.get('id'),
                        'id': info.get('id'),
                        'product': info.get('product') or doc.get('product'),
                        'updated_at': doc.get('updated_at'),
                        'view_only': False,
                        'target_user': viewer
                    }
    except Exception:
        # 安全回退：若任何錯誤，至少提供登入/擁有者資訊
        initial = {
            'logged_in': bool(viewer),
            'linked': False,
            'view_only': bool(target_user and (not viewer or target_user != viewer)),
            'target_user': target_user
        }

    return render_template('Spotify/Spotify.html', target_user=target_user, is_owner=is_owner, initial=initial)

# ====================== Panel order prefs API =========================
@bp.route('/panel/order', methods=['GET'])
def get_panel_order():
    """取得卡片排序偏好。擁有者模式讀取 owner；分享唯讀讀取 viewer（以查看者身分）。"""
    try:
        viewer = _get_logged_in_account()
        target_user = request.args.get('user')
        # mode: owner=自己查看自己的面板；viewer=其他人查看（唯讀）
        is_owner = bool(viewer and target_user and viewer == target_user) or (viewer and not target_user)
        mode = 'owner' if is_owner else 'viewer'
        # 分享唯讀：偏好應屬於「查看者」自己；若未登入則無伺服器端偏好（回空，交由瀏覽器 localStorage）
        uid_for_prefs = viewer if not is_owner else (viewer or target_user)
        if not uid_for_prefs:
            return jsonify({'order': []})
        order = _get_panel_order(uid_for_prefs, mode)
        # 確保為 list，避免序列化問題
        if not isinstance(order, list):
            order = []
        return jsonify({'order': order})
    except Exception as e:
        try:
            logger.error(f"[Spotify] get_panel_order 發生例外: {e}")
        except Exception:
            pass
        # 安全回退：一律回傳空順序，避免 500 影響前端
        return jsonify({'order': []})

@bp.route('/panel/order', methods=['POST'])
def save_panel_order():
    """儲存卡片排序偏好（僅擁有者）。body: { order: [id...], mode?: 'owner'|'viewer' }"""
    viewer = _get_logged_in_account()
    if not viewer:
        return jsonify({'error': 'NOT_LOGGED_IN'}), 401
    body = request.get_json(silent=True) or {}
    order = body.get('order')
    mode = body.get('mode') or 'owner'
    if not isinstance(order, list):
        return jsonify({'error': 'INVALID_ORDER'}), 400
    ok = _save_panel_order(viewer, order, 'owner' if mode != 'viewer' else 'viewer')
    return jsonify({'ok': bool(ok)})

@bp.route('/player/recent')
def player_recent():
    """取得最近播放紀錄 (recently played tracks)，支援唯讀模式。"""
    target_user = request.args.get('user')
    viewer_uid = _get_logged_in_account()
    if target_user and (not viewer_uid or target_user != viewer_uid):
        doc = _ensure_token(_links_col().find_one({'user_id': target_user}))
        if not doc:
            return jsonify({'error': 'NOT_LINKED'}), 404
        try:
            data = _api_get('/me/player/recently-played', doc['access_token'])
            return jsonify(data)
        except PermissionError:
            return jsonify({'error': 'TOKEN_EXPIRED'}), 401
        except RuntimeError as e:
            code, hint = _map_player_error(str(e))
            if code == 'MISSING_SCOPE':
                hint = '請解除連結並重新授權 (需 user-read-recently-played)'
            return jsonify({'error': code, 'message': str(e), 'hint': hint}), 400
    doc, err = _current_doc()
    if err: return err
    try:
        data = _api_get('/me/player/recently-played', doc['access_token'])
        return jsonify(data)
    except PermissionError:
        return jsonify({'error': 'TOKEN_EXPIRED'}), 401
    except RuntimeError as e:
        code, hint = _map_player_error(str(e))
        if code == 'MISSING_SCOPE':
            hint = '請解除連結並重新授權 (需 user-read-recently-played)'
        return jsonify({'error': code, 'message': str(e), 'hint': hint}), 400

@bp.route('/debug/scopes')
def debug_scopes():
    doc, err = _current_doc()
    if err: return err
    scopes_raw = doc.get('scopes') or ''
    scopes = sorted(scopes_raw.split()) if isinstance(scopes_raw, str) else sorted(scopes_raw or [])
    return jsonify({
        'scopes': scopes,
        'product': doc.get('product'),
        'token_expires_at': doc.get('token_expires_at'),
        'has_refresh_token': bool(doc.get('refresh_token')),
        'updated_at': doc.get('updated_at')
    })

@bp.route('/player/queue')
def player_queue_view():
    """取得目前播放佇列（current_track 與 queue）。支援唯讀模式。"""
    target_user = request.args.get('user')
    viewer_uid = _get_logged_in_account()
    # 唯讀分享
    if target_user and (not viewer_uid or target_user != viewer_uid):
        doc = _ensure_token(_links_col().find_one({'user_id': target_user}))
        if not doc:
            return jsonify({'error': 'NOT_LINKED'}), 404
        try:
            data = _api_get('/me/player/queue', doc['access_token'])
            return jsonify(data)
        except PermissionError:
            return jsonify({'error': 'TOKEN_EXPIRED'}), 401
        except RuntimeError as e:
            code, hint = _map_player_error(str(e))
            return jsonify({'error': code, 'message': str(e), 'hint': hint}), 400
        except Exception as e:
            return jsonify({'error': 'API_ERROR', 'message': str(e)}), 500
    # 擁有者
    doc, err = _current_doc()
    if err: return err
    try:
        data = _api_get('/me/player/queue', doc['access_token'])
        return jsonify(data)
    except PermissionError:
        return jsonify({'error': 'TOKEN_EXPIRED'}), 401
    except RuntimeError as e:
        code, hint = _map_player_error(str(e))
        return jsonify({'error': code, 'message': str(e), 'hint': hint}), 400
    except Exception as e:
        return jsonify({'error': 'API_ERROR', 'message': str(e)}), 500
