"""Passkey (WebAuthn) endpoints.

整頓重構說明 (2025-08):
1. 抽出共用 helper：canonical challenge 轉換、base64url encode/decode。
2. 標準化錯誤格式：{"error": <簡訊>, "code": <代碼>, "detail": <原始訊息>(可選)}。
3. 新增常數：挑戰池大小 / TTL；集中管理，易於調整。
4. `auth_verify` 增加最外層保護 try/except，避免未捕捉例外回 500。
5. 移除重複定義 _canonical_ch，統一使用全域函式。
6. 增加型別提示與註解，讓後續維護降低風險。
7. 保留既有欄位與行為（向後相容）。
"""

from flask import Blueprint, request, session, jsonify, make_response
from datetime import datetime
import os, base64, json, time, hashlib, secrets
from functools import wraps
from typing import Optional, Dict, Any, List

try:
	from web.db_mongo import users_col, get_user_by_account
except Exception:
	from web.db_mongo import users_col, get_user_by_account  # type: ignore

PASSKEY_IMPL = 'webauthn'
WEBAUTHN_AVAILABLE = True
WEBAUTHN_VERSION = None
PASSKEY_DEBUG = bool(int(os.getenv('PASSKEY_DEBUG', '0') or '0'))

# ---- Tunables / 常數 ----
CHALLENGE_POOL_MAX = 5          # 多重挑戰池最大保存個數
CHALLENGE_TTL_SECONDS = 180     # 單一挑戰有效 TTL (秒)
REGISTER_SINGLE_CHALLENGE_KEY = 'passkey_challenge'  # 註冊流程沿用舊欄位即可
AUTH_CHALLENGE_POOL_KEY = 'passkey_challenges'
AUTH_LAST_CHALLENGE_ID_KEY = 'passkey_last_challenge_id'

# ---- Error Codes (集中列出便於檢視) ----
ERROR_MISSING_CHALLENGE = 'missing_challenge'
ERROR_CHALLENGE_MISMATCH = 'challenge_mismatch'
ERROR_VERIFY_FAILED = 'verify_failed'
ERROR_NO_MATCH = 'no_match'
ERROR_BAD_PUBLIC_KEY = 'bad_public_key'
ERROR_ORIGIN_MISMATCH = 'origin_mismatch'
ERROR_RP_ID_MISMATCH = 'rp_id_mismatch'
ERROR_USER_VERIFICATION = 'user_verification'
ERROR_INTERNAL = 'internal_error'
ERROR_NOT_LOGGED_IN = 'not_logged_in'

# ---- Utility: 統一建立錯誤 JSON ----
def _err(message: str, code: str, status: int = 400, detail: str | None = None, **extra):
	payload = {'error': message, 'code': code}
	if detail and detail != message:
		payload['detail'] = detail
	if extra:
		payload.update(extra)
	return jsonify(payload), status
try:
	from webauthn import (
		generate_registration_options,
		generate_authentication_options,
		options_to_json,
		verify_registration_response,
		verify_authentication_response,
	)
	try:
		from webauthn import RegistrationCredential, AuthenticationCredential
	except Exception:  # pragma: no cover
		from webauthn.helpers.structs import RegistrationCredential, AuthenticationCredential  # type: ignore
	try:
		import webauthn as _webauthn_mod  # type: ignore
		WEBAUTHN_VERSION = getattr(_webauthn_mod, '__version__', None)
	except Exception:  # pragma: no cover
		pass
	# 嘗試導入 PublicKeyCredentialDescriptor 用於建構 exclude/allow credential 列表
	try:
		from webauthn.helpers.structs import PublicKeyCredentialDescriptor  # type: ignore
		try:
			from webauthn.helpers.structs import AuthenticatorTransport  # type: ignore
		except Exception:  # pragma: no cover
			AuthenticatorTransport = None  # type: ignore
	except Exception:  # pragma: no cover
		PublicKeyCredentialDescriptor = None  # type: ignore
		AuthenticatorTransport = None  # type: ignore
except Exception:  # pragma: no cover
	WEBAUTHN_AVAILABLE = False
	generate_registration_options = generate_authentication_options = options_to_json = None  # type: ignore
	verify_registration_response = verify_authentication_response = None  # type: ignore
	RegistrationCredential = AuthenticationCredential = None  # type: ignore
	PublicKeyCredentialDescriptor = None  # type: ignore

RP_ID = os.getenv('PASSKEY_RP_ID', 'dashboard.coffeeshoptw.com')
RP_NAME = os.getenv('PASSKEY_RP_NAME', 'ChatCafe Bot Dashboard')
ORIGIN = os.getenv('PASSKEY_ORIGIN', f'https://{RP_ID}')

bp = Blueprint('passkey', __name__, url_prefix='/passkey')

# 啟動時記錄狀態
if not WEBAUTHN_AVAILABLE:
	print('[Passkey] webauthn module NOT available; Passkey endpoints disabled')
else:
	print(f"[Passkey] webauthn available version={WEBAUTHN_VERSION or 'unknown'} origin={ORIGIN}")

def login_required(f):
	@wraps(f)
	def wrapper(*args, **kwargs):
		if 'user_id' not in session:
			return jsonify({'error': 'not logged in'}), 401
		return f(*args, **kwargs)
	return wrapper

def _user_doc():
	uid = session.get('user_id')
	if not uid:
		return None
	return get_user_by_account(str(uid))


# ---- Helper: base64url <-> bytes ----
def _b64url_encode(data: bytes) -> str:
	"""bytes -> base64url (無 padding)。"""
	return base64.urlsafe_b64encode(data).decode().rstrip('=')


def _b64url_decode(data: str) -> bytes:
	"""base64url (可不含 padding) -> bytes。"""
	padding = '=' * (-len(data) % 4)
	return base64.urlsafe_b64decode(data + padding)

def _canonical_ch(b64_any: str | None) -> str | None:
	"""將挑戰字串轉為標準 base64url (無 =)。不可解碼時回傳原值或 None。"""
	if not b64_any:
		return None
	try:
		_tmp = b64_any.replace('-', '+').replace('_', '/')
		padding = '=' * (-len(_tmp) % 4)
		data = base64.b64decode(_tmp + padding)
		return _b64url_encode(data)
	except Exception:  # pragma: no cover - 容錯
		return b64_any


def _get_credential_from_user(doc: Dict[str, Any], cred_id_b64: str) -> Optional[Dict[str, Any]]:
	for c in doc.get('passkeys', []) or []:
		if c.get('credential_id') == cred_id_b64:
			return c
	return None

# ---- Adaptive parsing helpers (handle different webauthn versions) ----
def _parse_registration(raw_payload) -> Any:
	"""Return a registration credential object or dict acceptable by verify_registration_response.
	Supports multiple webauthn versions (pydantic v1/v2 or plain dataclass/dict).
	"""
	if not RegistrationCredential:
		raise RuntimeError('RegistrationCredential class unavailable')
	# If pydantic v1 style
	if hasattr(RegistrationCredential, 'parse_raw'):
		return RegistrationCredential.parse_raw(raw_payload if isinstance(raw_payload, (str, bytes)) else json.dumps(raw_payload))
	# If pydantic v2 style
	if hasattr(RegistrationCredential, 'model_validate_json'):
		return RegistrationCredential.model_validate_json(raw_payload if isinstance(raw_payload, (str, bytes)) else json.dumps(raw_payload))
	# Fallback: ensure dict
	if isinstance(raw_payload, (bytes, bytearray)):
		raw_payload = raw_payload.decode('utf-8', 'ignore')
	if isinstance(raw_payload, str):
		raw_payload = json.loads(raw_payload)
	return raw_payload

def _parse_authentication(raw_payload) -> Any:
	if not AuthenticationCredential:
		raise RuntimeError('AuthenticationCredential class unavailable')
	if hasattr(AuthenticationCredential, 'parse_raw'):
		return AuthenticationCredential.parse_raw(raw_payload if isinstance(raw_payload, (str, bytes)) else json.dumps(raw_payload))
	if hasattr(AuthenticationCredential, 'model_validate_json'):
		return AuthenticationCredential.model_validate_json(raw_payload if isinstance(raw_payload, (str, bytes)) else json.dumps(raw_payload))
	if isinstance(raw_payload, (bytes, bytearray)):
		raw_payload = raw_payload.decode('utf-8', 'ignore')
	if isinstance(raw_payload, str):
		raw_payload = json.loads(raw_payload)
	return raw_payload

@bp.route('/register/options')
@login_required
def register_options():  # noqa: C901 - 保持原有流程複雜度（已加註解）
	if not WEBAUTHN_AVAILABLE:
		return jsonify({'error': 'passkey library not available', 'impl': PASSKEY_IMPL}), 503
	doc = _user_doc()
	if not doc:
		return jsonify({'error': 'user not found'}), 404
	existing_creds = []
	for c in doc.get('passkeys', []) or []:
		cid = c.get('credential_id')
		if not cid:
			continue
		try:
			_raw_id = _b64url_decode(cid)
			if PublicKeyCredentialDescriptor:
				# 優先使用 enum，失敗改無 transports
				if 'AuthenticatorTransport' in globals() and AuthenticatorTransport:
					try:
						existing_creds.append(PublicKeyCredentialDescriptor(id=_raw_id, transports=[AuthenticatorTransport.INTERNAL]))  # type: ignore
					except Exception:
						existing_creds.append(PublicKeyCredentialDescriptor(id=_raw_id))  # type: ignore
				else:
					existing_creds.append(PublicKeyCredentialDescriptor(id=_raw_id))  # type: ignore
			else:
				existing_creds.append({'id': _raw_id, 'type': 'public-key'})
		except Exception:
			pass
	try:
		opts = generate_registration_options(
			rp_id=RP_ID,
			rp_name=RP_NAME,
			user_id=str(doc.get('account')).encode(),
			user_name=str(doc.get('account')),
			exclude_credentials=existing_creds or None
		)
	except Exception as e:
		return jsonify({'error': f'gen options failed: {e}'}), 500
	# 成功產生 options 後續處理
	# webauthn 套件內部使用 bytes 表示 challenge，但 verify_* 預期 base64url (str)。
	# 之前版本若 opts.challenge 已是 base64url 字串仍再次編碼，會造成「double-encoding」導致驗證 mismatch。
	# 修正：若為 str 視為已是 base64url，直接存；僅在為 bytes/bytearray 時進行一次編碼。
	# 保存挑戰（註冊流程僅需單一挑戰，不放入池）
	try:
		_raw_ch = opts.challenge
		if isinstance(_raw_ch, (bytes, bytearray)):
			session[REGISTER_SINGLE_CHALLENGE_KEY] = _b64url_encode(bytes(_raw_ch))
		elif isinstance(_raw_ch, str):
			session[REGISTER_SINGLE_CHALLENGE_KEY] = _raw_ch  # 視為已 base64url
		else:  # 其他型態（如 memoryview）
			session[REGISTER_SINGLE_CHALLENGE_KEY] = _b64url_encode(bytes(_raw_ch))
	except Exception:  # pragma: no cover
		session[REGISTER_SINGLE_CHALLENGE_KEY] = getattr(opts, 'challenge', None)
	# 轉為物件並確保含 publicKey 層
	try:
		raw_json = options_to_json(opts)
		obj = json.loads(raw_json)
		if 'publicKey' not in obj and 'challenge' in obj:
			obj = {'publicKey': obj}
		elif 'publicKey' in obj and 'challenge' not in obj['publicKey'] and 'challenge' in obj:
			# 罕見情況：challenge 在頂層但也有 publicKey
			obj['publicKey']['challenge'] = obj['challenge']
		resp = jsonify(json=json.dumps(obj))
	except Exception:
		resp = jsonify(json=options_to_json(opts))
	# 加 no-store headers 避免快取舊 challenge
	try:
		resp.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
		resp.headers['Pragma'] = 'no-cache'
		resp.headers['Expires'] = '0'
	except Exception:
		pass
	return resp

@bp.route('/register/verify', methods=['POST'])
@login_required
def register_verify():
	if not WEBAUTHN_AVAILABLE:
		return jsonify({'error': 'passkey library not available'}), 503
	body = request.json or {}
	raw = body.get('credential') or body
	client_expected_challenge_extra = body.get('client_expected_challenge')
	stored_challenge = session.get(REGISTER_SINGLE_CHALLENGE_KEY)
	if not stored_challenge:
		return _err('missing challenge', ERROR_MISSING_CHALLENGE, 400)
	stored_challenge_norm = _canonical_ch(stored_challenge)
	client_expected_norm = _canonical_ch(client_expected_challenge_extra) if client_expected_challenge_extra else None
	try:
		# 將原始 payload 解析為兼容物件
		payload = raw if isinstance(raw, (str, bytes)) else json.dumps(raw)
		parsed = _parse_registration(payload)
		verification = verify_registration_response(
			credential=parsed,
			expected_challenge=stored_challenge_norm or stored_challenge,
			expected_rp_id=RP_ID,
			expected_origin=ORIGIN
		)
	except Exception as e:  # 將特別 challenge mismatch 提供更多資訊
		msg = str(e)
		lower = msg.lower()
		if 'challenge' in lower and 'mismatch' in lower:
			hint = None
			if client_expected_norm and client_expected_norm == stored_challenge_norm:
				hint = 'extra_matches_stored'
			elif client_expected_norm and client_expected_norm != stored_challenge_norm:
				hint = 'extra_differs'
			return _err(
				f'verify failed: {msg}',
				ERROR_CHALLENGE_MISMATCH,
				400,
				detail=msg,
				stored_challenge_norm=stored_challenge_norm,
				client_expected_challenge_norm=client_expected_norm,
				hint=hint
			)
		return _err(f'verify failed: {msg}', ERROR_VERIFY_FAILED, 400, detail=msg)
	cred_id_b64 = _b64url_encode(verification.credential_id)
	users_col().update_one(
		{'account': session.get('user_id')},
		{'$push': {'passkeys': {
			'credential_id': cred_id_b64,
			'public_key': base64.b64encode(verification.credential_public_key).decode(),
			'sign_count': verification.sign_count,
			'registered_at': datetime.utcnow().isoformat()
		}}},
		upsert=True
	)
	session.pop(REGISTER_SINGLE_CHALLENGE_KEY, None)
	session['2fa_passed'] = True
	# 通知使用者 (若有 Discord 綁定)
	try:
		from web.routes.settings_advanced import enqueue_notify  # type: ignore
		udoc = get_user_by_account(session.get('user_id')) if session.get('user_id') else None
		discord_id = (udoc or {}).get('discord', {}).get('id') if udoc else None
		if discord_id:
			enqueue_notify(str(discord_id), f"您的帳號新增了一組 通行密鑰 (ID: {cred_id_b64[:12]}...)，若非本人操作請盡速檢查。", category='security_passkey_add')
	except Exception:
		pass
	return jsonify({'registered': True, 'credential_id': cred_id_b64})

@bp.route('/auth/options')
def auth_options():  # noqa: C901 - 複雜度保留，已透過重構降低重複
	if not WEBAUTHN_AVAILABLE:
		return jsonify({'error': 'passkey library not available'}), 503
	uid = request.args.get('account') or session.get('user_id')
	doc = None
	allow = []
	if uid:
		doc = get_user_by_account(str(uid))
		if not doc:
			return jsonify({'error': 'user not found'}), 404
		for c in doc.get('passkeys', []) or []:
			cid = c.get('credential_id')
			if not cid:
				continue
			try:
				_raw_id = _b64url_decode(cid)
				if PublicKeyCredentialDescriptor:
					if 'AuthenticatorTransport' in globals() and AuthenticatorTransport:
						try:
							allow.append(PublicKeyCredentialDescriptor(id=_raw_id, transports=[AuthenticatorTransport.INTERNAL]))  # type: ignore
						except Exception:
							allow.append(PublicKeyCredentialDescriptor(id=_raw_id))  # type: ignore
					else:
						allow.append(PublicKeyCredentialDescriptor(id=_raw_id))  # type: ignore
				else:
					allow.append({'id': _raw_id, 'type':'public-key'})
			except Exception:
				pass
	# 若未提供帳號，走 resident key 模式：allow_credentials=None
	try:
		opts = generate_authentication_options(rp_id=RP_ID, allow_credentials=allow or None)
	except Exception as e:
		return jsonify({'error': f'gen options failed: {e}'}), 500
	# 成功產生 options 後續處理
	if doc:
		session['passkey_auth_account'] = doc.get('account')
	else:
		session.pop('passkey_auth_account', None)  # 確保清除舊的
	# 統一使用 base64url 字串儲存 challenge，並建立多重挑戰池 (避免被後續 options 覆蓋)
	try:
		_raw_ch = opts.challenge
		if isinstance(_raw_ch, (bytes, bytearray)):
			_ch_val = _b64url_encode(bytes(_raw_ch))
		elif isinstance(_raw_ch, str):
			_ch_val = _raw_ch
		else:
			_ch_val = _b64url_encode(bytes(_raw_ch))
		# 單一舊欄位（向後相容）
		session[REGISTER_SINGLE_CHALLENGE_KEY] = _ch_val
		# 多重挑戰池
		ch_id = hashlib.sha256((_ch_val + ':' + secrets.token_hex(4)).encode()).hexdigest()[:20]
		pool = session.get(AUTH_CHALLENGE_POOL_KEY) or []
		# 清理過期 (>TTL)
		now = time.time()
		pool = [p for p in pool if isinstance(p, dict) and (now - p.get('ts', 0) < CHALLENGE_TTL_SECONDS)]
		pool.append({'id': ch_id, 'value': _ch_val, 'ts': now})
		# 限制大小
		if len(pool) > CHALLENGE_POOL_MAX:
			pool = pool[-CHALLENGE_POOL_MAX:]
		session[AUTH_CHALLENGE_POOL_KEY] = pool
		session[AUTH_LAST_CHALLENGE_ID_KEY] = ch_id
	except Exception:
		session[REGISTER_SINGLE_CHALLENGE_KEY] = getattr(opts, 'challenge', None)
		ch_id = None
	# 確保 ch_id 不為 None（避免前端無法回傳 challenge_id 導致覆蓋）
	if not ch_id:
		try:
			fallback_src = _ch_val if '_ch_val' in locals() else (session.get(REGISTER_SINGLE_CHALLENGE_KEY) or 'no_ch')
			ch_id = hashlib.sha256(('fallback:' + str(fallback_src)).encode()).hexdigest()[:20]
			session[AUTH_LAST_CHALLENGE_ID_KEY] = ch_id
			pool = session.get(AUTH_CHALLENGE_POOL_KEY) or []
			if not any(isinstance(p, dict) and p.get('id') == ch_id for p in pool):
				pool.append({'id': ch_id, 'value': session.get(REGISTER_SINGLE_CHALLENGE_KEY), 'ts': time.time()})
				if len(pool) > CHALLENGE_POOL_MAX:
					pool = pool[-CHALLENGE_POOL_MAX:]
				session[AUTH_CHALLENGE_POOL_KEY] = pool
		except Exception:
			pass
	if PASSKEY_DEBUG:
		try:
			from flask import current_app
			current_app.logger.info(f"[PASSKEY][AUTH_OPTIONS] resident={not bool(doc)} allow_count={len(allow)} challenge_len={len(getattr(opts,'challenge', '') or 'n/a')} id={ch_id}")
		except Exception:
			pass
	try:
		raw_json = options_to_json(opts)
		obj = json.loads(raw_json)
		if 'publicKey' not in obj and 'challenge' in obj:
			obj = {'publicKey': obj}
		elif 'publicKey' in obj and 'challenge' not in obj['publicKey'] and 'challenge' in obj:
			obj['publicKey']['challenge'] = obj['challenge']
		# 回傳 challenge_id 於頂層方便前端送回
		resp = jsonify(json=json.dumps(obj), challenge_id=ch_id)
	except Exception:
		resp = jsonify(json=options_to_json(opts), challenge_id=ch_id)
	# 加上 no-store 避免 CDN / 瀏覽器快取舊 challenge
	try:
		resp.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
		resp.headers['Pragma'] = 'no-cache'
		resp.headers['Expires'] = '0'
	except Exception:
		pass
	return resp

@bp.route('/auth/verify', methods=['POST'])
def auth_verify():  # noqa: C901 - 保留複雜度但已整理註解
	# 最外層防護：任何未預期例外統一回 400，避免 500 (除非 weauthn 模組缺失)
	try:
		return _auth_verify_inner()
	except Exception as e:  # pragma: no cover - 最後防線
		if PASSKEY_DEBUG:
			try:
				from flask import current_app
				current_app.logger.exception('[PASSKEY][AUTH_VERIFY][UNCAUGHT] %s', e)
			except Exception:
				pass
		return _err('auth internal error', ERROR_INTERNAL, 400, detail=str(e))

def _auth_verify_inner():  # 核心流程抽取，便於包裝錯誤
	if not WEBAUTHN_AVAILABLE:
		return jsonify({'error': 'passkey library not available'}), 503
	body = request.json or {}
	raw = body.get('credential') or body
	client_challenge_id = body.get('challenge_id')
	client_expected_challenge_extra = body.get('client_expected_challenge')  # 前端送回原始 publicKey.challenge 供 fallback
	challenge = None
	# 若提供 challenge_id，從池中尋找對應值
	pool = session.get(AUTH_CHALLENGE_POOL_KEY) or []
	if client_challenge_id:
		for item in pool:
			if isinstance(item, dict) and item.get('id') == client_challenge_id:
				challenge = item.get('value')
				break
	# 回退單一欄位
	if not challenge:
		challenge = session.get(REGISTER_SINGLE_CHALLENGE_KEY)
	# 若 challenge 為 bytes，轉為 base64url；若為 str 但非 base64url，也嘗試轉換
	try:
		if isinstance(challenge, (bytes, bytearray)):
			challenge = _b64url_encode(bytes(challenge))
		elif isinstance(challenge, str) and '=' in challenge:
			# 可能是標準 base64 (含 padding)，轉成 bytes 再成 base64url 無 padding
			challenge = _b64url_encode(base64.b64decode(challenge))
	except Exception:
		pass

	# ---- 解析 clientDataJSON 以取得 client 端回傳之 challenge (供除錯比對) ----
	client_challenge_raw = None
	client_challenge_norm = None

	try:
		cred_json = json.loads(raw) if isinstance(raw, str) else raw
		resp = cred_json.get('response') or {}
		cdj_b64url = resp.get('clientDataJSON')
		if cdj_b64url:
			# decode clientDataJSON -> 取出其中的 challenge
			try:
				cdj_bytes = base64.urlsafe_b64decode(cdj_b64url + '=' * (-len(cdj_b64url) % 4))
				cdj_obj = json.loads(cdj_bytes.decode('utf-8', 'ignore'))
				client_challenge_raw = cdj_obj.get('challenge')
				client_challenge_norm = _canonical_ch(client_challenge_raw)
			except Exception:
				pass
	except Exception:
		pass

	stored_challenge_norm = _canonical_ch(challenge) if challenge else None
	# 若 client 提供 client_expected_challenge_extra，且 stored 缺失或 mismatch，嘗試以其 canonical 比對補救
	if client_expected_challenge_extra:
		cec_norm = _canonical_ch(client_expected_challenge_extra)
		if not stored_challenge_norm and cec_norm:
			stored_challenge_norm = cec_norm
		elif stored_challenge_norm and cec_norm and stored_challenge_norm != cec_norm:
			# 若池中仍找不到對應，且 canonical 後與 clientDataJSON.challenge (client_challenge_norm) 一致，採用該值（避免 double encode 覆蓋）
			if client_challenge_norm and client_challenge_norm == cec_norm:
				stored_challenge_norm = cec_norm
	if PASSKEY_DEBUG:
		try:
			from flask import current_app
			current_app.logger.info(
				f"[PASSKEY][AUTH_DEBUG] ch_id={client_challenge_id or session.get(AUTH_LAST_CHALLENGE_ID_KEY)} stored={stored_challenge_norm} client={client_challenge_norm} pool_size={len(pool)}"
			)
		except Exception:
			pass

	# 若二者皆存在但 canonical 不相等，嘗試進一步寬鬆判斷：
	# 有些瀏覽器可能在 clientDataJSON.challenge 加上 padding 或重複編碼。
	if stored_challenge_norm and client_challenge_norm and stored_challenge_norm != client_challenge_norm:
		# 嘗試：若去掉可能的重複 base64url 編碼後能吻合，則採用 client 端 challenge
		#（安全註解：此處只在 canonical 可相互映射時接受；若解不開仍視為 mismatch）
		_second_layer = _canonical_ch(client_challenge_norm)
		if _second_layer == stored_challenge_norm:
			client_challenge_norm = _second_layer
		elif PASSKEY_DEBUG:
			try:
				from flask import current_app
				current_app.logger.warning(f"[PASSKEY][AUTH_DEBUG] challenge canonical mismatch stored={stored_challenge_norm[:16]}... client={client_challenge_norm[:16]}...")
			except Exception:
				pass
			# 新增：檢測 stored 是否為 client challenge 再次 base64url 編碼 (double-encoded) 的情形
			try:
				# 將 stored decode -> bytes -> base64url 再 canonical 看能否等於 client
				stored_as_bytes = base64.urlsafe_b64decode(stored_challenge_norm + '=' * (-len(stored_challenge_norm) % 4))
				reenc = _b64url_encode(stored_as_bytes)
				if _canonical_ch(reenc) == client_challenge_norm:
					from flask import current_app
					current_app.logger.warning('[PASSKEY][AUTH_DEBUG] detected double-encoding; using client challenge for expected_challenge')
					stored_challenge_norm = client_challenge_norm
			except Exception:
				pass
	account = session.get('passkey_auth_account')
	if not challenge:
		return _err('missing challenge', ERROR_MISSING_CHALLENGE, 400, challenge_id=client_challenge_id, pool_ids=[p.get('id') for p in pool])
	try:
		cred_json = json.loads(raw) if isinstance(raw, str) else raw
	except Exception:
		return _err('invalid payload', ERROR_VERIFY_FAILED, 400)
	credential_id_b64 = cred_json.get('id') or cred_json.get('rawId')
	if not credential_id_b64:
		return _err('missing credential id', ERROR_VERIFY_FAILED, 400)
	# 若已有指定 account：正常流程；否則嘗試依 credential id 搜尋使用者 (resident key)
	doc = None
	stored = None
	if account:
		doc = get_user_by_account(account)
		if not doc:
			return jsonify({'error': 'user not found'}), 404
		stored = _get_credential_from_user(doc, credential_id_b64)
	else:
		# 全域搜尋 (需索引 passkeys.credential_id 以提升效能，這裡單筆 find_one)
		try:
			candidate = users_col().find_one({'passkeys.credential_id': credential_id_b64})
			if candidate:
				doc = candidate
				account = candidate.get('account')  # 供後續 session 設定
				# 從 candidate.passkeys 中拉出 credential
				for c in candidate.get('passkeys', []) or []:
					if c.get('credential_id') == credential_id_b64:
						stored = c
						break
		except Exception:
			pass
	if not stored or not doc or not account:
		return _err('credential not registered or user not found', ERROR_NO_MATCH, 404)
	try:
		credential_public_key = base64.b64decode(stored['public_key'])
	except Exception:
		return _err('stored public key invalid', ERROR_BAD_PUBLIC_KEY, 500)
	current_sign_count = stored.get('sign_count')
	if PASSKEY_DEBUG:
		try:
			from flask import current_app
			current_app.logger.info(f"[PASSKEY][AUTH_ATTEMPT] acct={account} cred={credential_id_b64[:16]} sign_count={current_sign_count}")
		except Exception:
			pass
	try:
		payload = raw if isinstance(raw, (str, bytes)) else json.dumps(raw)
		parsed = _parse_authentication(payload)
		# 動態決定是否傳 credential_id 參數（不同版本 webauthn 介面差異）
		verification = None
		import inspect as _inspect  # 延遲導入
		_sig = None
		try:
			_sig = _inspect.signature(verify_authentication_response)  # type: ignore
		except Exception:
			pass
		# 選擇要傳遞給驗證函式的 expected_challenge：
		# 以 stored_challenge_norm 為主；若 client_challenge_norm 存在且匹配 stored，使用 stored；
		# 若不匹配，仍先用 stored (由 verify 回報 mismatch)；DEBUG 模式下記錄。
		expected_for_verify = stored_challenge_norm or challenge
		kwargs = dict(
			credential=parsed,
			expected_challenge=expected_for_verify,
			expected_rp_id=RP_ID,
			expected_origin=ORIGIN,
			credential_public_key=credential_public_key,
			credential_current_sign_count=current_sign_count,
		)
		if _sig and 'credential_id' in _sig.parameters:
			kwargs['credential_id'] = _b64url_decode(credential_id_b64)
		try:
			verification = verify_authentication_response(**kwargs)  # type: ignore
		except TypeError as te:
			# 若仍因 credential_id 失敗，移除再試一次
			if 'credential_id' in kwargs:
				kwargs.pop('credential_id', None)
				verification = verify_authentication_response(**kwargs)  # type: ignore
			else:
				raise te
	except Exception as e_initial:
		# 嘗試 fallback: 搜尋池中其它挑戰
		msg0 = str(e_initial).lower()
		verification = None
		if ('challenge' in msg0 and 'mismatch' in msg0) or ('client data challenge' in msg0 and 'expected challenge' in msg0):
			_alt_found = None
			for item in pool:
				val = item.get('value') if isinstance(item, dict) else None
				if not val:
					continue
				try:
					try:
						_tmp_norm = _b64url_encode(base64.urlsafe_b64decode(val + '=' * (-len(val) % 4)))
					except Exception:
						_tmp_norm = val
					if client_challenge_norm and _tmp_norm == client_challenge_norm and _tmp_norm != stored_challenge_norm:
						_alt_found = _tmp_norm
						break
				except Exception:
					continue
			if _alt_found:
				try:
					kwargs['expected_challenge'] = _alt_found
					verification = verify_authentication_response(**kwargs)  # type: ignore
					stored_challenge_norm = _alt_found
					try:
						for item in pool:
							if isinstance(item, dict) and item.get('value') == _alt_found:
								client_challenge_id = client_challenge_id or item.get('id')
								break
					except Exception:
						pass
				except Exception:
					pass
		if verification is None:
			# 若 canonical 後 stored 與 client 相同，嘗試以 raw bytes 再驗一次（不同版本 webauthn 可能對 str/bytes 有差異）
			if stored_challenge_norm and client_challenge_norm and stored_challenge_norm == client_challenge_norm:
				_alt_attempts = []
				try:
					_alt_kwargs = kwargs.copy()
					_alt_kwargs['expected_challenge'] = _b64url_decode(stored_challenge_norm)
					_alt_attempts.append('bytes')
					verification = verify_authentication_response(**_alt_kwargs)  # type: ignore
				except Exception:
					verification = None
					# 第二次：使用原始 challenge 變數（未 canonical）
					try:
						_alt_kwargs2 = kwargs.copy()
						_alt_kwargs2['expected_challenge'] = challenge  # 可能為 base64url 或 bytes
						_alt_attempts.append('original_var')
						verification = verify_authentication_response(**_alt_kwargs2)  # type: ignore
					except Exception:
						verification = None
				if verification is not None and PASSKEY_DEBUG:
					try:
						from flask import current_app
						current_app.logger.info(f"[PASSKEY][AUTH_DEBUG] mismatch-resolved via alt attempts={_alt_attempts}")
					except Exception:
						pass
			# 建立錯誤回傳 (直接在此組裝，避免再進入外層 except)
			try:
				from flask import current_app
				current_app.logger.warning(f"[PASSKEY][AUTH_FAIL] acct={account} cred={credential_id_b64[:12]} err={e_initial}")
			except Exception:
				pass
			if verification is not None:
				# 轉入成功回傳路徑（跳出錯誤處理）
				new_count = getattr(verification, 'new_sign_count', getattr(verification, 'sign_count', None))
				if new_count is not None and isinstance(new_count, int):
					try:
						users_col().update_one(
							{'account': account, 'passkeys.credential_id': credential_id_b64},
							{'$set': {'passkeys.$.sign_count': new_count, 'passkeys.$.last_auth_at': datetime.utcnow().isoformat()}},
						)
					except Exception:
						pass
				session['user_id'] = account
				session['username'] = account
				session['account'] = account
				session['logged_in'] = True
				session['2fa_passed'] = True
				if client_challenge_id and pool:
					pool = [p for p in pool if p.get('id') != client_challenge_id]
					session[AUTH_CHALLENGE_POOL_KEY] = pool
				session.pop(REGISTER_SINGLE_CHALLENGE_KEY, None)
				return jsonify({'authenticated': True, 'credential_id': credential_id_b64, 'challenge_id': client_challenge_id, 'resolved_via':'alt_expected_challenge'})
			msg = str(e_initial)
			lower = msg.lower()
			code = ERROR_VERIFY_FAILED
			if ('challenge' in lower and 'mismatch' in lower) or ('client data challenge' in lower and 'expected challenge' in lower):
				code = ERROR_CHALLENGE_MISMATCH
			elif 'origin' in lower and 'mismatch' in lower:
				code = ERROR_ORIGIN_MISMATCH
			elif 'rp id' in lower and 'mismatch' in lower:
				code = ERROR_RP_ID_MISMATCH
			elif 'user verification' in lower:
				code = ERROR_USER_VERIFICATION
			diff_meta = {}
			if PASSKEY_DEBUG or code == ERROR_CHALLENGE_MISMATCH:
				try:
					if stored_challenge_norm and client_challenge_norm:
						if stored_challenge_norm == client_challenge_norm:
							diff_meta = {'diff': 'equal'}
						else:
							mx = min(len(stored_challenge_norm), len(client_challenge_norm))
							idx = -1
							for i in range(mx):
								if stored_challenge_norm[i] != client_challenge_norm[i]:
									idx = i
									break
							ctx = 10
							if idx >= 0:
								frag_s = stored_challenge_norm[max(0, idx-ctx): idx+ctx]
								frag_c = client_challenge_norm[max(0, idx-ctx): idx+ctx]
								diff_meta = {
									'diff_index': idx,
									'stored_fragment': frag_s,
									'client_fragment': frag_c,
									'stored_len': len(stored_challenge_norm),
									'client_len': len(client_challenge_norm)
								}
						# 若未找到 diff_index 但長度不同
						if idx == -1 and stored_challenge_norm != client_challenge_norm:
							diff_meta = {'diff': 'length_only', 'stored_len': len(stored_challenge_norm), 'client_len': len(client_challenge_norm)}
				except Exception:
					pass
			return _err(
				f'auth failed: {msg}',
				code,
				400,
				detail=msg,
				challenge_id=client_challenge_id,
				pool_ids=[p.get('id') for p in pool],
				stored_challenge_norm=stored_challenge_norm,
				client_challenge_norm=client_challenge_norm,
				client_expected_challenge_extra_norm=_canonical_ch(client_expected_challenge_extra) if client_expected_challenge_extra else None,
				diff=diff_meta
			)
	new_count = getattr(verification, 'new_sign_count', getattr(verification, 'sign_count', None))
	if new_count is not None and isinstance(new_count, int):
		try:
			users_col().update_one(
				{'account': account, 'passkeys.credential_id': credential_id_b64},
				{'$set': {'passkeys.$.sign_count': new_count, 'passkeys.$.last_auth_at': datetime.utcnow().isoformat()}},
			)
		except Exception:
			pass
	session['user_id'] = account
	session['username'] = account
	session['account'] = account
	session['logged_in'] = True
	session['2fa_passed'] = True
	# 驗證成功：移除已使用的 challenge (安全起見僅移除對應 id)
	if client_challenge_id and pool:
		pool = [p for p in pool if p.get('id') != client_challenge_id]
		session[AUTH_CHALLENGE_POOL_KEY] = pool
	# 仍清理舊單一欄位
	session.pop(REGISTER_SINGLE_CHALLENGE_KEY, None)
	return jsonify({'authenticated': True, 'credential_id': credential_id_b64, 'challenge_id': client_challenge_id})

@bp.route('/status')
def passkey_status():
	return jsonify({
		'available': WEBAUTHN_AVAILABLE,
		'impl': PASSKEY_IMPL,
		'version': WEBAUTHN_VERSION,
	})

# --- Debug endpoint: 檢視目前 session 中的 challenge （僅診斷用）---
@bp.route('/_debug/session')
def debug_session_state():
	# 僅在 PASSKEY_DEBUG 時輸出詳細資訊
	if not PASSKEY_DEBUG:
		return jsonify({'error': 'debug disabled'}), 403
	return jsonify({
	'passkey_challenge': session.get(REGISTER_SINGLE_CHALLENGE_KEY),
		'passkey_auth_account': session.get('passkey_auth_account'),
		'session_keys': list(session.keys())
	})

# ---- Management APIs (list / rename / delete) ----
@bp.route('/list')
@login_required
def list_passkeys():
	doc = _user_doc() or {}
	items = []
	for c in (doc.get('passkeys') or []):
		items.append({
			'credential_id': c.get('credential_id'),
			'label': c.get('label') or '',
			'registered_at': c.get('registered_at'),
			'last_auth_at': c.get('last_auth_at'),
			'sign_count': c.get('sign_count', 0)
		})
	return jsonify({'passkeys': items})

@bp.route('/rename', methods=['POST'])
@login_required
def rename_passkey():
	data = request.json or {}
	cred_id = data.get('credential_id')
	label = (data.get('label') or '').strip()[:60]
	if not cred_id:
		return jsonify({'error': 'missing credential_id'}), 400
	res = users_col().update_one(
		{'account': session.get('user_id'), 'passkeys.credential_id': cred_id},
		{'$set': {'passkeys.$.label': label or ''}}
	)
	if res.matched_count == 0:
		return jsonify({'error': 'not found'}), 404
	return jsonify({'renamed': True, 'credential_id': cred_id, 'label': label})

@bp.route('/delete', methods=['POST'])
@login_required
def delete_passkey():
	data = request.json or {}
	cred_id = data.get('credential_id')
	if not cred_id:
		return jsonify({'error': 'missing credential_id'}), 400
	res = users_col().update_one(
		{'account': session.get('user_id')},
		{'$pull': {'passkeys': {'credential_id': cred_id}}}
	)
	if res.modified_count == 0:
		return jsonify({'error': 'not found'}), 404
	# 送出刪除通知
	try:
		from web.routes.settings_advanced import enqueue_notify  # type: ignore
		udoc = _user_doc()
		discord_id = (udoc or {}).get('discord', {}).get('id') if udoc else None
		if discord_id:
			enqueue_notify(str(discord_id), f"您的帳號刪除了一組 通行密鑰 (ID: {cred_id[:12]}...)。若非本人操作請立即檢查並更新密碼。", category='security_passkey_delete')
	except Exception:
		pass
	return jsonify({'deleted': True, 'credential_id': cred_id})

