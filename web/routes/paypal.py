import os
import json
import base64
import requests
from datetime import datetime
from flask import Blueprint, request, jsonify, redirect, url_for, render_template, session
from pathlib import Path
from config import Config
from shared_config import queue_update
import logging
try:
    from web.db_mongo import record_payment, update_payment_status, payments_col
except Exception:  # pragma: no cover
    def record_payment(*a, **k):
        return None
    def update_payment_status(*a, **k):
        return None
    def payments_col():
        class _D:
            def find_one(self, *a, **k):
                return None
        return _D()

# 嘗試載入 .env 以便在某些部署（例如本機 / Railway 未立即注入）仍可讀取設定
def _try_load_dotenv():
    try:
        from dotenv import load_dotenv  # type: ignore
        loaded = load_dotenv()
        if loaded:
            logging.getLogger('web_app').info('已從 .env 載入環境變數')
    except Exception:
        # 如果未安裝 python-dotenv，嘗試手動解析 .env（純鍵=值，不支援 export 前綴）
        env_path = Path(__file__).resolve().parent.parent.parent / '.env'
        if env_path.exists():
            try:
                for line in env_path.read_text(encoding='utf-8').splitlines():
                    line = line.strip()
                    if not line or line.startswith('#') or '=' not in line:
                        continue
                    k, v = line.split('=', 1)
                    if k and k not in os.environ:
                        os.environ[k] = v
                logging.getLogger('web_app').info('.env 手動解析完成')
            except Exception:
                pass

_try_load_dotenv()

bp = Blueprint('paypal', __name__, url_prefix='/pay')
logger = logging.getLogger('web_app')

ROOT = Path(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
USERFILE = ROOT / 'Userfile'
# (移除 SQLite) 不再使用本地 payment.db；所有付款資料改存 Mongo payments 集合

PAYPAL_CLIENT_ID = None
PAYPAL_CLIENT_SECRET = None
PAYPAL_API_BASE = None
PAYPAL_WEBHOOK_ID = None
PAYPAL_ENABLED = False

def _load_paypal_env():
    """集中載入 PayPal 相關環境變數（允許 reload）。"""
    global PAYPAL_CLIENT_ID, PAYPAL_CLIENT_SECRET, PAYPAL_API_BASE, PAYPAL_WEBHOOK_ID
    PAYPAL_CLIENT_ID = os.getenv('PAYPAL_CLIENT_ID')
    PAYPAL_CLIENT_SECRET = os.getenv('PAYPAL_CLIENT_SECRET')
    PAYPAL_API_BASE = os.getenv('PAYPAL_API_BASE', 'https://api-m.paypal.com')
    PAYPAL_WEBHOOK_ID = os.getenv('PAYPAL_WEBHOOK_ID')

def _validate_paypal_env():
    problems = []
    if not PAYPAL_CLIENT_ID:
        problems.append('PAYPAL_CLIENT_ID 未設定')
    if not PAYPAL_CLIENT_SECRET:
        problems.append('PAYPAL_CLIENT_SECRET 未設定')
    is_base_sandbox = bool(PAYPAL_API_BASE and 'sandbox' in PAYPAL_API_BASE.lower())
    if problems:
        msg = 'PayPal 未啟用: ' + ' / '.join(problems)
        logger.warning(msg)
        return False
    mode = 'sandbox' if is_base_sandbox else 'live'
    logger.info('PayPal 環境初始化 (mode=%s, base=%s)', mode, PAYPAL_API_BASE)
    return True

_load_paypal_env()
PAYPAL_ENABLED = _validate_paypal_env()

def _paypal_disabled_response():
    return jsonify({'ok': False, 'message': 'PayPal 尚未設定環境變數 (PAYPAL_CLIENT_ID / PAYPAL_CLIENT_SECRET)', 'enabled': False}), 503

@bp.route('/paypal/reload', methods=['POST','GET'])
def paypal_reload():
    """重新載入 PayPal 環境變數（部署後更新 env 可用此不用整個重啟）。"""
    global PAYPAL_ENABLED
    _try_load_dotenv()  # 允許在本機新增 .env 後 reload
    _load_paypal_env()
    PAYPAL_ENABLED = _validate_paypal_env()
    masked_client = (PAYPAL_CLIENT_ID[:6] + '...' + PAYPAL_CLIENT_ID[-4:]) if PAYPAL_CLIENT_ID else None
    return jsonify({
        'reloaded': True,
        'enabled': PAYPAL_ENABLED,
        'api_base': PAYPAL_API_BASE,
        'client_id_masked': masked_client,
        'secret_present': bool(PAYPAL_CLIENT_SECRET),
        'webhook_id_present': bool(PAYPAL_WEBHOOK_ID)
    })


def ensure_db():  # legacy shim (已移除 SQLite 功能)
    return


def create_order_record(*a, **k):  # legacy shim
    return


def update_order(*a, **k):  # legacy shim
    return


def get_paypal_token():
    """取得 PayPal Access Token，並在 401/錯誤時提供詳細日誌。"""
    try:
        if not PAYPAL_ENABLED:
            raise RuntimeError('PayPal 未啟用')
        auth = (PAYPAL_CLIENT_ID, PAYPAL_CLIENT_SECRET)
        r = requests.post(
            f"{PAYPAL_API_BASE}/v1/oauth2/token",
            headers={
                'Accept': 'application/json',
                'Accept-Language': 'en_US'
            },
            data={'grant_type': 'client_credentials'},
            auth=auth,
            timeout=20
        )
        if r.status_code == 401:
            logger.error(
                'PayPal OAuth 401 未授權，請檢查 Client ID / Secret 是否為 Sandbox 對 Sandbox、Production 對 Production；回應: %s',
                r.text[:500]
            )
            raise ValueError('PayPal 401 Unauthorized，請確認憑證及環境 (sandbox vs production) 是否一致')
        r.raise_for_status()
        data = r.json()
        token = data.get('access_token')
        if not token:
            raise ValueError(f'PayPal OAuth 回傳缺少 access_token：{data}')
        return token
    except Exception as e:
        raise


def create_paypal_order(amount, return_url, cancel_url):
    token = get_paypal_token()
    payload = {
        'intent': 'CAPTURE',
        'purchase_units': [
            {
                'amount': {
                    'currency_code': 'TWD',
                    'value': f'{amount}'
                },
                'description': 'Chat-Cafe Donation'
            }
        ],
        'application_context': {
            'return_url': return_url,
            'cancel_url': cancel_url
        }
    }
    r = requests.post(
        f"{PAYPAL_API_BASE}/v2/checkout/orders",
        headers={'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'},
        json=payload,
        timeout=20
    )
    r.raise_for_status()
    return r.json()


def capture_paypal_order(order_id):
    token = get_paypal_token()
    r = requests.post(
        f"{PAYPAL_API_BASE}/v2/checkout/orders/{order_id}/capture",
        headers={'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'},
        timeout=20
    )
    r.raise_for_status()
    return r.json()


@bp.route('/paypal', methods=['GET'])
def paypal_page():
    try:
        if not PAYPAL_ENABLED:
            return _paypal_disabled_response()
        # 檢查是否有錯誤參數
        error = request.args.get('error')
        error_msg = None
        if error == 'invalid_amount':
            error_msg = '請輸入有效的金額'
        elif error == 'create_failed':
            error_msg = 'PayPal 建立訂單失敗，請稍後再試'
        elif error == 'server_error':
            error_msg = '伺服器錯誤，請稍後再試'
        return render_template('pay/paypal.html', error_msg=error_msg)
    except Exception as e:
        logger.error(f"/pay/paypal 內部錯誤: {e}")
        return jsonify({'ok': False, 'error': 'internal_error', 'detail': str(e)}), 500


@bp.route('/paypal/create', methods=['POST'])
def paypal_create():
    if not PAYPAL_ENABLED:
        return _paypal_disabled_response()
    data = request.form or request.json or {}
    amount = int(str(data.get('amount', '0')) or '0')
    if amount <= 0:
        # 檢查是否為 AJAX 請求
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest' or request.headers.get('Accept', '').startswith('application/json'):
            return jsonify({'ok': False, 'message': '金額需要大於 0'}), 400
        else:
            return redirect(url_for('paypal.paypal_page') + '?error=invalid_amount')

    user_account = session.get('user_id') or session.get('username') or 'guest'
    discord_id = session.get('discord_id')
    order_no = f"PP{datetime.now().strftime('%Y%m%d%H%M%S')}{str(discord_id or '')[-4:]:0>4}"

    # 直接在 Mongo 建立訂單
    try:
        record_payment('paypal', str(discord_id) if discord_id else str(user_account), amount, 'created', order_no=order_no, user_account=str(user_account), discord_id=str(discord_id) if discord_id else None, form=data)
    except Exception as _e:  # pragma: no cover
        logger.debug(f'Mongo record_payment (paypal create) skip: {_e}')

    try:
        return_url = url_for('paypal.paypal_return', _external=True)
        cancel_url = url_for('paypal.paypal_cancel', _external=True, order_no=order_no)
        order_resp = create_paypal_order(amount, return_url, cancel_url)
        paypal_order_id = order_resp['id']
        # 取 redirect link
        approve_url = next((l['href'] for l in order_resp.get('links', []) if l.get('rel') == 'approve'), None)
        if not approve_url:
            raise ValueError('找不到 PayPal approve URL')
        # 更新 Mongo 狀態 pending 並記錄 PayPal Order ID
        try:
            update_payment_status('paypal', order_no, 'pending', paypal_order_id=paypal_order_id, order_resp=order_resp)
        except Exception as _e:  # pragma: no cover
            logger.debug(f'Mongo update_payment_status (pending) skip: {_e}')
        
        # 檢查是否為 AJAX 請求
        is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest' or request.headers.get('Accept', '').startswith('application/json')
        
        if is_ajax:
            # 返回 JSON 格式，包含 PayPal 的完整回應
            return jsonify({
                'ok': True,
                'status': order_resp.get('status'),
                'id': paypal_order_id,
                'links': order_resp.get('links', []),
                'approval_url': approve_url
            })
        else:
            # 普通表單提交，直接重導向到 PayPal
            return redirect(approve_url)
            
    except requests.HTTPError as he:
        body = getattr(he.response, 'text', '')[:500]
        logger.error(f'建立 PayPal 訂單 HTTP 失敗: {he} | 回應: {body}')
        try:
            update_payment_status('paypal', order_no, 'failed', error=str(he), http_body=body)
        except Exception:
            pass
        
        # 檢查是否為 AJAX 請求
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest' or request.headers.get('Accept', '').startswith('application/json'):
            return jsonify({'ok': False, 'message': 'PayPal 建立訂單失敗 (HTTP)'}), 502
        else:
            return redirect(url_for('paypal.paypal_page') + '?error=create_failed')
            
    except Exception as e:
        logger.error(f'建立 PayPal 訂單失敗: {e}')
        try:
            update_payment_status('paypal', order_no, 'failed', error=str(e))
        except Exception:
            pass
        
        # 檢查是否為 AJAX 請求
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest' or request.headers.get('Accept', '').startswith('application/json'):
            return jsonify({'ok': False, 'message': f'PayPal 建立失敗: {e}'}), 500
        else:
            return redirect(url_for('paypal.paypal_page') + '?error=server_error')


@bp.route('/paypal/return')
def paypal_return():
    if not PAYPAL_ENABLED:
        return _paypal_disabled_response()
    order_id = request.args.get('token')  # PayPal 回傳 token=order_id
    payer_id = request.args.get('PayerID')
    if not order_id:
        return '缺少 PayPal 訂單 ID', 400
    try:
        capture = capture_paypal_order(order_id)
        # 判斷狀態
        status = capture.get('status')
        purchase_units = capture.get('purchase_units', [])
        amount = None
        if purchase_units:
            amount = purchase_units[0].get('payments', {}).get('captures', [{}])[0].get('amount', {}).get('value')
        final_status = 'paid' if status in ('COMPLETED', 'APPROVED') else 'failed'
        # 找對應本地 order_no（我們把 paypal order id 存在 raw_callback，這裡簡化：用 order_id 直接當 order_no 若沒獨立映射）
        local_order_no = None
        # 從 Mongo 查找 meta.paypal_order_id
        try:
            doc = payments_col().find_one({'provider': 'paypal', 'meta.paypal_order_id': order_id})
            if doc:
                local_order_no = doc.get('order_no')
        except Exception:
            pass
        if not local_order_no:
            # fallback: 不一定找到，忽略
            local_order_no = f'PP-{order_id}'
        try:
            update_payment_status('paypal', local_order_no, final_status, capture=capture, paypal_order_id=order_id)
        except Exception:
            pass
        queue_update({
            'type': 'paypal_payment',
            'order_no': local_order_no,
            'user_account': session.get('user_id') or 'guest',
            'discord_id': session.get('discord_id'),
            'amount': amount,
            'status': final_status,
            'gateway': 'paypal',
            'timestamp': datetime.now().isoformat(),
        })
        return redirect(url_for('icashpay.payment_status', order_no=local_order_no))
    except requests.HTTPError as he:
        body = getattr(he.response, 'text', '')[:500]
        logger.error(f'PayPal capture HTTP 失敗: {he} | 回應: {body}')
        return f'PayPal capture HTTP 失敗: {he}', 502
    except Exception as e:
        logger.error(f'PayPal capture 失敗: {e}')
        return f'PayPal capture 失敗: {e}', 500


@bp.route('/paypal/cancel')
def paypal_cancel():
    if not PAYPAL_ENABLED:
        return _paypal_disabled_response()
    order_no = request.args.get('order_no')
    if order_no:
        try:
            update_payment_status('paypal', order_no, 'canceled', reason='user_cancel')
        except Exception:
            pass
    return redirect(url_for('paypal.donate_page'))


# Webhook（你提供的 webhook URL 指到 /pay/paypal）
@bp.route('/paypal', methods=['POST'])
def paypal_webhook():
    if not PAYPAL_ENABLED:
        # Webhook 尚未啟用仍回 200 免重試風暴，但標示未啟用
        return jsonify({'ok': True, 'enabled': False, 'message': 'PayPal 未啟用，忽略 webhook'}), 200
    # PayPal Webhook 事件（需於 PayPal 後台設定並驗證簽章；這裡簡化紀錄）
    event = request.get_json(silent=True) or {}
    # 簡單簽章驗證占位（建議後續使用官方 verify webhook API）
    transmission_id = request.headers.get('Paypal-Transmission-Id')
    transmission_sig = request.headers.get('Paypal-Transmission-Sig')
    cert_url = request.headers.get('Paypal-Cert-Url')
    auth_algo = request.headers.get('Paypal-Auth-Algo')
    webhook_id = PAYPAL_WEBHOOK_ID
    logger.info(f'PayPal Webhook: {json.dumps(event)[:500]} | hdr.id={transmission_id} alg={auth_algo} has_sig={bool(transmission_sig)}')
    resource = event.get('resource', {})
    status = resource.get('status') or event.get('event_type')
    order_id = resource.get('id') or resource.get('parent_payment')
    final_status = 'paid' if status in ('COMPLETED', 'APPROVED') else 'failed'

    # 嘗試找到本地訂單
    try:
        doc = payments_col().find_one({'provider': 'paypal', 'meta.paypal_order_id': order_id})
        local_order_no = doc.get('order_no') if doc else f'PP-{order_id}'
    except Exception:
        local_order_no = f'PP-{order_id}'
    try:
        update_payment_status('paypal', local_order_no, final_status, webhook_event=event, paypal_order_id=order_id)
    except Exception:
        pass

    queue_update({
        'type': 'paypal_payment',
        'order_no': local_order_no,
        'user_account': session.get('user_id') or 'guest',
        'discord_id': session.get('discord_id'),
        'amount': resource.get('amount', {}).get('value') if isinstance(resource.get('amount'), dict) else None,
        'status': final_status,
        'gateway': 'paypal',
        'timestamp': datetime.now().isoformat(),
    })
    return jsonify({'ok': True})


@bp.route('/paypal/debug', methods=['GET'])
def paypal_debug():
    """顯示 PayPal 設定狀態（遮蔽敏感資訊）供問題排查。"""
    masked_client = (PAYPAL_CLIENT_ID[:6] + '...' + PAYPAL_CLIENT_ID[-4:]) if PAYPAL_CLIENT_ID else None
    secret_present = bool(PAYPAL_CLIENT_SECRET)
    mode = 'sandbox' if PAYPAL_API_BASE and 'sandbox' in PAYPAL_API_BASE.lower() else 'live'
    webhook_id_masked = (PAYPAL_WEBHOOK_ID[:4] + '...' + PAYPAL_WEBHOOK_ID[-4:]) if PAYPAL_WEBHOOK_ID else None
    return jsonify({
        'api_base': PAYPAL_API_BASE,
        'mode_detected': mode,
    'enabled': PAYPAL_ENABLED,
        'client_id_masked': masked_client,
        'secret_present': secret_present,
        'webhook_id_present': bool(PAYPAL_WEBHOOK_ID),
        'webhook_id_masked': webhook_id_masked,
        'env_vars': {
            'PAYPAL_CLIENT_ID': 'set' if os.getenv('PAYPAL_CLIENT_ID') else 'missing',
            'PAYPAL_CLIENT_SECRET': 'set' if os.getenv('PAYPAL_CLIENT_SECRET') else 'missing',
            'PAYPAL_API_BASE': os.getenv('PAYPAL_API_BASE') or 'default'
        }
    })

@bp.route('/paypal/envkeys', methods=['GET'])
def paypal_envkeys():
    """僅列出目前進程中載入的 PAYPAL_* 環境變數名稱（不含值），協助診斷為何未啟用。"""
    keys = sorted([k for k in os.environ.keys() if k.upper().startswith('PAYPAL_')])
    return jsonify({'paypal_env_keys': keys, 'count': len(keys)})
