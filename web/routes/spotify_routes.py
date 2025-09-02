import logging
from flask import Blueprint, request, jsonify, session
from config import Config
import requests
from datetime import datetime, timedelta
from urllib.parse import urlparse, parse_qs

spotify_bp = Blueprint('spotify', __name__, url_prefix='/spotify')
logger = logging.getLogger('web_app')
API_BASE = 'https://api.spotify.com/v1'

# 重複利用 spotify_auth 中的資料，如果需要額外 token refresh，可輕量實作

def _links_col():
    from Userfile.mongodb.db_mongo import get_note_db
    return get_note_db()['spotify_links']

def _ensure_token(doc):
    from datetime import datetime
    if not doc:
        return None
    exp_at = doc.get('token_expires_at')
    if exp_at:
        try:
            exp_dt = datetime.fromisoformat(exp_at)
            if exp_dt <= datetime.utcnow():
                # 讓前端觸發重新授權，不自動 refresh（集中在 spotify_auth）
                return None
        except Exception:
            pass
    return doc


def _get_logged_in_account():
    return session.get('user_id') or session.get('account')


def _api_get(path: str, token: str, params=None):
    r = requests.get(f"{API_BASE}{path}", headers={'Authorization': f'Bearer {token}'}, params=params or {}, timeout=15)
    if r.status_code >= 400:
        return None, r.status_code, r.text[:200]
    return r.json(), 200, None

@spotify_bp.after_request
def _no_cache(resp):
    try:
        resp.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
        resp.headers['Pragma'] = 'no-cache'
        prev_vary = resp.headers.get('Vary')
        if prev_vary:
            if 'Cookie' not in prev_vary:
                resp.headers['Vary'] = prev_vary + ', Cookie'
        else:
            resp.headers['Vary'] = 'Cookie'
    except Exception:
        pass
    return resp

@spotify_bp.route('/search')
def search():
    """以 Spotify API 搜尋內容。
    支援唯讀分享：當帶 ?user= 參數且與登入者不同或未登入時，允許使用該使用者的存取權杖進行搜尋（僅讀）。
    """
    q = (request.args.get('q') or '').strip()
    types = (request.args.get('types') or 'track,artist,album').strip()
    # 新增分頁參數：limit 與 offset（安全上限 20）
    try:
        limit = int(request.args.get('limit') or 10)
    except Exception:
        limit = 10
    try:
        offset = int(request.args.get('offset') or 0)
    except Exception:
        offset = 0
    # 邊界處理
    if limit < 1: limit = 1
    if limit > 20: limit = 20
    if offset < 0: offset = 0
    if not q:
        return jsonify({'error': '缺少參數 q'}), 400

    target_user = (request.args.get('user') or '').strip()
    viewer_uid = _get_logged_in_account()

    # 唯讀模式
    if target_user and (not viewer_uid or target_user != viewer_uid):
        doc = _ensure_token(_links_col().find_one({'user_id': target_user}))
        if not doc:
            return jsonify({'error': 'NOT_LINKED_OR_TOKEN_EXPIRED'}), 401
        data, code, err = _api_get('/search', doc['access_token'], params={'q': q, 'type': types, 'limit': limit, 'offset': offset})
        if not data:
            return jsonify({'error': 'SEARCH_FAILED', 'message': err}), code
        return jsonify({
            'query': q,
            'types': types,
            'results': data,
            'paging': _extract_paging(data),
            'limit': limit,
            'offset': offset,
            'view_only': True,
            'target_user': target_user
        })

    # 擁有者模式
    if not viewer_uid:
        return jsonify({'error': 'NOT_LOGGED_IN'}), 401
    doc = _ensure_token(_links_col().find_one({'user_id': viewer_uid}))
    if not doc:
        return jsonify({'error': 'NOT_LINKED_OR_TOKEN_EXPIRED'}), 401
    data, code, err = _api_get('/search', doc['access_token'], params={'q': q, 'type': types, 'limit': limit, 'offset': offset})
    if not data:
        return jsonify({'error': 'SEARCH_FAILED', 'message': err}), code
    return jsonify({
        'query': q,
        'types': types,
        'results': data,
        'paging': _extract_paging(data),
        'limit': limit,
        'offset': offset,
        'view_only': False,
        'target_user': viewer_uid
    })

def _extract_paging(results: dict):
    """從 Spotify /search 結果中擷取 tracks/artists/albums 的 next/offset/limit。
    回傳格式：{
      'tracks': {'next_offset': int|None, 'limit': int|None, 'total': int|None},
      'artists': {...},
      'albums': {...}
    }
    """
    def parse_next_offset(next_url: str|None):
        if not next_url:
            return None
        try:
            qs = parse_qs(urlparse(next_url).query)
            off = qs.get('offset', [None])[0]
            return int(off) if off is not None else None
        except Exception:
            return None

    out = {}
    for key in ('tracks', 'artists', 'albums'):
        sec = (results or {}).get(key) or {}
        out[key] = {
            'next_offset': parse_next_offset(sec.get('next')),
            'limit': sec.get('limit'),
            'total': sec.get('total')
        }
    return out

@spotify_bp.route('/profile')
def profile():
    uid = _get_logged_in_account()
    if not uid:
        return jsonify({'error': 'NOT_LOGGED_IN'}), 401
    doc = _ensure_token(_links_col().find_one({'user_id': uid}))
    if not doc:
        return jsonify({'error': 'NOT_LINKED_OR_TOKEN_EXPIRED'}), 401
    data, code, err = _api_get('/me', doc['access_token'])
    if not data:
        return jsonify({'error': 'API_FAILED', 'message': err}), code
    return jsonify(data)
