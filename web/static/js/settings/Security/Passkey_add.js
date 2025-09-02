// 通行密鑰 (Passkey) register & auth logic - Refactored for unified backend (challenge_id, mismatch retry)
(function(){
	const msg = document.getElementById('pk-msg');
	const regBtn = document.getElementById('pk-register');
	const authBtn = document.getElementById('pk-auth');
	const DEBUG = window.PASSKEY_DEBUG || false;
	const logTag = '[PasskeySettings]';

	function setMsg(text, ok){
		if(!msg) return; msg.textContent = text; msg.style.color = ok==null?'' : (ok? 'lime':'#dc3545');
		if(DEBUG) console.log(logTag, text);
	}
	const b64u = {
		toBytes(b64){ b64 = b64.replace(/-/g,'+').replace(/_/g,'/'); const pad = b64.length%4; if(pad) b64 += '='.repeat(4-pad); const s = atob(b64); const arr = new Uint8Array(s.length); for(let i=0;i<s.length;i++) arr[i]=s.charCodeAt(i); return arr; },
		from(buf){ const bytes = buf instanceof Uint8Array ? buf : new Uint8Array(buf); let s=''; for(const b of bytes) s+=String.fromCharCode(b); return btoa(s).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,''); }
	};

	async function fetchJSON(url, opts={}){ const r = await fetch(url, opts); let t = await r.text(); let j={}; try{ j = t?JSON.parse(t):{}; }catch{ j.raw=t; } if(!r.ok) { const e = new Error(j.error||j.detail||('HTTP '+r.status)); e.resp=j; e.status=r.status; throw e; } return j; }

	function toArrayBuffersForRegister(opts){ const pk=opts.publicKey; pk.challenge = b64u.toBytes(pk.challenge); pk.user.id = b64u.toBytes(pk.user.id); if(pk.excludeCredentials){ for(const c of pk.excludeCredentials){ c.id = b64u.toBytes(c.id); } } }
	function toArrayBuffersForAuth(opts){ const pk=opts.publicKey; pk.challenge = b64u.toBytes(pk.challenge); if(pk.allowCredentials){ pk.allowCredentials = pk.allowCredentials.map(c=>({...c, id: b64u.toBytes(c.id)})); } }

	function buildRegisterPayload(cred){ const r=cred.response; return { id: cred.id, rawId: b64u.from(cred.rawId), type: cred.type, response: { attestationObject: b64u.from(r.attestationObject), clientDataJSON: b64u.from(r.clientDataJSON) } }; }
	function buildAuthPayload(cred){ const r=cred.response; return { id: cred.id, rawId: b64u.from(cred.rawId), type: cred.type, response: { authenticatorData: b64u.from(r.authenticatorData), clientDataJSON: b64u.from(r.clientDataJSON), signature: b64u.from(r.signature), userHandle: r.userHandle ? b64u.from(r.userHandle): null } }; }

	// Registration
	let regInFlight = false;
	async function register(){
		if(regInFlight) return; regInFlight = true; if(regBtn) regBtn.disabled=true; const done=()=>{regInFlight=false; if(regBtn) regBtn.disabled=false;};
		try {
			setMsg('取得通行密鑰註冊挑戰...');
			const optResp = await fetchJSON('/passkey/register/options', {cache:'no-store'});
			if(!optResp.json) throw new Error(optResp.error||'缺少 json');
			let opts = JSON.parse(optResp.json); if(!opts.publicKey) opts = { publicKey: opts }; const pk = opts.publicKey; if(!pk.challenge) throw new Error('缺少 challenge');
			const originalChallengeB64 = pk.challenge; // canonical to send back
			toArrayBuffersForRegister(opts);
			if(!navigator.credentials?.create) throw new Error('瀏覽器不支援 WebAuthn');
			const cred = await navigator.credentials.create(opts);
			const payload = buildRegisterPayload(cred);
			setMsg('提交通行密鑰驗證中...');
			const verify = await fetchJSON('/passkey/register/verify', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({credential: JSON.stringify(payload), client_expected_challenge: originalChallengeB64})});
			if(verify.registered){ setMsg('通行密鑰註冊成功 (ID: '+verify.credential_id+')', true); setTimeout(()=>location.reload(), 1200); }
			else throw new Error(verify.error||'註冊失敗');
		} catch(e){ console.error(logTag,'Register failed', e); setMsg('註冊失敗: '+ e.message, false); }
		finally { done(); }
	}

	async function performAuth(options, meta){ toArrayBuffersForAuth(options); const cred = await navigator.credentials.get({ publicKey: options.publicKey }); const payload = buildAuthPayload(cred); payload.challenge_id = meta.challenge_id; payload.client_expected_challenge = meta.canonical; return fetchJSON('/passkey/auth/verify', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({credential: JSON.stringify(payload), challenge_id: meta.challenge_id, client_expected_challenge: meta.canonical})}); }

	async function auth(){
		if(!navigator.credentials?.get){ return setMsg('瀏覽器不支援 WebAuthn', false); }
		setMsg('取得通行密鑰驗證挑戰...');
		try {
			const opt1 = await fetchJSON('/passkey/auth/options');
			if(!opt1.json) throw new Error(opt1.error||'缺少 json');
			let opts1 = JSON.parse(opt1.json); if(!opts1.publicKey) opts1 = { publicKey: opts1 }; const pk1=opts1.publicKey; if(!pk1.challenge) throw new Error('缺少 challenge');
			const challenge_id1 = opt1.challenge_id; const canonical1 = pk1.challenge;
			setMsg('執行通行密鑰驗證...');
			try {
				const v1 = await performAuth(opts1, {challenge_id: challenge_id1, canonical: canonical1});
				if(v1.authenticated){ setMsg('驗證成功 (ID: '+(v1.credential_id||'')+')', true); return; }
				throw new Error(v1.error||'驗證失敗');
			} catch(e1){
				const code = e1.resp && e1.resp.code; if(code==='challenge_mismatch'){ setMsg('挑戰不匹配，重新嘗試...', false); console.warn(logTag,'challenge_mismatch 觸發重試', e1.resp); }
				else if(code) { console.warn(logTag,'驗證失敗 code=', code, e1.resp); }
				else console.warn(logTag,'第一次驗證失敗', e1);
				// Retry flow
				const opt2 = await fetchJSON('/passkey/auth/options');
				if(!opt2.json) throw new Error(opt2.error||'第二次缺少 json');
				let opts2 = JSON.parse(opt2.json); if(!opts2.publicKey) opts2 = { publicKey: opts2 }; const pk2=opts2.publicKey; if(!pk2.challenge) throw new Error('第二次缺少 challenge');
				const challenge_id2 = opt2.challenge_id; const canonical2 = pk2.challenge;
				setMsg('重試通行密鑰驗證...');
				const v2 = await performAuth(opts2, {challenge_id: challenge_id2, canonical: canonical2});
				if(v2.authenticated){ setMsg('驗證成功 (重試) (ID: '+(v2.credential_id||'')+')', true); return; }
				throw new Error(v2.error||'重試驗證失敗');
			}
		} catch(e){ console.error(logTag,'Auth failed', e); setMsg('驗證失敗: '+ (e.resp?.error || e.message), false); }
	}

	if(regBtn) regBtn.addEventListener('click', register);
	if(authBtn) authBtn.addEventListener('click', auth);
})();
