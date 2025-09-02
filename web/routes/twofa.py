from flask import Blueprint, request, session, jsonify, render_template, redirect, url_for
import pyotp, base64, qrcode, io, os
from datetime import datetime
from functools import wraps

try:
	from web.db_mongo import users_col, get_user_by_account
except Exception:
	from web.db_mongo import users_col, get_user_by_account  # type: ignore

try:  # pragma: no cover
	from web.security.crypto import encrypt_totp_secret, decrypt_totp_secret, EncryptionConfigError
except Exception:  # pragma: no cover
	try:
		from ..security.crypto import encrypt_totp_secret, decrypt_totp_secret, EncryptionConfigError  # type: ignore
	except Exception:
		encrypt_totp_secret = decrypt_totp_secret = None  # type: ignore
		class EncryptionConfigError(Exception): ...  # type: ignore

bp = Blueprint('twofa', __name__, url_prefix='/2fa')

def login_required(f):
	@wraps(f)
	def wrapper(*args, **kwargs):
		if 'user_id' not in session:
			return redirect(url_for('auth.login', message='請先登入'))
		return f(*args, **kwargs)
	return wrapper

def _user_doc():
	uid = session.get('user_id')
	if not uid:
		return None
	return get_user_by_account(str(uid))

def _extract_totp_secret(twofa: dict):
	if not isinstance(twofa, dict):
		return None
	if 'secret_enc' in twofa and decrypt_totp_secret:
		return decrypt_totp_secret(twofa.get('secret_enc'))
	return twofa.get('secret')  # legacy plaintext

@bp.route('/')
@login_required
def twofa_center():
	"""2FA 設定 / 登入驗證中心。
	若帶有 ?login=1 且使用者尚未通過 2FA，顯示登入驗證輸入框模式。
	"""
	doc = _user_doc() or {}
	twofa = doc.get('twofa', {}) if isinstance(doc, dict) else {}
	enabled = bool(twofa.get('secret') or twofa.get('secret_enc'))
	login_mode = request.args.get('login') == '1' and (not session.get('2fa_passed')) and enabled
	return render_template('account/2FA.html', enabled=enabled, doc=doc, login_mode=login_mode)

@bp.route('/status')
@login_required
def status():
	doc = _user_doc() or {}
	twofa = doc.get('twofa', {}) if isinstance(doc, dict) else {}
	enabled = bool(twofa.get('secret') or twofa.get('secret_enc'))
	encryption_configured = bool(encrypt_totp_secret) and bool(os.getenv('TWOFA_FERNET_KEY'))
	return jsonify({
		'enabled': enabled,
		'last_verified': twofa.get('last_verified'),
		'encryption_configured': encryption_configured
	})

@bp.route('/init', methods=['POST'])
@login_required
def init_2fa():
	doc = _user_doc()
	if not doc:
		return jsonify({'error': 'user not found'}), 404
	if doc.get('twofa', {}).get('secret') or doc.get('twofa', {}).get('secret_enc'):
		return jsonify({'error': '已啟用'}), 400
	init_count = session.get('2fa_init_count', 0)
	if init_count > 10:
		return jsonify({'error': '初始化次數過多，請稍後再試'}), 429
	secret = pyotp.random_base32()
	account = (doc.get('account') or session.get('user_id'))[:64]
	issuer = 'ChatCafeBot'
	try:
		otp_uri = pyotp.totp.TOTP(secret).provisioning_uri(name=account, issuer_name=issuer)
	except Exception:
		return jsonify({'error': '產生 OTP URI 失敗'}), 500
	qr = qrcode.QRCode(version=1, box_size=6, border=2)
	qr.add_data(otp_uri)
	qr.make(fit=True)
	img = qr.make_image(fill_color='black', back_color='white')
	buf = io.BytesIO()
	img.save(buf, format='PNG')
	b64 = base64.b64encode(buf.getvalue()).decode()
	session['2fa_pending_secret'] = secret
	session['2fa_init_count'] = init_count + 1
	return jsonify({'otp_uri': otp_uri, 'qr_png_base64': b64})

@bp.route('/enable', methods=['POST'])
@login_required
def enable():
	body = request.json if request.is_json else None
	code = (body or {}).get('code') or request.form.get('code') or ''
	code = str(code).strip()
	if not code or not code.isdigit() or len(code) not in (6, 8):
		return jsonify({'error': '驗證碼格式錯誤'}), 400
	secret = session.get('2fa_pending_secret')
	if not secret:
		return jsonify({'error': '缺少初始化'}), 400
	totp = pyotp.TOTP(secret)
	attempts = session.get('2fa_enable_attempts', 0)
	if attempts > 5:
		return jsonify({'error': '嘗試次數過多，請重新初始化'}), 429
	if not totp.verify(code, valid_window=1):
		session['2fa_enable_attempts'] = attempts + 1
		return jsonify({'error': '驗證碼不正確'}), 400
	twofa_record = {
		'enabled_at': datetime.utcnow().isoformat(),
		'last_verified': datetime.utcnow().isoformat()
	}
	if encrypt_totp_secret:
		try:
			twofa_record['secret_enc'] = encrypt_totp_secret(secret)
		except EncryptionConfigError as e:
			return jsonify({'error': f'加密設定缺失: {e}'}), 500
		except Exception:
			return jsonify({'error': '加密失敗'}), 500
	else:
		twofa_record['secret'] = secret
	users_col().update_one({'account': session.get('user_id')}, {'$set': {'twofa': twofa_record}})
	session.pop('2fa_pending_secret', None)
	session.pop('2fa_enable_attempts', None)
	session['2fa_passed'] = True
	# 2FA 啟用通知
	try:
		from web.routes.settings_advanced import enqueue_notify  # type: ignore
		doc2 = _user_doc() or {}
		discord_id = (doc2.get('discord') or {}).get('id') if isinstance(doc2, dict) else None
		if discord_id:
			enqueue_notify(str(discord_id), "您的帳號已啟用 2FA。若非本人操作請立即檢查。", category='security_2fa_enable')
	except Exception:
		pass
	return jsonify({'enabled': True})

@bp.route('/verify', methods=['POST'])
def verify_login():
	if 'user_id' not in session:
		return jsonify({'error': '未登入'}), 401
	if session.get('2fa_passed'):
		return jsonify({'message': '已通過'}), 200
	body = request.json if request.is_json else None
	code = (body or {}).get('code') or request.form.get('code') or ''
	code = str(code).strip()
	doc = _user_doc()
	twofa = (doc or {}).get('twofa', {})
	if not doc or not (twofa.get('secret') or twofa.get('secret_enc')):
		session['2fa_passed'] = True
		return jsonify({'message': '未啟用 2FA，自動通過'})
	if not code or not code.isdigit() or len(code) not in (6, 8):
		return jsonify({'error': '驗證碼格式錯誤'}), 400
	v_attempts = session.get('2fa_verify_attempts', 0)
	if v_attempts > 10:
		return jsonify({'error': '嘗試過多，請稍後再試'}), 429
	secret_val = _extract_totp_secret(twofa)
	if not secret_val:
		return jsonify({'error': '無法取得密鑰'}), 500
	totp = pyotp.TOTP(secret_val)
	if not totp.verify(code, valid_window=1):
		session['2fa_verify_attempts'] = v_attempts + 1
		return jsonify({'error': '驗證碼錯誤'}), 400
	users_col().update_one({'account': doc.get('account')}, {'$set': {'twofa.last_verified': datetime.utcnow().isoformat()}})
	session['2fa_passed'] = True
	# 標記為完全登入：若存在 pending_* 則轉正
	if session.get('requires_2fa'):
		# 將 pending 欄位升級為正式登入狀態
		if 'user_id' not in session and session.get('pending_user_id'):
			session['user_id'] = session.pop('pending_user_id', None)
			session['username'] = session.pop('pending_username', session.get('user_id'))
			session['account'] = session.pop('pending_account', session.get('user_id'))
			if session.get('pending_is_admin') is not None:
				session['is_admin'] = session.pop('pending_is_admin')
		session['logged_in'] = True
		session['requires_2fa'] = False
	session.pop('2fa_verify_attempts', None)
	return jsonify({'message': '2FA 驗證成功'})

@bp.route('/disable', methods=['POST'])
@login_required
def disable():
	doc = _user_doc()
	twofa = (doc or {}).get('twofa', {})
	if not doc or not (twofa.get('secret') or twofa.get('secret_enc')):
		return jsonify({'error': '尚未啟用'}), 400
	body = request.json if request.is_json else None
	code = (body or {}).get('code') or request.form.get('code') or ''
	code = str(code).strip()
	if not code.isdigit():
		return jsonify({'error': '驗證碼格式錯誤'}), 400
	secret_val = _extract_totp_secret(twofa)
	if not secret_val:
		return jsonify({'error': '無法取得密鑰'}), 500
	totp = pyotp.TOTP(secret_val)
	d_attempts = session.get('2fa_disable_attempts', 0)
	if d_attempts > 5:
		return jsonify({'error': '嘗試過多，請稍後再試'}), 429
	if not totp.verify(code, valid_window=1):
		session['2fa_disable_attempts'] = d_attempts + 1
		return jsonify({'error': '驗證碼不正確'}), 400
	users_col().update_one({'account': doc.get('account')}, {'$unset': {'twofa': 1}})
	session.pop('2fa_passed', None)
	session.pop('2fa_disable_attempts', None)
	# 2FA 停用通知
	try:
		from web.routes.settings_advanced import enqueue_notify  # type: ignore
		discord_id = (doc.get('discord') or {}).get('id') if isinstance(doc, dict) else None
		if discord_id:
			enqueue_notify(str(discord_id), "您的帳號已停用 2FA。若非本人操作請立即重新啟用並檢查安全性。", category='security_2fa_disable')
	except Exception:
		pass
	return jsonify({'disabled': True})
