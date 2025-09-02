/**
 * 通行密鑰 (WebAuthn / Passkey) 登入流程重構版
 * 特點：
 *  - 模組化 helper
 *  - challenge_mismatch 自動重試一次（重新抓取 options）
 *  - 統一 log tag: [Passkey]
 *  - 可用 window.PASSKEY_DEBUG = true 啟用詳細差異輸出
 */

const PASSKEY_LOG_TAG = '[Passkey]';
const passkeyBtn = document.getElementById('passkey-login-btn');
const passkeyStatus = document.getElementById('passkey-login-status');
const PASSKEY_DEBUG = !!(window.PASSKEY_DEBUG);

function pkShow(msg, type='info') {
	if(!passkeyStatus) return;
	passkeyStatus.style.display='block';
	passkeyStatus.style.color = type==='error'? '#dc3545': (type==='success'? '#198754':'');
	passkeyStatus.textContent = msg;
}

async function fetchJSON(url, opts) {
	const r = await fetch(url, opts);
	let data=null; try { data = await r.json(); } catch {}
	if(!r.ok){
		const errMsg = (data && (data.error || data.detail)) ? `${data.error}${data.detail?`: ${data.detail}`:''}` : `HTTP ${r.status}`;
		const e = new Error(errMsg);
		e.response = data; e.status = r.status; e.url = url;
		throw e;
	}
	return data;
}

function bufferToBase64url(buf){
	return btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'');
}
function base64urlToBuffer(b64url){
	const pad = '='.repeat((4 - (b64url.length % 4)) % 4);
	const b64 = b64url.replace(/-/g,'+').replace(/_/g,'/') + pad;
	const str = atob(b64); const bytes = new Uint8Array(str.length);
	for(let i=0;i<str.length;i++) bytes[i]=str.charCodeAt(i);
	return bytes.buffer;
}

function diffChallenges(stored, client){
	if(!stored || !client) return null;
	if(stored === client) return {equal:true};
	const mx = Math.min(stored.length, client.length);
	let idx=-1; for(let i=0;i<mx;i++){ if(stored[i]!==client[i]){ idx=i; break; }}
	const ctx=10; let fragS='', fragC='';
	if(idx>=0){
		fragS = stored.slice(Math.max(0,idx-ctx), idx+ctx);
		fragC = client.slice(Math.max(0,idx-ctx), idx+ctx);
	}
	return {equal:false, idx, stored_len:stored.length, client_len:client.length, stored_fragment:fragS, client_fragment:fragC};
}

async function getAuthOptions(account){
	const url = account? `/passkey/auth/options?account=${encodeURIComponent(account)}`:'/passkey/auth/options';
	return fetchJSON(url);
}

function buildCredentialPayload(cred){
	return {
		id: cred.id,
		rawId: bufferToBase64url(cred.rawId),
		type: cred.type,
		response: {
			authenticatorData: bufferToBase64url(cred.response.authenticatorData),
			clientDataJSON: bufferToBase64url(cred.response.clientDataJSON),
			signature: bufferToBase64url(cred.response.signature),
			userHandle: cred.response.userHandle? bufferToBase64url(cred.response.userHandle): null
		}
	};
}

async function doWebAuthnGet(publicKeyOptions){
	pkShow('等待裝置驗證 (如 Windows Hello / Face ID)...');
	return navigator.credentials.get({publicKey: publicKeyOptions});
}

async function attemptAuthFlow(retry=false){
	const accountInput = document.getElementById('username');
	const acc = accountInput? accountInput.value.trim(): '';
	pkShow('取得 通行密鑰 挑戰中...');
	const optResp = await getAuthOptions(acc);
	if(!optResp || !optResp.json) throw new Error('options payload invalid');
	let publicKeyOptions; try { publicKeyOptions = JSON.parse(optResp.json).publicKey || JSON.parse(optResp.json); } catch { publicKeyOptions = {}; }
	if(!publicKeyOptions.challenge) throw new Error('challenge missing');
	const originalChallengeB64 = publicKeyOptions.challenge;
	publicKeyOptions.challenge = base64urlToBuffer(originalChallengeB64);
	if(publicKeyOptions.allowCredentials){
		publicKeyOptions.allowCredentials = publicKeyOptions.allowCredentials.map(c=>({
			...c,
			id: base64urlToBuffer(typeof c.id==='string'? c.id: bufferToBase64url(c.id))
		}));
	}
	const cred = await doWebAuthnGet(publicKeyOptions);
	if(!cred) throw new Error('credential acquisition cancelled');
	pkShow('上傳驗證結果...');
	const credential = buildCredentialPayload(cred);
	return fetchJSON('/passkey/auth/verify', {
		method:'POST', headers:{'Content-Type':'application/json'},
		body: JSON.stringify({credential, challenge_id: optResp.challenge_id, client_expected_challenge: originalChallengeB64, retry})
	});
}

let pkInFlight=false;
async function beginPasskeyAuth(){
	if(pkInFlight) return; pkInFlight=true;
	if(passkeyBtn){ passkeyBtn.disabled=true; passkeyBtn.classList.add('disabled'); }
	try {
		let resp = await attemptAuthFlow(false);
		if(!(resp && resp.authenticated) && resp && resp.code === 'challenge_mismatch'){
			if(PASSKEY_DEBUG) console.warn(PASSKEY_LOG_TAG,'challenge mismatch, retrying with fresh options...');
			pkShow('重新取得挑戰並重試...');
			resp = await attemptAuthFlow(true);
		}
		if(resp && resp.authenticated){
			pkShow('通行密鑰 登入成功，跳轉中...','success');
			showPasskeySuccessOverlay();
			setTimeout(()=>{ window.location.href='/'; }, 600);
		} else if(resp && resp.error){
			handleAuthError(resp.error, resp);
		} else {
			pkShow('驗證失敗 (未知回應)','error');
		}
	} catch(err){
		handleAuthException(err);
	} finally {
		pkInFlight=false;
		if(passkeyBtn){ passkeyBtn.disabled=false; passkeyBtn.classList.remove('disabled'); }
	}
}

function handleAuthException(err){
	console.error(PASSKEY_LOG_TAG,'auth error', err);
	if(err && err.response){
		if(PASSKEY_DEBUG) console.warn(PASSKEY_LOG_TAG,'server response', err.response);
		if(err.response.code === 'challenge_mismatch' && PASSKEY_DEBUG){
			const sc = err.response.stored_challenge_norm || err.response.stored_challenge || '';
			const cc = err.response.client_challenge_norm || err.response.client_challenge || '';
			const diff = diffChallenges(sc, cc);
			console.warn(PASSKEY_LOG_TAG,'mismatch diff', diff);
		}
		pkShow('通行密鑰 錯誤: '+ (err.message || '驗證失敗') + (err.response.code? ' ('+err.response.code+')':''),'error');
	} else {
		pkShow('通行密鑰 錯誤: '+ (err && err.message? err.message: err),'error');
	}
}

function handleAuthError(msg, resp){
	if(resp && resp.code === 'challenge_mismatch' && PASSKEY_DEBUG){
		const sc = resp.stored_challenge_norm; const cc = resp.client_challenge_norm;
		console.warn(PASSKEY_LOG_TAG,'challenge_mismatch details', diffChallenges(sc, cc));
	}
	pkShow('通行密鑰 錯誤: '+ msg + (resp && resp.code? ' ('+resp.code+')':''),'error');
}

function showPasskeySuccessOverlay(){
	if(document.getElementById('passkey-success-overlay')) return;
	const overlay = document.createElement('div');
	overlay.id='passkey-success-overlay';
	overlay.innerHTML = `
		<div class="pk-modal">
			<div class="pk-card">
				<div class="pk-card-body">
					<div class="pk-icon"><i class="fas fa-check-circle"></i></div>
					<h3 class="pk-title">登入成功</h3>
					<p class="pk-text">已使用 通行密鑰 驗證，正在為您跳轉...</p>
				</div>
			</div>
		</div>`;
	document.body.appendChild(overlay);
	requestAnimationFrame(()=> overlay.classList.add('show'));
}

if(passkeyBtn){ passkeyBtn.addEventListener('click', beginPasskeyAuth); }

// 帳號輸入提示
const userInput = document.getElementById('username');
if(userInput){
	userInput.addEventListener('blur', ()=>{
		if(userInput.value && window.localStorage.getItem('pk_hint_shown')!=='1'){
			pkShow('您可以點擊上方按鈕使用 通行密鑰 快速登入');
			window.localStorage.setItem('pk_hint_shown','1');
		}
	});
}
