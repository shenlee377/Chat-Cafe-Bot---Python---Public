import os
import re
import json
from datetime import datetime
from flask import Blueprint, render_template, request, redirect, url_for, session, jsonify
from pathlib import Path
import logging
import requests
from config import Config
import socket
import time
import qrcode
import io

# Setup basics early so helper can log
ROOT = Path(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
KEY_FILE = ROOT / 'payment' / 'key.txt'
web_logger = logging.getLogger('web_app')
try:
	from shared_config import queue_update
except Exception:  # pragma: no cover
	def queue_update(*a, **k):
		pass

bp = Blueprint('icashpay', __name__, url_prefix='/pay')

# Crypto & utility imports (restored after refactor)
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.backends import default_backend
import base64 as _b64
import urllib.parse as up
from collections import OrderedDict

# Mongo helpers (tolerant import)
try:
	from web.db_mongo import record_payment, update_payment_status
except Exception:  # pragma: no cover
	def record_payment(*a, **k):
		return None
	def update_payment_status(*a, **k):
		return None
def parse_key_file():
	"""解析 payment/key.txt (容錯強化)。

	允許：
	- 區塊後無空白行 (舊 regex 需空行)
	- 檔案末尾直接結束
	- Inline 值或換行 PEM 區塊
	- 以環境變數補值 (ICASH_MID / ICASH_AES_KEY / ICASH_AES_IV / ICASH_AES_KEY_ID)

	回傳 dict: { mid, client_pub, client_priv, server_pub, aes_id, aes_key, aes_iv }
	"""
	result = { 'mid': None,'client_pub': None,'client_priv': None,'server_pub': None,'aes_id': None,'aes_key': None,'aes_iv': None }

	text = ''
	if KEY_FILE.exists():
		try:
			text = KEY_FILE.read_text(encoding='utf-8', errors='ignore')
		except Exception as e:  # pragma: no cover
			web_logger.error(f'read key file error: {e}')
	else:
		web_logger.warning(f'iCashPay key file not found: {KEY_FILE}')

	# 通用 strip + 註解處理
	def _strip(val: str | None):
		if not val:
			return None
		val = re.split(r'\s//|\s#', val, 1)[0] if re.search(r'\s//|\s#', val) else val
		val = re.split(r'\s*(?:\/\/|#)', val, 1)[0]
		return val.strip()

	# 簡單欄位 (允許行尾，允許無結尾空行)
	def grab_simple(label):
		m = re.search(rf"^\[{re.escape(label)}\]\s*=\s*(.+?)(?:\r?\n\r?\n|\r?\n$|$)", text, re.M | re.S)
		return _strip(m.group(1)) if m else None

	result['mid'] = grab_simple('MID')
	result['aes_id'] = grab_simple('AES Key ID')
	result['aes_key'] = grab_simple('AES Key')
	result['aes_iv'] = grab_simple('AES IV')

	# PEM 區塊：允許檔尾結束，不強制再跟空白行
	def grab_pem(label):
		m = re.search(rf"^\[{re.escape(label)}\]\s*=\s*\n+(-+BEGIN [^-]+-+\n[\s\S]*?-+END [^-]+-+)(?:\r?\n|$)", text, re.M)
		return m.group(1).strip() if m else None

	result['client_pub'] = grab_pem('Client Public Key')
	result['client_priv'] = grab_pem('Client Private Key')
	result['server_pub'] = grab_pem('Server Public Key')

	# 正規化 AES Key ID
	if result['aes_id']:
		clean_id = re.sub(r'[^0-9A-Za-z_-]', '', result['aes_id'])
		if clean_id != result['aes_id']:
			web_logger.warning(f'AES Key ID sanitized from {result["aes_id"]} to {clean_id}')
		result['aes_id'] = clean_id

	# 環境變數後備
	result['mid'] = result['mid'] or os.getenv('ICASH_MID')
	result['aes_key'] = result['aes_key'] or os.getenv('ICASH_AES_KEY')
	result['aes_iv'] = result['aes_iv'] or os.getenv('ICASH_AES_IV')
	result['aes_id'] = result['aes_id'] or os.getenv('ICASH_AES_KEY_ID')

	missing = [k for k,v in result.items() if not v]
	if missing:
		web_logger.warning(f'[iCashPay] Missing fields after parse/env fallback: {", ".join(missing)}')

	return result


def _mask(val: str, head: int = 4, tail: int = 4):
	if not val:
		return None
	if len(val) <= head + tail:
		return '*' * len(val)
	return f"{val[:head]}...{val[-tail:]}"


@bp.route('/icashpay/debug', methods=['GET'])
def icashpay_debug():
	"""診斷 iCashPay 設定與金鑰解析狀態（不洩露實際敏感值）。"""
	try:
		keys = parse_key_file()
		raw_env = os.getenv('ICASH_PAY_ORDER_URL')
		attr_val = getattr(Config, 'ICASH_PAY_ORDER_URL', '')
		order_url = None
		for cand in [raw_env, attr_val, 'https://payment.icashpay.com.tw/api/order']:
			if cand and str(cand).strip():
				order_url = str(cand).strip()
				break
		missing = [k for k, v in keys.items() if not v]
		resp = {
			'order_url_configured': bool(order_url),
			'order_url': order_url,
			'raw_env': raw_env,
			'config_attr': attr_val,
			'key_file_exists': KEY_FILE.exists(),
			'missing_fields': missing,
			'keys_masked': {
				'mid': _mask(keys.get('mid'), 3, 2) if keys.get('mid') else None,
				'aes_id_present': bool(keys.get('aes_id')),
				'aes_key_length': len(keys.get('aes_key')) if keys.get('aes_key') else 0,
				'aes_iv_length': len(keys.get('aes_iv')) if keys.get('aes_iv') else 0,
				'client_pub_present': bool(keys.get('client_pub')),
				'client_priv_present': bool(keys.get('client_priv')),
				'server_pub_present': bool(keys.get('server_pub')),
			},
			'status': 'ready' if order_url and not missing else 'incomplete'
		}
		return jsonify(resp)
	except Exception as e:
		web_logger.error(f'iCashPay debug error: {e}')
		return jsonify({'error': str(e)}), 500


@bp.route('/icashpay/diag', methods=['GET'])
def icashpay_network_diag():
	"""DNS 與連線診斷：檢查 sandbox / 正式域名解析與 TCP 連接。"""
	target = (os.getenv('ICASH_PAY_ORDER_URL') or getattr(Config, 'ICASH_PAY_ORDER_URL', '') or 'https://payment.icashpay.com.tw/api/order').strip()
	parsed = up.urlparse(target)
	host = parsed.hostname
	port = parsed.port or 443
	result = {
		'target_url': target,
		'host': host,
		'port': port,
		'dns': {},
		'tcp_connect': None,
		'remarks': []
	}
	try:
		start = time.time()
		addrs = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
		elapsed = (time.time() - start) * 1000
		result['dns'] = {
			'records': list({f"{a[4][0]}" for a in addrs}),
			'count': len(addrs),
			'elapsed_ms': round(elapsed, 2)
		}
	except Exception as de:
		result['dns_error'] = str(de)
		result['remarks'].append('DNS 解析失敗，無法連線外部 iCashPay；可暫用模擬模式 ICASH_PAY_SIMULATE=true')
	if result.get('dns'):
		try:
			s = socket.create_connection((host, port), timeout=5)
			s.close()
			result['tcp_connect'] = True
		except Exception as ce:
			result['tcp_connect'] = False
			result['tcp_error'] = str(ce)
			result['remarks'].append('TCP 連線失敗，可能被平台阻擋或無外網權限')
	return jsonify(result)


@bp.route('/icashpay', methods=['GET'])
def donate_page():
	"""顯示贊助頁面。允許快速選金額與自訂金額。"""
	# 可選：需登入/Discord 綁定時開啟下行
	# if 'user_id' not in session:
	#     return redirect(url_for('auth.login', message='請先登入以贊助'))
	return render_template('pay/icashpay.html')


@bp.route('/', methods=['GET'])
def pay_index():
	"""付款方式選擇首頁：讓使用者先挑選支付管道再進入各自頁面。"""
	# 偵測 PayPal 是否可用（僅簡單檢查必要環境變數是否存在）
	paypal_enabled = bool(os.getenv('PAYPAL_CLIENT_ID') and os.getenv('PAYPAL_CLIENT_SECRET'))
	# 傳入 PayUNI 相關環境變數給模板供判斷（避免暴露其他不相關 env）
	payuni_env = {k: v for k, v in os.environ.items() if k.startswith('PAYUNI_')}
	return render_template('pay/index.html', paypal_enabled=paypal_enabled, env=payuni_env)


@bp.route('/icashpay/create', methods=['POST'])
def create_order():
	data = request.form or request.json or {}
	amount = int(str(data.get('amount', '0')) or '0')
	if amount <= 0:
		return jsonify({'ok': False, 'message': 'Amount must be greater than 0'}), 400

	user_account = session.get('user_id') or session.get('username') or 'guest'
	discord_id = session.get('discord_id')

	# 建立訂單號（簡單示例）
	order_no = f"ICP{datetime.now().strftime('%Y%m%d%H%M%S')}{str(discord_id or '')[-4:]:0>4}"

	# Mongo 建立 / upsert 訂單
	try:
		record_payment('icashpay', str(discord_id) if discord_id else str(user_account), amount, 'created', order_no=order_no, user_account=str(user_account), raw_request={'form': data})
	except Exception as _e:  # pragma: no cover
		web_logger.warning(f'Mongo record_payment failed (create_order): {_e}')

	# 讀取金鑰與端點（帶 fallback 與金鑰檢查）
	keys = parse_key_file()
	raw_env = os.getenv('ICASH_PAY_ORDER_URL')
	attr_val = getattr(Config, 'ICASH_PAY_ORDER_URL', '')
	candidates = [raw_env, attr_val, 'https://payment.icashpay.com.tw/api/order']
	order_url = None
	for cand in candidates:
		if cand and str(cand).strip():
			order_url = str(cand).strip()
			break
	if not order_url:
		web_logger.error('ICASH_PAY_ORDER_URL not configured')
		return jsonify({
			'ok': False,
			'message': 'ICASH_PAY_ORDER_URL not configured. Please set in environment variables.',
			'debug': {'raw_env': raw_env, 'config_attr': attr_val}
		}), 500
	critical = ['mid', 'aes_key', 'aes_iv', 'client_priv', 'server_pub']
	missing = [k for k in critical if not keys.get(k)]
	if missing:
		return jsonify({
			'ok': False,
			'message': f'Key file missing required fields: {", ".join(missing)}',
			'hint': 'Please check payment/key.txt format and field names ([MID] / [AES Key] / [AES IV] / Client Private/Public / Server Public)'
		}), 500

	payload = {
		'mid': keys.get('mid'),
		'orderNo': order_no,
		'amount': amount,
		'currency': 'TWD',
		'itemName': 'Donation',
		'description': 'Chat-Cafe Donation',
		'returnUrl': url_for('icashpay.return_page', _external=True),
		'notifyUrl': url_for('icashpay.notify', _external=True),
	}
	config = Config()
	simulate = os.getenv('ICASH_PAY_SIMULATE', str(getattr(config, 'ICASH_PAY_SIMULATE', False))).lower() in ('1','true','yes','on')
	if simulate:
		fake_url = f"https://simulate.icashpay.local/pay/{order_no}"
		try:
			update_payment_status('icashpay', order_no, 'created', raw_provider={'pay_url': fake_url})
		except Exception as _e:
			web_logger.debug(f'Mongo update simulate pay_url failed: {_e}')
		web_logger.warning('ICashPay simulation mode: generating fake pay_url and redirecting to QR page.')
		return redirect(url_for('icashpay.order_qr', order_no=order_no))

	try:
		cipher_b64 = aes_encrypt(json.dumps(payload, ensure_ascii=True), keys['aes_key'], keys['aes_iv'])
		signature = rsa_sign(cipher_b64.encode('utf-8'), keys['client_priv'])

		headers = {
			'Content-Type': 'application/json',
			'X-iCP-EncKeyID': keys.get('aes_id') or '',
			'X-iCP-Signature': signature,
		}

		# 檢查與清理可能含有非 Latin-1 字元的 header 值（requests/urllib3 會用 latin-1 編碼）
		problematic_headers = {}
		for hk, hv in list(headers.items()):
			if hv is None:
				headers[hk] = ''
				continue
			try:
				# 若能成功以 latin-1 編碼則無問題
				hv.encode('latin-1')
			except UnicodeEncodeError as ue:
				# 記錄原始值並嘗試清理（移除不可編碼字元）
				clean = ''.join(ch for ch in hv if ord(ch) < 256)
				problematic_headers[hk] = {'original': hv, 'cleaned': clean, 'error': str(ue)}
				headers[hk] = clean
		if problematic_headers:
			web_logger.warning(f'iCashPay header sanitized (non Latin-1 chars removed): {problematic_headers}')

		body = {'data': cipher_b64}

		# 額外記錄除錯資訊（不含敏感私鑰）
		debug_context = {
			'order_url': order_url,
			'headers_repr': {k: repr(v) for k, v in headers.items()},
			'payload_keys': list(payload.keys()),
			'problematic_headers': problematic_headers,
		}
		web_logger.debug(f'iCashPay create_order request debug: {json.dumps(debug_context, ensure_ascii=False)}')

		# 發送主請求
		resp = requests.post(order_url, headers={**headers, 'Accept': 'application/json', 'User-Agent': 'Mozilla/5.0 (PaymentClient/1.0)'}, json=body, timeout=20)
		resp.raise_for_status()
		ct_header = resp.headers.get('Content-Type','')
		resp_json = {}
		resp_text = None
		if ct_header.startswith('application/json'):
			try:
				resp_json = resp.json()
			except Exception as jr:
				resp_text = resp.text[:1000]
		else:
			resp_text = resp.text[:1000]

		# Parse response: usually returns encrypted data
		pay_url = None
		decrypted_plain = None
		if 'data' in resp_json:
			plat_sig = resp.headers.get('X-iCP-Signature')
			if plat_sig and not rsa_verify(resp_json['data'].encode('utf-8'), plat_sig, keys['server_pub']):
				web_logger.error('iCashPay response signature verification failed')
				raise ValueError('Invalid platform signature')
			try:
				decrypted_plain = aes_decrypt(resp_json['data'], keys['aes_key'], keys['aes_iv'])
				plain = json.loads(decrypted_plain)
				pay_url = plain.get('payUrl') or plain.get('redirectUrl') or plain.get('paymentUrl')
			except Exception as de:
				web_logger.error(f'iCashPay decrypt/parse error: {de}')
		else:
			pay_url = resp_json.get('payUrl') or resp_json.get('redirectUrl') or resp_json.get('paymentUrl')

		# Heuristic: try to find any http(s) URL if standard keys absent
		if not pay_url:
			search_space = ''
			try:
				search_space += resp.text
			except Exception:
				pass
			if decrypted_plain:
				search_space += '\n' + decrypted_plain
			m = re.search(r"https?://[\w\-./?=&%#:@]+", search_space)
			if m:
				pay_url = m.group(0)
				web_logger.warning(f'iCashPay pay_url recovered heuristically: {pay_url}')

		# Always store raw provider response for later diagnostics
		try:
			stored_obj = {
				'pay_url': pay_url,
				'raw_resp': resp_json,
				'raw_text': resp_text,
				'decrypted': decrypted_plain,
				'status_code': resp.status_code,
				'content_type': ct_header,
				'resp_headers': {k: v for k, v in list(resp.headers.items())[:25]}  # limit size
			}
			try:
				update_payment_status('icashpay', order_no, 'created', raw_provider=stored_obj)
			except Exception as _e:  # pragma: no cover
				web_logger.debug(f'Mongo update_payment_status skipped: {_e}')
		except Exception as ue:
			web_logger.error(f'Failed to save iCashPay response: {ue}')

		# 若仍無 pay_url，檢查是否為未授權路徑訊息，嘗試替代端點
		if not pay_url and ((resp_text and '未授權' in resp_text) or any('未授權' in str(v) for v in resp_json.values() if isinstance(v, str))):
			# 允許用環境變數自訂測試端點，逗號分隔
			env_alt = os.getenv('ICASH_PAY_ALT_ENDPOINTS','')
			alt_paths = [p.strip() for p in env_alt.split(',') if p.strip()] or [
				'/api/order/create',
				'/api/v1/order',
				'/api/v1/order/create',
				'/gateway/api/order',
				'/gateway/api/v1/order'
			]
			parsed = up.urlparse(order_url)
			base_origin = f"{parsed.scheme}://{parsed.netloc}"
			for path in alt_paths:
				alt_url = base_origin + path
				try:
					web_logger.warning(f'iCashPay retry alternate endpoint: {alt_url}')
					alt_resp = requests.post(alt_url, headers={**headers, 'Accept': 'application/json', 'User-Agent': 'Mozilla/5.0 (PaymentClient/1.0)'}, json=body, timeout=15)
					alt_ct = alt_resp.headers.get('Content-Type','')
					alt_json = {}
					alt_text = None
					if alt_ct.startswith('application/json'):
						try:
							alt_json = alt_resp.json()
						except Exception:
							alt_text = alt_resp.text[:800]
					else:
						alt_text = alt_resp.text[:800]
					alt_plain = None
					alt_pay_url = None
					if 'data' in alt_json:
						plat_sig2 = alt_resp.headers.get('X-iCP-Signature')
						if plat_sig2 and not rsa_verify(alt_json['data'].encode('utf-8'), plat_sig2, keys['server_pub']):
							web_logger.error('iCashPay alt endpoint signature verify failed')
						else:
							try:
								alt_plain = aes_decrypt(alt_json['data'], keys['aes_key'], keys['aes_iv'])
								alt_plain_obj = json.loads(alt_plain)
								alt_pay_url = alt_plain_obj.get('payUrl') or alt_plain_obj.get('redirectUrl') or alt_plain_obj.get('paymentUrl')
							except Exception as ae:
								web_logger.error(f'iCashPay alt decrypt error: {ae}')
					else:
						alt_pay_url = alt_json.get('payUrl') or alt_json.get('redirectUrl') or alt_json.get('paymentUrl')
					if not alt_pay_url and alt_plain:
						m2 = re.search(r"https?://[\w\-./?=&%#:@]+", alt_plain)
						if m2:
							alt_pay_url = m2.group(0)
					if alt_pay_url:
						pay_url = alt_pay_url
						stored_obj['alt_attempt'] = {
							'endpoint': alt_url,
							'status_code': alt_resp.status_code,
							'content_type': alt_ct
						}
						break
					else:
						stored_obj.setdefault('alt_attempts', []).append({
							'endpoint': alt_url,
							'status_code': alt_resp.status_code,
							'content_type': alt_ct,
							'body_snip': alt_text[:160] if alt_text else None
						})
				except Exception as ar:
					stored_obj.setdefault('alt_attempt_errors', []).append({'endpoint': alt_url, 'error': str(ar)})
			# 更新儲存（如有）
			try:
				update_payment_status('icashpay', order_no, 'created', alt_attempt=stored_obj.get('alt_attempt'), alt_attempts=stored_obj.get('alt_attempts'), alt_errors=stored_obj.get('alt_attempt_errors'))
			except Exception:
				pass

		if not pay_url:
			web_logger.error(f'iCashPay order created but no payment link received (stored for diagnostics). order_no={order_no}')
			return redirect(url_for('icashpay.order_qr', order_no=order_no, diagnostic=1))

		return redirect(url_for('icashpay.order_qr', order_no=order_no))
	except Exception as e:
		# 攔截特定 latin-1 編碼錯誤，提供更明確指引
		if isinstance(e, UnicodeEncodeError):
			web_logger.error(f'iCashPay order creation Unicode header error: {e}. 請檢查 key.txt 中 AES Key ID 是否含有非 ASCII/Latin-1 字元，或環境變數 ICASH_PAY_ORDER_URL 是否含有全形字元。')
		else:
			web_logger.error(f'iCashPay order creation error: {e}')
		# Auto suggest simulation mode for DNS resolution issues
		if 'NameResolutionError' in str(e) or 'Failed to resolve' in str(e):
			return jsonify({
				'ok': False,
				'message': f'iCashPay order creation error (DNS issue): {str(e)}',
				'advice': 'Cannot resolve iCashPay domain. Please check DNS/network or set ICASH_PAY_SIMULATE=true for testing.',
				'diag_endpoint': url_for('icashpay.icashpay_network_diag', _external=True)
			}), 502
		return jsonify({'ok': False, 'message': f'iCashPay order creation error: {str(e)}', 'unicode_header_hint': '若為 UnicodeEncodeError，請確保 key.txt 內 [AES Key ID] 僅使用英數或將其留空（平台若允許）'}), 500


# Removed simulation redirect flow, now redirects to real iCashPay payment page


## Removed: simulation callback deprecated, please use /pay/icashpay/notify and /pay/icashpay/return


@bp.route('/icashpay/notify', methods=['POST'])
def notify():
	"""iCashPay S2S 通知：僅使用 Mongo 更新 (SQLite 已移除)。"""
	keys = parse_key_file()
	enc_key_id = request.headers.get('X-iCP-EncKeyID')
	signature = request.headers.get('X-iCP-Signature')
	data_json = request.get_json(silent=True) or {}
	enc_data = data_json.get('data')

	if not enc_data:
		return jsonify({'ok': False, 'message': 'missing data'}), 400

	try:
		# Verify signature (with platform public key for data validation)
		if signature and not rsa_verify(enc_data.encode('utf-8'), signature, keys['server_pub']):
			web_logger.error('iCashPay notification signature verification failed')
			return jsonify({'ok': False, 'message': 'bad signature'}), 400

		# Decrypt content
		plain = json.loads(aes_decrypt(enc_data, keys['aes_key'], keys['aes_iv']))
		order_no = plain.get('orderNo')
		amount = int(plain.get('amount') or 0)
		trade_status = (plain.get('status') or '').lower()  # e.g. SUCCESS/FAIL

		new_status = 'paid' if trade_status in ('success', 'paid', 'pay_success') else 'failed'

		mongo_doc = None
		try:
			mongo_doc = update_payment_status('icashpay', order_no, new_status, notification=plain)
		except Exception as _e:  # pragma: no cover
			web_logger.debug(f'Mongo update_payment_status (notify) failed: {_e}')
		if mongo_doc:
			try:
				queue_update({
					'type': 'icashpay_payment',
					'order_no': order_no,
					'user_account': (mongo_doc.get('meta') or {}).get('user_account'),
					'discord_id': mongo_doc.get('user_id'),
					'amount': mongo_doc.get('amount'),
					'status': new_status,
					'gateway': 'icashpay',
					'timestamp': datetime.now().isoformat(),
				})
			except Exception:
				pass

		return jsonify({'ok': True})
	except Exception as e:
		web_logger.error(f'iCashPay notification processing error: {e}')
		return jsonify({'ok': False}), 500


@bp.route('/icashpay/return', methods=['GET', 'POST'])
def return_page():
	"""User browser return page: can verify signature + decrypt (if data provided), or show result by order_no"""
	try:
		data = request.values.get('data')
		if data:
			# If data is provided, attempt to decrypt and display
			keys = parse_key_file()
			try:
				plain = json.loads(aes_decrypt(data, keys['aes_key'], keys['aes_iv']))
				order_no = plain.get('orderNo')
				if order_no:
					return redirect(url_for('icashpay.payment_status', order_no=order_no))
			except Exception:
				pass
		# fallback by order_no
		order_no = request.values.get('order_no')
		if order_no:
			return redirect(url_for('icashpay.payment_status', order_no=order_no))
		return redirect(url_for('icashpay.donate_page'))
	except Exception:
		return redirect(url_for('icashpay.donate_page'))


# === Encryption/Decryption & Signature Tools ===
def _normalize_key_iv(key_str: str, iv_str: str):
	key = key_str.encode('utf-8')
	iv = iv_str.encode('utf-8')
	# Conservative handling: pad with 0 on right if insufficient length; truncate if excessive
	if len(key) not in (16, 24, 32):
		key = (key + b'\x00' * 32)[:32]
	if len(iv) != 16:
		iv = (iv + b'\x00' * 16)[:16]
	return key, iv


def aes_encrypt(plain_text: str, key_str: str, iv_str: str) -> str:
	key, iv = _normalize_key_iv(key_str, iv_str)
	# PKCS7 padding
	bs = 16
	data = plain_text.encode('utf-8')
	pad_len = bs - (len(data) % bs)
	data += bytes([pad_len]) * pad_len

	cipher = Cipher(algorithms.AES(key), modes.CBC(iv), backend=default_backend())
	enc = cipher.encryptor()
	ct = enc.update(data) + enc.finalize()
	return _b64.b64encode(ct).decode('utf-8')


def aes_decrypt(cipher_b64: str, key_str: str, iv_str: str) -> str:
	key, iv = _normalize_key_iv(key_str, iv_str)
	ct = _b64.b64decode(cipher_b64)
	cipher = Cipher(algorithms.AES(key), modes.CBC(iv), backend=default_backend())
	dec = cipher.decryptor()
	data = dec.update(ct) + dec.finalize()
	# remove PKCS7 padding
	pad_len = data[-1]
	data = data[:-pad_len]
	return data.decode('utf-8')


def rsa_sign(data_bytes: bytes, private_pem: str) -> str:
	if not private_pem:
		raise ValueError('missing client private key')
	private_key = serialization.load_pem_private_key(private_pem.encode('utf-8'), password=None, backend=default_backend())
	sig = private_key.sign(
		data_bytes,
		padding.PKCS1v15(),
		hashes.SHA256(),
	)
	return _b64.b64encode(sig).decode('utf-8')


def rsa_verify(data_bytes: bytes, signature_b64: str, public_pem: str) -> bool:
	if not public_pem or not signature_b64:
		return False
	try:
		public_key = serialization.load_pem_public_key(public_pem.encode('utf-8'), backend=default_backend())
		public_key.verify(
			_b64.b64decode(signature_b64),
			data_bytes,
			padding.PKCS1v15(),
			hashes.SHA256(),
		)
		return True
	except Exception:
		return False


@bp.route('/icashpay/probe', methods=['GET'])
def endpoint_probe():
	"""嘗試探測可能有效的 iCashPay 下單端點，協助找出 403 阻擋問題來源。

	Query 參數：
	  base (可選) - 自訂基底，例如 https://payment.icashpay.com.tw
	  paths (可選) - 逗號分隔附加路徑列表
	"""
	base = request.args.get('base') or (os.getenv('ICASH_PAY_ORDER_URL') or getattr(Config, 'ICASH_PAY_ORDER_URL', '') or 'https://payment.icashpay.com.tw/api/order')
	base = base.strip()
	parsed = up.urlparse(base)
	base_origin = f"{parsed.scheme}://{parsed.netloc}" if parsed.netloc else base

	default_paths = [
		'/api/order',
		'/api/order/create',
		'/api/v1/order',
		'/api/v1/order/create',
		'/gateway/api/order',
		'/gateway/api/v1/order',
	]
	custom_paths = []
	if request.args.get('paths'):
		custom_paths = [p.strip() for p in request.args.get('paths','').split(',') if p.strip()]
	paths = list(OrderedDict.fromkeys(custom_paths + default_paths))

	results = []
	for path in paths:
		url = base_origin + path
		try:
			resp = requests.options(url, timeout=8)
			results.append({'url': url, 'method': 'OPTIONS', 'status': resp.status_code, 'content_type': resp.headers.get('Content-Type',''), 'length': int(resp.headers.get('Content-Length') or 0)})
		except Exception as e:
			results.append({'url': url, 'method': 'OPTIONS', 'error': str(e)})
		try:
			resp2 = requests.get(url, timeout=8)
			text_snip = ''
			try:
				text_snip = resp2.text[:160]
			except Exception:
				pass
			results.append({'url': url, 'method': 'GET', 'status': resp2.status_code, 'content_type': resp2.headers.get('Content-Type',''), 'snippet': text_snip})
		except Exception as e2:
			results.append({'url': url, 'method': 'GET', 'error': str(e2)})

	return jsonify({
		'base_origin': base_origin,
		'paths_tested': len(paths),
		'results': results,
		'advice': '尋找回應非 403/阻擋 或有 JSON 結構之端點；必要時諮詢 iCashPay 確認最新下單 URL 與是否需白名單來源 IP。'
	})
	try:
		public_key = serialization.load_pem_public_key(public_pem.encode('utf-8'), backend=default_backend())
		public_key.verify(
			_b64.b64decode(signature_b64),
			data_bytes,
			padding.PKCS1v15(),
			hashes.SHA256(),
		)
		return True
	except Exception:
		return False


@bp.route('/icashpay/status/<order_no>')
@bp.route('/status/<order_no>')  # 泛用別名：/pay/status/<order_no>
def payment_status(order_no):
	"""僅使用 Mongo (已移除 SQLite 回退)。"""
	try:
		from web.db_mongo import payments_col
		payment_doc = payments_col().find_one({'order_no': order_no})
	except Exception:
		payment_doc = None
	if payment_doc:
		payment = {
			'order_no': payment_doc.get('order_no'),
			'user_account': (payment_doc.get('meta') or {}).get('user_account'),
			'discord_id': payment_doc.get('user_id'),
			'amount': payment_doc.get('amount'),
			'status': payment_doc.get('status'),
			'gateway': payment_doc.get('provider'),
			'created_at': payment_doc.get('created_at'),
			'updated_at': payment_doc.get('updated_at'),
		}
		return render_template('pay/pay_status.html', stage='result', **payment)
	return 'Order not found', 404


def _generate_qr_data_uri(content: str) -> str:
	qr = qrcode.QRCode(border=2, box_size=6)
	qr.add_data(content)
	qr.make(fit=True)
	img = qr.make_image(fill_color="black", back_color="white")
	buf = io.BytesIO()
	img.save(buf, format='PNG')
	return 'data:image/png;base64,' + _b64.b64encode(buf.getvalue()).decode('ascii')


@bp.route('/icashpay/order/<order_no>')
def order_qr(order_no):
	"""顯示付款 QR（Mongo）。"""
	pay_doc = None
	try:
		from web.db_mongo import payments_col
		pay_doc = payments_col().find_one({'order_no': order_no, 'provider': 'icashpay'})
	except Exception:
		pay_doc = None
	if pay_doc:
		meta = pay_doc.get('meta') or {}
		pay_url = meta.get('raw_provider', {}).get('pay_url') or meta.get('pay_url')
		if not pay_url:
			raw_obj = meta.get('raw_provider') or meta
			pretty_raw = None
			if raw_obj:
				try:
					pretty_raw = json.dumps(raw_obj, indent=2, ensure_ascii=False)
				except Exception:
					pretty_raw = str(raw_obj)
			return render_template('pay/icashpay_qr_missing.html', order_no=order_no, amount=pay_doc.get('amount'), status=pay_doc.get('status'), raw_pretty=pretty_raw), 502
		qr_data_uri = _generate_qr_data_uri(pay_url)
		return render_template('pay/icashpay_qr.html', order_no=order_no, amount=pay_doc.get('amount'), status=pay_doc.get('status'), pay_url=pay_url, qr_data_uri=qr_data_uri)
	return 'Order not found', 404


@bp.route('/icashpay/status_json/<order_no>')
def status_json(order_no):
	"""前端輪詢：Mongo 版本。"""
	try:
		from web.db_mongo import payments_col
		doc = payments_col().find_one({'order_no': order_no, 'provider': 'icashpay'})
		if not doc:
			return jsonify({'ok': False, 'message': 'not_found'}), 404
		return jsonify({'ok': True, 'order_no': order_no, 'status': doc.get('status'), 'updated_at': doc.get('updated_at')})
	except Exception as e:
		return jsonify({'ok': False, 'message': str(e)}), 500


## 已統一至 pay_service.payment_history，避免雙重 Blueprint 衝突不再註冊 /pay/history 於此。


# Removed simulation callback routes

# Simulate payment completion endpoint (development and testing only)
@bp.route('/icashpay/simulate_complete/<order_no>', methods=['POST'])
def simulate_complete(order_no):
	"""模擬付款完成（僅在 ICASH_PAY_SIMULATE 啟用時）。Mongo 版本。"""
	config = Config()
	simulate = os.getenv('ICASH_PAY_SIMULATE', str(getattr(config, 'ICASH_PAY_SIMULATE', False))).lower() in ('1','true','yes','on')
	if not simulate:
		return jsonify({'ok': False, 'message': 'Simulation mode disabled'}), 403
	from web.db_mongo import payments_col
	doc = payments_col().find_one({'order_no': order_no, 'provider': 'icashpay'})
	if not doc:
		return jsonify({'ok': False, 'message': 'Order not found'}), 404
	if doc.get('status') not in ('created','pending'):
		return jsonify({'ok': False, 'message': f"Order already processed (status={doc.get('status')})"}), 400
	try:
		update_payment_status('icashpay', order_no, 'paid', simulated=True, completed_at=datetime.utcnow().isoformat())
	except Exception as _e:
		return jsonify({'ok': False, 'message': f'Mongo update failed: {_e}'}), 500
	try:
		queue_update({
			'type': 'icashpay_payment',
			'order_no': order_no,
			'user_account': (doc.get('meta') or {}).get('user_account'),
			'discord_id': doc.get('user_id'),
			'amount': doc.get('amount'),
			'status': 'paid',
			'gateway': 'icashpay',
			'timestamp': datetime.now().isoformat(),
			'simulated': True
		})
	except Exception as e:
		web_logger.error(f'Simulation payment notification failed: {e}')
	return jsonify({'ok': True, 'message': 'Payment simulated successfully', 'order_no': order_no})
