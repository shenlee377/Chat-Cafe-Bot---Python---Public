document.addEventListener('DOMContentLoaded', () => {
	const $ = (s) => document.querySelector(s);
	const statusEl = $('#dc-status');
	const userLine = $('#dc-user-line');
	const userEl = $('#dc-user');
	const idLine = $('#dc-id-line');
	const idEl = $('#dc-id');
	const avatarEl = $('#dc-avatar');
	const relinkBtn = $('#dc-relink');
	const unlinkBtn = $('#dc-unlink');

	async function loadStatus() {
		try {
			const r = await fetch('/auth/discord/status', { headers: { 'Accept': 'application/json' } });
			if (!r.ok) throw new Error('status http ' + r.status);
			const j = await r.json();
			if (!j.logged_in) {
				statusEl.textContent = '請先登入再管理綁定。';
				relinkBtn.disabled = true; unlinkBtn.style.display = 'none';
				return;
			}
			if (j.linked) {
				statusEl.textContent = '已綁定';
				userEl.textContent = j.discord.display_name || j.discord.username || j.discord.id;
				idEl.textContent = j.discord.id || '-';
				userLine.style.display = '';
				idLine.style.display = '';
				if (j.discord.avatar_url) avatarEl.src = j.discord.avatar_url;
				unlinkBtn.style.display = '';
			} else {
				statusEl.textContent = '尚未綁定';
				userLine.style.display = 'none';
				idLine.style.display = 'none';
				unlinkBtn.style.display = 'none';
			}
		} catch (e) {
			statusEl.textContent = '讀取狀態失敗';
		}
	}

	relinkBtn?.addEventListener('click', () => {
		window.location.href = '/auth/connect_discord';
	});

	unlinkBtn?.addEventListener('click', async () => {
		if (!confirm('確定要解除與 Discord 的綁定嗎？')) return;
		try {
			const r = await fetch('/auth/unlink_discord', { method: 'POST' });
			if (r.ok) {
				await loadStatus();
			} else {
				alert('解除綁定失敗');
			}
		} catch {
			alert('解除綁定失敗');
		}
	});

	loadStatus();
});
