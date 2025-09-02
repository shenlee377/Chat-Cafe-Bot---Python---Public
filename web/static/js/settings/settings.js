// settings.html Spotify 卡片增強
document.addEventListener('DOMContentLoaded', () => {
	const statusEl = document.getElementById('spotify-status');
	const linkBtn = document.getElementById('spotify-link-btn');
	const unlinkBtn = document.getElementById('spotify-unlink-btn');
	const manageBtn = document.getElementById('spotify-manage-btn');
	const refreshBtn = document.getElementById('spotify-refresh-btn');
	const extraBox = document.getElementById('spotify-extra');
	const productBadge = document.getElementById('spotify-product-badge');
	const scopesBadge = document.getElementById('spotify-scopes-badge');
	if(!statusEl) return;

	async function refresh() {
		try {
			const r = await fetch('/spotify/status?_=' + Date.now());
			const j = await r.json();
			if(!j.logged_in){
				statusEl.textContent = '請先登入再連結 Spotify。';
				linkBtn.style.display='inline-block';
				unlinkBtn.style.display='none';
				manageBtn.style.display='none';
				refreshBtn.style.display='none';
				extraBox.style.display='none';
				return;
			}
			if(!j.linked){
				statusEl.textContent = '尚未連結。';
				linkBtn.style.display='inline-block';
				unlinkBtn.style.display='none';
				manageBtn.style.display='none';
				refreshBtn.style.display='inline-block';
				extraBox.style.display='none';
			} else {
				statusEl.textContent = `已連結：${j.display_name || j.id}`;
				linkBtn.style.display='none';
				unlinkBtn.style.display='inline-block';
				manageBtn.style.display='inline-block';
				refreshBtn.style.display='inline-block';
				extraBox.style.display='block';
				productBadge.textContent = j.product ? j.product : '方案未知';
				try {
					const scopesRes = await fetch('/spotify/debug/scopes?_=' + Date.now());
					if(scopesRes.ok){
						const scopesJson = await scopesRes.json();
						scopesBadge.textContent = 'Scopes: ' + (scopesJson.scopes ? scopesJson.scopes.length : 0);
					}
				} catch {}
			}
		} catch(e){
			statusEl.textContent = '狀態讀取失敗';
		}
	}

	linkBtn?.addEventListener('click', ()=>{ window.location.href='/spotify/oauth/start'; });
	unlinkBtn?.addEventListener('click', async ()=>{
		if(!confirm('確定要解除 Spotify 連結？')) return;
		try {
			const r = await fetch('/spotify/unlink',{method:'POST'});
			if(r.ok){ refresh(); }
			else { alert('解除失敗'); }
		} catch { alert('解除失敗'); }
	});
	refreshBtn?.addEventListener('click', refresh);
	refresh();
});
