// 2FA Add / Enable Frontend Logic
// Handles initialization, verification enabling, cancellation, and basic UX states.
(function(){
	const root = document.querySelector('[data-twofa-root]');
	if(!root) return;
	const btnInit = root.querySelector('#inline-init');
	const setupPanel = root.querySelector('#inline-setup');
	const btnEnable = root.querySelector('#inline-enable');
	const btnCancel = root.querySelector('#inline-cancel');
	const msg = root.querySelector('#inline-msg');
	const qrImg = root.querySelector('#inline-qr');
	const otpUri = root.querySelector('#inline-otp-uri');
	const codeInput = root.querySelector('#inline-code');

	const setMsg = (text, type) => {
		msg.textContent = text || '';
		msg.classList.remove('text-success','text-danger','text-warning');
		if(type==='success') msg.classList.add('text-success');
		else if(type==='error') msg.classList.add('text-danger');
		else if(type==='warn') msg.classList.add('text-warning');
	};

	const resetPanel = () => {
		setupPanel.hidden = true;
		qrImg.removeAttribute('src');
		otpUri.textContent='';
		codeInput.value='';
		btnInit.disabled=false;
	};

	btnInit?.addEventListener('click', async () => {
		btnInit.disabled = true;
		setMsg('產生 QR Code 中 ...');
		try {
			const r = await fetch('/2fa/init', {method:'POST', headers:{'X-Requested-With':'fetch'}});
			const j = await r.json();
			if(!r.ok || j.error){
				setMsg(j.error || '初始化失敗', 'error');
				btnInit.disabled=false; return;
			}
			// 安全起見不顯示 raw secret (後端已不回傳 secret)。
			setupPanel.hidden = false;
			qrImg.src = 'data:image/png;base64,' + j.qr_png_base64;
			otpUri.textContent = j.otp_uri || '';
			setMsg('請使用驗證器 App 掃描並輸入 6 位數字。');
			codeInput.focus();
		} catch(e){
			console.error(e);
			setMsg('網路錯誤，請稍後再試。', 'error');
			btnInit.disabled=false;
		}
	});

	btnEnable?.addEventListener('click', async ()=>{
		const raw = codeInput.value.trim();
		if(!/^\d{6}$/.test(raw)){
			setMsg('請輸入 6 位數字驗證碼', 'warn');
			codeInput.focus();
			return;
		}
		setMsg('驗證中 ...');
		btnEnable.disabled = true;
		try {
			const r = await fetch('/2fa/enable', {method:'POST', headers:{'Content-Type':'application/json','X-Requested-With':'fetch'}, body: JSON.stringify({code: raw})});
			const j = await r.json();
			if(r.ok && j.enabled){
				setMsg('2FA 啟用成功 ✔', 'success');
				// 鎖定 UI
				codeInput.disabled = true;
				btnEnable.remove();
				btnCancel.remove();
				btnInit.remove();
			} else {
				setMsg(j.error || '啟用失敗', 'error');
				btnEnable.disabled = false;
			}
		} catch(e){
			console.error(e);
			setMsg('網路錯誤，請稍後再試。', 'error');
			btnEnable.disabled = false;
		}
	});

	btnCancel?.addEventListener('click', ()=>{
		setMsg('已取消。');
		resetPanel();
	});

	// Enter key triggers enable when inside code input
	codeInput?.addEventListener('keyup', (e)=>{
		if(e.key === 'Enter') btnEnable?.click();
	});
})();
