async function fetchJSON(url, opts={}) {
	const r = await fetch(url, {credentials:'include', headers:{'Content-Type':'application/json'}, ...opts});
	if (!r.ok) {
		let txt = await r.text();
		throw new Error(`HTTP ${r.status} ${txt}`);
	}
	return r.json();
}

function showStatus(msg, ok=true){
	const el = document.getElementById('notify-status');
	el.textContent = msg; el.className = 'status '+(ok?'ok':'err'); el.style.display='block';
	setTimeout(()=>{ el.style.opacity='0'; setTimeout(()=>{el.style.display='none';el.style.opacity='1';},600); }, 3800);
}

async function loadSettings(){
	try {
		const data = await fetchJSON('/api/user/notifications');
		document.getElementById('dm_enabled').checked = !!data.dm_enabled;
		document.getElementById('web_enabled').checked = !!data.web_enabled;
		const la = document.getElementById('login_alerts'); if (la) la.checked = !!data.login_alerts;
		const sa = document.getElementById('spotify_alerts'); if (sa) sa.checked = !!data.spotify_alerts;
		['security_alerts','payment_alerts','note_alerts'].forEach(id=>{const el=document.getElementById(id); if(el) el.checked = !!data[id];});
		const adminBox = document.getElementById('admin_bot_alerts');
		if (adminBox) adminBox.checked = !!data.admin_bot_alerts;
	} catch(e){
		showStatus('載入失敗: '+e.message,false);
	}
}

async function saveSettings(ev){
	ev.preventDefault();
	try {
		const body = {
			dm_enabled: document.getElementById('dm_enabled').checked,
			web_enabled: document.getElementById('web_enabled').checked,
			login_alerts: document.getElementById('login_alerts').checked,
			spotify_alerts: document.getElementById('spotify_alerts').checked,
			security_alerts: document.getElementById('security_alerts').checked,
			payment_alerts: document.getElementById('payment_alerts').checked,
			note_alerts: document.getElementById('note_alerts').checked,
		};
		const adminBox = document.getElementById('admin_bot_alerts');
		if (adminBox) body.admin_bot_alerts = adminBox.checked;
		await fetchJSON('/api/user/notifications', {method:'POST', body: JSON.stringify(body)});
		showStatus('已儲存');
		if (body.web_enabled && 'Notification' in window && Notification.permission==='default') {
			try { await Notification.requestPermission(); } catch(_){}
		}
	} catch(e){
		showStatus('儲存失敗: '+e.message,false);
	}
}

function initNotifySettings(){
	try { loadSettings(); } catch(e){ console.error(e); }
	const form = document.getElementById('notify-form');
	if (form){ form.addEventListener('submit', saveSettings); }
	const testAllBtn = document.getElementById('testAllBtn');
	if (testAllBtn){
		testAllBtn.addEventListener('click', async ()=>{
			let webNoticeDone = false;
			try {
				if (document.getElementById('web_enabled').checked && 'Notification' in window){
					if (Notification.permission === 'default'){
						try { await Notification.requestPermission(); } catch(_){ }
					}
					if (Notification.permission === 'granted'){
						new Notification('網站通知測試', { body: '這是一則網站內通知測試。'});
						webNoticeDone = true;
					}
				}
				if (!document.getElementById('dm_enabled').checked){
					showStatus((webNoticeDone?'已顯示網站通知，':'')+'請先勾選接收私訊通知以測試 Discord DM', false);return;
				}
				testAllBtn.disabled = true; const old = testAllBtn.innerHTML; testAllBtn.dataset.old = old; testAllBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> 測試中';
				const res = await fetchJSON('/api/user/notifications/test_dm', {method:'POST', body: JSON.stringify({})});
				let base = webNoticeDone ? '網站通知 OK；' : '';
				if (res.ok){
					if (res.immediate_sent){
						showStatus(base+'已立即發送 Discord 測試私訊 (亦已佇列)');
					} else if (res.error){
						showStatus(base+'Discord 立即發送失敗，已佇列：'+res.error, false);
					} else {
						showStatus(base+'Discord 已佇列等待機器人送出');
					}
				} else {
					showStatus(base+'Discord 測試回應異常', false);
				}
			} catch(e){
				showStatus('測試失敗: '+e.message,false);
				console.error(e);
			} finally {
				try { testAllBtn.innerHTML = testAllBtn.dataset.old || '<i class="fas fa-vial"></i> 測試通知 (Discord + 網站)'; testAllBtn.disabled = false; } catch(_){ }
			}
		});
	}
}

if (document.readyState === 'loading'){
	document.addEventListener('DOMContentLoaded', initNotifySettings);
} else {
	initNotifySettings();
}
