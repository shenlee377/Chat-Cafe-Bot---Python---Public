async function post(url, data){
	const resp = await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data||{})});
	return resp.json();
}

function setMsg(el, msg, ok){ el.className = ok? 'ok':'err'; el.textContent = msg; }

document.addEventListener('DOMContentLoaded', ()=>{
	const statusEl = document.getElementById('twofa-status');
	const enabled = statusEl?.dataset.enabled==='true';
	const loginMode = statusEl?.dataset.loginMode==='true';
	const msgBox = document.getElementById('twofa-msg');
	const passkeyMsg = document.getElementById('passkey-msg');

	const btnInit = document.getElementById('btn-init');
	const setupPanel = document.getElementById('setup-panel');
	const btnEnable = document.getElementById('btn-enable');
	const btnDisable = document.getElementById('btn-disable');

	// 登入模式下的驗證
	if(loginMode){
		const btnLoginVerify = document.getElementById('btn-login-verify');
		if(btnLoginVerify){
			btnLoginVerify.onclick = async ()=>{
				const code = document.getElementById('login-twofa-code').value.trim();
				setMsg(msgBox,'驗證中...', true);
				try {
					const r = await post('/2fa/verify', {code});
					if(r.message){ setMsg(msgBox, r.message+'，即將跳轉...', true); setTimeout(()=>location.href='/', 800); }
					else setMsg(msgBox, r.error||'驗證失敗', false);
				}catch(e){ setMsg(msgBox, '發生錯誤: '+e, false); }
			};
		}
		// 不進行下面的啟用/停用邏輯
		return;
	}

	if(btnInit){
		btnInit.onclick = async ()=>{
			btnInit.disabled = true;
			const r = await post('/2fa/init', {});
			if(r.error){ setMsg(msgBox, r.error, false); btnInit.disabled=false; return; }
			setupPanel.style.display='block';
			document.getElementById('qr').src = 'data:image/png;base64,'+r.qr_png_base64;
			document.getElementById('otp-uri').textContent = r.otp_uri;
		};
	}
	if(btnEnable){
		btnEnable.onclick = async ()=>{
			const code = document.getElementById('verify-code').value.trim();
			const r = await post('/2fa/enable', {code});
			if(r.enabled){ setMsg(msgBox,'2FA 啟用成功，請重新整理。', true); }
			else setMsg(msgBox, r.error||'未知錯誤', false);
		};
	}
	if(btnDisable){
		btnDisable.onclick = async ()=>{
			const code = document.getElementById('disable-code').value.trim();
			const r = await post('/2fa/disable', {code});
			if(r.disabled){ setMsg(msgBox,'已停用 2FA。', true); }
			else setMsg(msgBox,r.error||'停用失敗', false);
		};
	}

	// 通行密鑰 (Passkey) 客戶端流程
	async function toArrayBuffer(base64url){
		base64url = base64url.replace(/-/g,'+').replace(/_/g,'=');
		const pad = base64url.length % 4; if(pad) base64url += '='.repeat(4-pad);
		const str = atob(base64url);
		const buf = new Uint8Array(str.length); for(let i=0;i<str.length;i++) buf[i]=str.charCodeAt(i); return buf.buffer;
	}
	function bufToB64(buf){
		const bytes = new Uint8Array(buf); let s=''; for(const b of bytes) s+=String.fromCharCode(b);
		return btoa(s).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'');
	}

	const btnPasskeyReg = document.getElementById('btn-passkey-reg');
	const btnPasskeyAuth = document.getElementById('btn-passkey-auth');

	if(btnPasskeyReg){
		btnPasskeyReg.onclick = async ()=>{
			try {
				const oResp = await fetch('/passkey/register/options');
				const oJson = await oResp.json();
				if(!oJson.json){ setMsg(passkeyMsg,'取得註冊參數失敗','err'); return; }
				let opts = JSON.parse(oJson.json);
				// 兼容：若後端未包 publicKey 層，則包裝
				if(!opts.publicKey){
					opts = { publicKey: opts };
				}
				if(!opts.publicKey || !opts.publicKey.challenge){
					setMsg(passkeyMsg,'回傳參數格式不符','err'); return;
				}
				opts.publicKey.challenge = await toArrayBuffer(opts.publicKey.challenge);
				if(opts.publicKey.user && opts.publicKey.user.id){
					opts.publicKey.user.id = await toArrayBuffer(opts.publicKey.user.id);
				}
				if(Array.isArray(opts.publicKey.excludeCredentials)){
					for(const c of opts.publicKey.excludeCredentials){ if(c.id) c.id = await toArrayBuffer(c.id); }
				}
				const cred = await navigator.credentials.create(opts);
				const att = cred.response;
				const payload = {
					id: cred.id,
					rawId: bufToB64(cred.rawId),
					type: cred.type,
					response: {
						attestationObject: bufToB64(att.attestationObject),
						clientDataJSON: bufToB64(att.clientDataJSON)
					}
				};
				const vResp = await fetch('/passkey/register/verify',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({credential: JSON.stringify(payload)})});
				const v = await vResp.json();
				if(v.registered) setMsg(passkeyMsg,'通行密鑰 註冊成功', true); else setMsg(passkeyMsg,v.error||'失敗', false);
			}catch(e){ setMsg(passkeyMsg,'瀏覽器不支援或註冊失敗: '+e,false); }
		};
	}
	if(btnPasskeyAuth){
		btnPasskeyAuth.onclick = async ()=>{
			try {
				const oResp = await fetch('/passkey/auth/options');
				const oJson = await oResp.json();
				if(!oJson.json){ setMsg(passkeyMsg,'取得驗證參數失敗', false); return; }
				let opts = JSON.parse(oJson.json);
				if(!opts.publicKey){ opts = { publicKey: opts }; }
				if(!opts.publicKey || !opts.publicKey.challenge){ setMsg(passkeyMsg,'驗證參數格式不符', false); return; }
				opts.publicKey.challenge = await toArrayBuffer(opts.publicKey.challenge);
				if(Array.isArray(opts.publicKey.allowCredentials)){
					for(const c of opts.publicKey.allowCredentials){ if(c.id) c.id = await toArrayBuffer(c.id); }
				}
				const cred = await navigator.credentials.get(opts);
				const res = cred.response;
				const payload = { id: cred.id, rawId: bufToB64(cred.rawId), type: cred.type, response: { authenticatorData: bufToB64(res.authenticatorData), clientDataJSON: bufToB64(res.clientDataJSON), signature: bufToB64(res.signature), userHandle: res.userHandle?bufToB64(res.userHandle):null } };
				const vResp = await fetch('/passkey/auth/verify',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({credential: JSON.stringify(payload)})});
				const v = await vResp.json();
				if(v.authenticated) setMsg(passkeyMsg,'通行密鑰 驗證成功 (已登入)', true); else setMsg(passkeyMsg, v.error||'驗證失敗', false);
			}catch(e){ setMsg(passkeyMsg,'通行密鑰 驗證失敗: '+e,false); }
		};
	}
});
