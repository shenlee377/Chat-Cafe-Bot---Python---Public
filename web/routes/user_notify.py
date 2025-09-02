from flask import Blueprint, jsonify, request, session, render_template
from web.decorators import login_required, admin_required
import logging
import requests
from config import Config
import time
import json
import os

try:
	from web.db_mongo import users_col, get_user_by_account
except Exception:  # fallback
	users_col = lambda: None  # type: ignore
	get_user_by_account = lambda a: None  # type: ignore

bp = Blueprint('user_notify', __name__)

# ==== DM Channel 快取 (避免重複建立導致 40003) ====
_DM_CACHE: dict[str, str] = {}
_DM_CACHE_LOADED = False
_DM_CACHE_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'Userfile', 'dm_channel_cache.json')
_LAST_CREATE_TS = 0.0  # 簡單頻率控制

def _load_dm_cache():  # pragma: no cover (啟動載入)
	global _DM_CACHE_LOADED, _DM_CACHE
	if _DM_CACHE_LOADED:
		return
	try:
		if os.path.exists(_DM_CACHE_PATH):
			with open(_DM_CACHE_PATH, 'r', encoding='utf-8') as f:
				data = json.load(f)
				if isinstance(data, dict):
					_DM_CACHE = {str(k): str(v) for k, v in data.items() if isinstance(v, str)}
	except Exception:
		pass
	_DM_CACHE_LOADED = True

def _save_dm_cache():  # pragma: no cover
	try:
		os.makedirs(os.path.dirname(_DM_CACHE_PATH), exist_ok=True)
		with open(_DM_CACHE_PATH, 'w', encoding='utf-8') as f:
			json.dump(_DM_CACHE, f, ensure_ascii=False, indent=2)
	except Exception:
		pass

@bp.route('/settings/notifications')
@login_required
def notify_settings_page():
	return render_template('settings/notify_settings.html')

@bp.route('/api/user/notifications', methods=['GET'])
@login_required
def get_notification_prefs():
	account = session.get('account')
	doc = get_user_by_account(account) or {}
	prefs = (doc.get('notifications') or {}) if isinstance(doc.get('notifications'), dict) else {}
	return jsonify({
		'dm_enabled': bool(prefs.get('dm_enabled', True)),
		'web_enabled': bool(prefs.get('web_enabled', True)),
		'login_alerts': bool(prefs.get('login_alerts', True)),
		'spotify_alerts': bool(prefs.get('spotify_alerts', True)),
		'security_alerts': bool(prefs.get('security_alerts', True)),
		'payment_alerts': bool(prefs.get('payment_alerts', True)),
		'note_alerts': bool(prefs.get('note_alerts', True)),
		'admin_bot_alerts': bool(prefs.get('admin_bot_alerts', True)) if session.get('is_admin') else False
	})

@bp.route('/api/user/notifications', methods=['POST'])
@login_required
def update_notification_prefs():
	account = session.get('account')
	data = request.get_json(silent=True) or {}
	allowed = {
		'dm_enabled': bool(data.get('dm_enabled')),
		'web_enabled': bool(data.get('web_enabled')),
		'login_alerts': bool(data.get('login_alerts')),
		'spotify_alerts': bool(data.get('spotify_alerts')),
		'security_alerts': bool(data.get('security_alerts')),
		'payment_alerts': bool(data.get('payment_alerts')),
		'note_alerts': bool(data.get('note_alerts')),
	}
	if session.get('is_admin'):
		allowed['admin_bot_alerts'] = bool(data.get('admin_bot_alerts'))
	col = users_col()
	if col is None:
		return jsonify({'error': 'storage_unavailable'}), 500
	col.update_one({'account': account}, {'$set': {'notifications': allowed, 'updated_at': __import__('datetime').datetime.utcnow().isoformat()}})
	return jsonify({'ok': True})

@bp.route('/api/user/notifications/test_dm', methods=['POST'])
@login_required
def send_test_dm():
	"""將一則測試 DM 放入通知佇列，讓 bot 拉取後發送。"""
	account = session.get('account')
	user_doc = {}
	if account:
		user_doc = get_user_by_account(account) or {}
	else:
		# 回退: 嘗試從 session 取 discord id 再查 DB
		discord_session_id = session.get('discord_id') or (session.get('discord_user') or {}).get('id') or (session.get('discord') or {}).get('id')
		if discord_session_id:
			try:
				col = users_col()
				if col is not None:
					user_doc = col.find_one({'discord.id': str(discord_session_id)}) or {}
			except Exception:
				user_doc = {}
		if not user_doc:
			return jsonify({'error': 'no_account', 'message': '找不到使用者帳號 (可能尚未綁定或登入狀態不完整)'}), 400
	prefs = user_doc.get('notifications') or {}
	# 若設定忽略偏好，直接繼續；否則遵守使用者設定
	if not Config.ALWAYS_DM_IGNORE_PREFS and not prefs.get('dm_enabled', True):
		return jsonify({'error': 'dm_disabled', 'message': '未啟用私訊通知'}), 400
	discord_id = (user_doc.get('discord') or {}).get('id')
	if not discord_id:
		return jsonify({'error': 'no_discord', 'message': '尚未連結 Discord'}), 400
	try:
		from web.routes.settings_advanced import enqueue_notify  # 重用佇列
		msg = '這是一則測試通知：如果您看到此訊息，代表私訊功能正常。'
		enqueue_notify(discord_id, msg, category='test', test=True)
		# 立即嘗試直發 (加速使用者驗證；失敗不影響排程)
		immediate_sent = False
		error_detail = None
		try:
			immediate_sent, error_detail = _direct_dm(discord_id, msg)
			logging.info(f"[notify_test_dm] direct_dm result sent={immediate_sent} err={error_detail}")
		except Exception as ie:
			error_detail = f"exception: {ie}"
			logging.warning(f"[notify_test_dm] direct DM exception: {ie}")
		resp = {'ok': True, 'queued': True, 'immediate_sent': immediate_sent}
		if not immediate_sent:
			resp['error'] = error_detail
		return jsonify(resp)
	except Exception as e:
		return jsonify({'error': 'enqueue_failed', 'message': str(e)}), 500

def _direct_dm(discord_id: str, content: str) -> tuple[bool, str | None]:
	"""使用 Bot Token 直接送一則 DM，加速測試 (僅測試訊息使用)。
	回傳 (success, error_reason)。success=False 時 error_reason 可能為:
	  - no_token
	  - create_failed:<status>
	  - no_channel_id
	  - send_failed:<status>
	  - http_exception / exception
	"""
	if not Config.DISCORD_TOKEN:
		return False, 'no_token'
	_load_dm_cache()
	headers = {
		'Authorization': f'Bot {Config.DISCORD_TOKEN}',
		'Content-Type': 'application/json'
	}

	# 1. 若已有快取 channel，先嘗試直接送
	channel_id = _DM_CACHE.get(str(discord_id))
	if channel_id:
		try:
			r2 = requests.post(f'https://discord.com/api/v10/channels/{channel_id}/messages', json={'content': content}, headers=headers, timeout=10)
			if r2.status_code in (200, 201):
				return True, None
			elif r2.status_code in (403, 404):  # channel 已無效，移除快取並繼續創建流程
				_DM_CACHE.pop(str(discord_id), None)
				_save_dm_cache()
			else:
				body_snip = r2.text[:180]
				return False, f'send_failed:{r2.status_code}:{body_snip}'
		except Exception as e:
			logging.warning(f"[direct_dm] cached channel send exception: {e}")
			# 移除快取並改用建立流程
			_DM_CACHE.pop(str(discord_id), None)
			_save_dm_cache()

	# 2. 頻率控制：避免過快創建造成 40003
	global _LAST_CREATE_TS
	now = time.time()
	min_interval = 0.7  # 保守值，每秒最多 ~1-1.4 個新 DM channel
	wait_for = _LAST_CREATE_TS + min_interval - now
	if wait_for > 0:
		time.sleep(wait_for)

	try:
		r = requests.post('https://discord.com/api/v10/users/@me/channels', json={'recipient_id': str(discord_id)}, headers=headers, timeout=10)
	except Exception as e:
		logging.warning(f"[direct_dm] http exception create: {e}")
		return False, f'http_exception:{e}'
	_LAST_CREATE_TS = time.time()
	if r.status_code == 429:
		# 遵守 Retry-After
		retry_after = r.headers.get('Retry-After') or r.json().get('retry_after') if 'application/json' in r.headers.get('Content-Type','') else None
		return False, f'rate_limited:{retry_after}'
	if r.status_code not in (200, 201):
		body_snip = r.text[:200]
		logging.warning(f"[direct_dm] create channel failed {r.status_code} {body_snip}")
		return False, f'create_failed:{r.status_code}:{body_snip}'
	channel_id = (r.json() or {}).get('id')
	if not channel_id:
		return False, 'no_channel_id'
	# 快取 channel
	_DM_CACHE[str(discord_id)] = channel_id
	_save_dm_cache()
	# 送出訊息
	try:
		r2 = requests.post(f'https://discord.com/api/v10/channels/{channel_id}/messages', json={'content': content}, headers=headers, timeout=10)
	except Exception as e:
		logging.warning(f"[direct_dm] http exception send: {e}")
		return False, f'http_exception:{e}'
	if r2.status_code not in (200, 201):
		body_snip = r2.text[:200]
		logging.warning(f"[direct_dm] send message failed {r2.status_code} {body_snip}")
		return False, f'send_failed:{r2.status_code}:{body_snip}'
	return True, None

@bp.route('/api/admin/notify/debug/selfcheck', methods=['GET'])
@login_required
@admin_required
def notify_self_check():
	"""診斷 Discord DM 無法發送的原因 (僅管理員)。不顯示 token 本身。支持 query: test_discord_id=<id> 不會發送訊息、只測試建立 DM channel。"""
	report = {
		'has_token': bool(Config.DISCORD_TOKEN),
		'token_user': None,
		'queue': {},
		'direct_test': None,
		'env_base_url': Config.DASHBOARD_BASE_URL if hasattr(Config, 'DASHBOARD_BASE_URL') else None
	}
	# 驗證 token /users/@me
	if Config.DISCORD_TOKEN:
		try:
			uresp = requests.get('https://discord.com/api/v10/users/@me', headers={'Authorization': f'Bot {Config.DISCORD_TOKEN}'}, timeout=8)
			report['token_user'] = {'status': uresp.status_code}
			if uresp.status_code == 200:
				uj = uresp.json()
				report['token_user'].update({'id': uj.get('id'), 'username': uj.get('username')})
			else:
				report['token_user']['body'] = uresp.text[:120]
		except Exception as e:
			report['token_user'] = {'error': str(e)}
	# 佇列概況
	try:
		from web.routes.settings_advanced import _get_notify_col  # type: ignore
		col = _get_notify_col()
		if col is not None:
			report['queue']['pending'] = col.count_documents({'status': 'pending'})
			report['queue']['pulled'] = col.count_documents({'status': 'pulled'})
			report['queue']['failed'] = col.count_documents({'status': 'failed'})
			last = col.find({}, {'discord_id':1,'status':1,'category':1,'created_at':1}).sort('created_at', -1).limit(3)
			report['queue']['last3'] = [{**{k:v for k,v in d.items() if k!='_id'}, 'id': str(d.get('_id'))} for d in last]
		else:
			report['queue']['note'] = 'no_mongo'
	except Exception as e:
		report['queue']['error'] = str(e)
	# 測試建立 DM channel（不送訊息內容）
	test_id = request.args.get('test_discord_id')
	if test_id and Config.DISCORD_TOKEN:
		try:
			r = requests.post('https://discord.com/api/v10/users/@me/channels', json={'recipient_id': str(test_id)}, headers={'Authorization': f'Bot {Config.DISCORD_TOKEN}', 'Content-Type': 'application/json'}, timeout=8)
			if r.status_code in (200,201):
				ch_id = (r.json() or {}).get('id')
				report['direct_test'] = {'ok': True, 'channel_id': ch_id}
			else:
				report['direct_test'] = {'ok': False, 'status': r.status_code, 'body': r.text[:200]}
		except Exception as e:
			report['direct_test'] = {'ok': False, 'error': str(e)}
	return jsonify(report)

# ========== Debug (Admin) ==========
@bp.route('/api/admin/notify/debug/pending', methods=['GET'])
@login_required
@admin_required
def debug_list_pending():
	"""顯示前 50 筆 pending/pulled 通知 (僅除錯)"""
	try:
		from web.routes.settings_advanced import _get_notify_col  # type: ignore
		col = _get_notify_col()
		if col is None:
			return jsonify({'error': 'no_mongo'}), 400
		docs = list(col.find({'status': {'$in': ['pending','pulled']}}, {'message':1,'discord_id':1,'status':1,'category':1,'created_at':1}).sort('created_at',1).limit(50))
		for d in docs:
			d['_id'] = str(d['_id'])
		return jsonify({'items': docs})
	except Exception as e:
		return jsonify({'error': 'debug_failed', 'message': str(e)}), 500

@bp.route('/api/admin/notify/debug/user/<discord_id>', methods=['GET'])
@login_required
@admin_required
def debug_user_queue(discord_id):
	try:
		from web.routes.settings_advanced import _get_notify_col  # type: ignore
		col = _get_notify_col()
		if col is None:
			return jsonify({'error': 'no_mongo'}), 400
		docs = list(col.find({'discord_id': str(discord_id)}, {'message':1,'status':1,'category':1,'created_at':1}).sort('created_at', -1).limit(20))
		for d in docs:
			d['_id'] = str(d['_id'])
		return jsonify({'items': docs})
	except Exception as e:
		return jsonify({'error': 'debug_failed', 'message': str(e)}), 500

# ========== Admin 發送通知 ========== 
@bp.route('/api/admin/notify/user', methods=['POST'])
@login_required
@admin_required
def admin_notify_user():
	data = request.get_json(silent=True) or {}
	account = data.get('account')
	discord_id = data.get('discord_id')
	message = (data.get('message') or '').strip()
	category = (data.get('category') or 'general').strip() or 'general'
	force = bool(data.get('force'))  # force = True 時忽略使用者 dm_enabled 偏好
	if not message:
		return jsonify({'error': 'missing_message'}), 400
	if len(message) > 1000:
		return jsonify({'error': 'msg_too_long', 'max': 1000}), 400
	user_doc = None
	if account:
		user_doc = get_user_by_account(account)
		if not user_doc:
			return jsonify({'error': 'user_not_found'}), 404
	elif discord_id:
		col = users_col()
		if col is not None:
			user_doc = col.find_one({'discord.id': str(discord_id)})
		if not user_doc:
			# 允許只用 discord_id 直接發送 (不在庫也可以) -> 直接 enqueue
			from web.routes.settings_advanced import enqueue_notify
			enqueue_notify(str(discord_id), message, category=category, test=False)
			return jsonify({'ok': True, 'queued': 1, 'skipped': 0, 'note': 'discord_id only (not in DB)'})
	else:
		return jsonify({'error': 'need_account_or_discord_id'}), 400

	# 偏好檢查：若全域設定忽略偏好或有 force，則不阻擋
	prefs = (user_doc.get('notifications') or {}) if isinstance(user_doc.get('notifications'), dict) else {}
	if (not Config.ALWAYS_DM_IGNORE_PREFS) and (not force) and (not prefs.get('dm_enabled', True)):
		return jsonify({'ok': False, 'skipped': 1, 'reason': 'dm_disabled'})
	discord_id = (user_doc.get('discord') or {}).get('id')
	if not discord_id:
		return jsonify({'error': 'no_discord_linked'}), 400
	from web.routes.settings_advanced import enqueue_notify
	enqueue_notify(str(discord_id), message, category=category, test=False)
	return jsonify({'ok': True, 'queued': 1, 'skipped': 0})

@bp.route('/api/admin/notify/broadcast', methods=['POST'])
@login_required
@admin_required
def admin_notify_broadcast():
	data = request.get_json(silent=True) or {}
	message = (data.get('message') or '').strip()
	category = (data.get('category') or 'broadcast').strip() or 'broadcast'
	respect_prefs = data.get('respect_prefs', True)
	only_admins = data.get('admin_only', False)
	force = bool(data.get('force'))
	if not message:
		return jsonify({'error': 'missing_message'}), 400
	if len(message) > 1000:
		return jsonify({'error': 'msg_too_long', 'max': 1000}), 400
	col = users_col()
	if col is None:
		return jsonify({'error': 'storage_unavailable'}), 500
	query = {'discord.id': {'$exists': True}}
	if only_admins:
		query['is_admin'] = True
	projection = {'discord.id': 1, 'notifications': 1}
	count = 0
	skipped = 0
	from web.routes.settings_advanced import enqueue_notify
	for doc in col.find(query, projection).limit(5000):  # 安全上限
		discord_id = (doc.get('discord') or {}).get('id')
		if not discord_id:
			continue
		if respect_prefs and not force and (not Config.ALWAYS_DM_IGNORE_PREFS):
			prefs = (doc.get('notifications') or {})
			if not prefs.get('dm_enabled', True):
				skipped += 1; continue
		enqueue_notify(str(discord_id), message, category=category, test=False)
		count += 1
	return jsonify({'ok': True, 'queued': count, 'skipped': skipped})
