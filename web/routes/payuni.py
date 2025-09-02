import os
import time
import hashlib
import secrets
from datetime import datetime
from flask import Blueprint, render_template, request, redirect, url_for, jsonify
from urllib.parse import urlencode, quote_plus
import logging

logger = logging.getLogger('web_app')

# 延遲匯入 Mongo 輔助，避免測試/本地尚未設定時崩潰
try:  # pragma: no cover
    from web.db_mongo import record_payment, update_payment_status
except Exception:  # pragma: no cover
    def record_payment(*a, **k):
        return None
    def update_payment_status(*a, **k):
        return None

bp = Blueprint('payuni', __name__, url_prefix='/pay/payuni')

# PayUNI 端點：預設為正式環境，可用 PAYUNI_API 覆寫；若想測試自行在 .env 指向測試域
_DEFAULT_PROD_API = 'https://www.payuni.com.tw/api/MPG/mpg_gateway'
_DEFAULT_SANDBOX_API = os.getenv('PAYUNI_SANDBOX_API', 'https://sandbox.payuni.com.tw/api/MPG/mpg_gateway')  # 假設 Sandbox 網域；若實際不同請覆寫 PAYUNI_SANDBOX_API
PAYUNI_MODE = os.getenv('PAYUNI_MODE', '').lower()  # production / sandbox
if os.getenv('PAYUNI_API'):
    PAYUNI_API = os.getenv('PAYUNI_API')  # 強制覆寫
else:
    PAYUNI_API = _DEFAULT_SANDBOX_API if PAYUNI_MODE in ('sandbox','test','dev') else _DEFAULT_PROD_API
PAYUNI_VERSION = os.getenv('PAYUNI_VERSION', '2.0')  # 允許透過環境變數覆寫版本

# PayUNI 與 NewebPay 類似：採 AES/CBC/PKCS7 + SHA256 驗證；沿用變數名稱但改成 PAYUNI_

def _get_keys():
    key = os.getenv('PAYUNI_HASH_KEY')
    iv = os.getenv('PAYUNI_HASH_IV')
    merchant_id = os.getenv('PAYUNI_MERCHANT_ID')
    return key, iv, merchant_id

def _pkcs7_pad(data: bytes, block_size: int = 32) -> bytes:
    pad_len = block_size - (len(data) % block_size)
    return data + bytes([pad_len]) * pad_len

def _aes_encrypt_hex(plain_qs: str, key: str, iv: str) -> str:
    from Crypto.Cipher import AES  # pycryptodome
    data = _pkcs7_pad(plain_qs.encode('utf-8'), 32)
    cipher = AES.new(key.encode('utf-8'), AES.MODE_CBC, iv.encode('utf-8'))
    return cipher.encrypt(data).hex().upper()

def _aes_decrypt_hex(hex_str: str, key: str, iv: str) -> str:
    from Crypto.Cipher import AES
    raw = bytes.fromhex(hex_str)
    cipher = AES.new(key.encode('utf-8'), AES.MODE_CBC, iv.encode('utf-8'))
    data = cipher.decrypt(raw)
    pad_len = data[-1]
    return data[:-pad_len].decode('utf-8', errors='ignore')

def _trade_sha(enc_hex: str, key: str, iv: str) -> str:
    raw = f"HashKey={key}&{enc_hex}&HashIV={iv}"
    return hashlib.sha256(raw.encode('utf-8')).hexdigest().upper()

def _mask(val: str, head: int = 3, tail: int = 2):
    if not val:
        return None
    if len(val) <= head + tail:
        return '*' * len(val)
    return f"{val[:head]}...{val[-tail:]}"

def _try_load_dotenv():
    try:
        from dotenv import load_dotenv  # type: ignore
        load_dotenv()
        return True
    except Exception:
        return False

@bp.route('/', methods=['GET'])
def payuni_page():
    key, iv, merchant_id = _get_keys()
    enabled = all([key, iv, merchant_id])
    return render_template('pay/payuni.html', enabled=enabled, merchant_ok=bool(merchant_id))

@bp.route('/debug', methods=['GET'])
def payuni_debug():
    key, iv, merchant_id = _get_keys()
    resp = {
        'hash_key_present': bool(key),
        'hash_iv_present': bool(iv),
        'merchant_id_present': bool(merchant_id),
        'hash_key_len': len(key) if key else 0,
        'hash_iv_len': len(iv) if iv else 0,
        'merchant_id_masked': _mask(merchant_id) if merchant_id else None,
        'enabled': bool(key and iv and merchant_id),
        'gateway_url': PAYUNI_API,
    'version': PAYUNI_VERSION,
    'mode': PAYUNI_MODE or 'production',
    'sandbox': bool(PAYUNI_MODE in ('sandbox','test','dev')),
        'env_keys': [k for k in os.environ.keys() if k.startswith('PAYUNI_')],
    }
    return jsonify(resp)

@bp.route('/reload', methods=['POST','GET'])
def payuni_reload():
    ok = _try_load_dotenv()
    key, iv, merchant_id = _get_keys()
    return jsonify({'reload_dotenv': ok, 'enabled': bool(key and iv and merchant_id)})

@bp.route('/create', methods=['POST'])
def payuni_create():
    """建立 PayUNI 訂單 (Mongo)。"""
    key, iv, merchant_id = _get_keys()
    if not all([key, iv, merchant_id]):
        return jsonify({'ok': False, 'message': 'PayUNI 未設定 (PAYUNI_HASH_KEY / PAYUNI_HASH_IV / PAYUNI_MERCHANT_ID)'}), 500
    if len(key) not in (16,24,32) or len(iv) not in (16,24,32):  # AES key/iv 長度基本檢查
        return jsonify({'ok': False, 'message': 'Hash Key / IV 長度異常 (需 16/24/32)'}), 500

    data = request.form or request.json or {}
    amount = int(str(data.get('amount', '0')) or '0')
    if amount <= 0:
        return jsonify({'ok': False, 'message': '金額需要大於 0'}), 400

    # 動態支付方式旗標 (存在且值為 '1') 才加入 payload
    supported_flags = [
        'CREDIT','WEBATM','VACC','CVS','BARCODE','APPLEPAY',
        'UNIONPAY','ANDROIDPAY','SAMSUNGPAY','LINEPAY'
    ]
    method_flags = {}
    for flag in supported_flags:
        default_on = 1 if flag == 'CREDIT' else 0  # 預設開信用卡
        val = data.get(flag.lower(), str(default_on))  # 允許小寫參數名
        if val == '1' or val is True:
            method_flags[flag] = 1

    user_account = request.cookies.get('user_id') or 'guest'
    discord_id = request.cookies.get('discord_id')
    # 增加 4 碼隨機 (base36) 以降低同秒碰撞風險，確保 <= 30 字元
    rand4 = secrets.token_hex(2)  # 4 hex chars
    order_no = f"PU{datetime.now().strftime('%Y%m%d%H%M%S')}{str(discord_id or '')[-4:]:0>4}{rand4}"[:30]

    try:
        record_payment('payuni', discord_id or user_account, amount, 'created', order_no=order_no, user_account=str(user_account), raw_request={'form': data})
    except Exception as e:  # pragma: no cover
        logger.warning(f'Mongo record_payment failed: {e}')

    def build_payload():
        ts = int(time.time())
        base = {
            'MerchantID': merchant_id,
            'RespondType': 'JSON',
            'TimeStamp': ts,
            'Version': PAYUNI_VERSION,
            'MerchantOrderNo': order_no,
            'Amt': amount,
            'ItemDesc': (data.get('item', 'Donation') or 'Donation')[:50],
            'ReturnURL': url_for('payuni.payuni_notify', _external=True),  # Server -> Server
            'NotifyURL': url_for('payuni.payuni_notify', _external=True),  # 冗餘 (若平台區分)
            'CustomerURL': url_for('payuni.payuni_return', _external=True),  # User redirect
            'Email': data.get('email', 'donor@example.com'),
            'LangType': data.get('lang', 'zh-tw'),
            'LoginType': data.get('login_type', '0'),
            'EmailModify': data.get('email_modify', '0'),
        }
        # 可選: 若前端提供 back_url 用於取消返回
        back_url = data.get('back_url')
        if back_url:
            base['ClientBackURL'] = back_url
        for k, v in method_flags.items():
            base[k] = v
        # 若使用者提供 ExpireDate (YYYYMMDD) 給超商/虛擬帳號模式
        expire_date = data.get('expire_date')
        if expire_date:
            base['ExpireDate'] = expire_date
        # 交易限制秒數 (例 900) 可由前端指定
        trade_limit = data.get('trade_limit')
        if trade_limit and str(trade_limit).isdigit():
            base['TradeLimit'] = str(trade_limit)
        return base

    payload = build_payload()

    qs_plain = urlencode(payload, quote_via=quote_plus)
    trade_info = _aes_encrypt_hex(qs_plain, key, iv)
    trade_sha = _trade_sha(trade_info, key, iv)

    try:
        update_payment_status('payuni', order_no, 'created', trade_info=trade_info, trade_sha=trade_sha, method_flags=method_flags, payload=payload)
    except Exception as e:  # pragma: no cover
        logger.debug(f'update_payment_status (store trade_info) failed: {e}')

    form_html = f"""
    <html><head><meta charset='utf-8'><title>Redirecting...</title></head>
    <body onload=\"document.forms[0].submit();\" style='background:#111;color:#eee;font-family:Arial;'>
    <p>正在前往 PayUNI 安全付款頁面...</p>
    <form method='post' action='{PAYUNI_API}'>
        <input type='hidden' name='MerchantID' value='{merchant_id}' />
        <input type='hidden' name='TradeInfo' value='{trade_info}' />
        <input type='hidden' name='TradeSha' value='{trade_sha}' />
    <input type='hidden' name='Version' value='{PAYUNI_VERSION}' />
        <noscript><button type='submit'>Click to continue</button></noscript>
    </form>
    </body></html>
    """
    return form_html

@bp.route('/notify', methods=['POST'])
def payuni_notify():
    """PayUNI 伺服器通知。"""
    key, iv, merchant_id = _get_keys()
    raw_form = request.form.to_dict(flat=True)
    trade_info_hex = raw_form.get('TradeInfo') or ''
    trade_sha_recv = raw_form.get('TradeSha')
    if not trade_info_hex:
        return jsonify({'ok': False, 'message': 'missing TradeInfo'}), 400
    calc_sha = _trade_sha(trade_info_hex, key, iv) if key and iv else None
    if calc_sha and trade_sha_recv and calc_sha != trade_sha_recv:
        logger.error('PayUNI TradeSha 驗證失敗')
        return jsonify({'ok': False, 'message': 'bad signature'}), 400
    plain_qs = _aes_decrypt_hex(trade_info_hex, key, iv) if key and iv else ''
    result = {}
    for part in plain_qs.split('&'):
        if '=' in part:
            k, v = part.split('=', 1)
            result[k] = v
    order_no = result.get('MerchantOrderNo')
    status_flag = result.get('Status') or result.get('status')
    paid = (status_flag == 'SUCCESS')
    new_status = 'paid' if paid else 'failed'
    if order_no:
        try:
            doc = update_payment_status('payuni', order_no, new_status, raw_callback=result, raw_form=raw_form, plain_qs=plain_qs, status_flag=status_flag)
        except Exception as e:  # pragma: no cover
            logger.error(f'update_payment_status failed: {e}')
            doc = None
        if doc:
            try:
                from shared_config import queue_update
                queue_update({
                    'type': 'payuni_payment',
                    'order_no': order_no,
                    'user_account': (doc.get('meta') or {}).get('user_account'),
                    'discord_id': doc.get('user_id'),
                    'amount': doc.get('amount'),
                    'status': new_status,
                    'gateway': 'payuni',
                    'timestamp': datetime.now().isoformat(),
                })
            except Exception:
                pass
    return 'OK'

@bp.route('/return', methods=['GET', 'POST'])
def payuni_return():
    trade_info_hex = request.values.get('TradeInfo')
    if not trade_info_hex:
        return redirect(url_for('icashpay.pay_index'))
    key, iv, _ = _get_keys()
    plain_qs = _aes_decrypt_hex(trade_info_hex, key, iv) if key and iv else ''
    result = {}
    for part in plain_qs.split('&'):
        if '=' in part:
            k, v = part.split('=', 1)
            result[k] = v
    order_no = result.get('MerchantOrderNo')
    if not order_no:
        return redirect(url_for('icashpay.pay_index'))
    return redirect(url_for('icashpay.payment_status', order_no=order_no))
