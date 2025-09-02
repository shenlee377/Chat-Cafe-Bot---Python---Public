// Advanced user management page logic
async function fetchJSON(url, options = {}) {
	const resp = await fetch(url, {headers: {'Content-Type': 'application/json','X-Requested-With':'XMLHttpRequest'}, credentials:'same-origin', ...options});
	if(!resp.ok){
		let text = await resp.text();
		throw new Error(`HTTP ${resp.status} ${resp.statusText}: ${text}`);
	}
	return resp.json();
}

function log(msg){
	const box = document.getElementById('log');
	if(!box) return; const line = document.createElement('div');
	line.textContent = `[${new Date().toLocaleTimeString()}] ${msg}`;
	box.prepend(line);
}

async function loadUsers(){
	const page = parseInt(document.getElementById('page').value)||1;
	const pageSize = parseInt(document.getElementById('pageSize').value)||20;
	const search = (document.getElementById('search')?.value||'').trim();
	try {
		const data = await fetchJSON(`/api/admin/users?page=${page}&page_size=${pageSize}&search=${encodeURIComponent(search)}`);
		const tbody = document.querySelector('#usersTable tbody');
		tbody.innerHTML = '';
		data.items.forEach(u => {
			const tr = document.createElement('tr');
			const discord = (u.discord && u.discord.id) ? `${u.discord.username || ''} (${u.discord.id})` : '';
			const flags = [];
			if(u.is_admin) flags.push('<span class="flag admin">ADMIN</span>');
			if(u.banned) flags.push('<span class="flag banned">BANNED</span>');
			if(u.deleted) flags.push('<span class="flag deleted">DELETED</span>');
					const actions = [];
					actions.push(`<button class="btn btn-sm btn-secondary" data-act="reset" data-acct="${u.account}">重置密碼</button>`);
					if(!u.banned) actions.push(`<button class="btn btn-sm warn" data-act="ban" data-acct="${u.account}">Ban</button>`);
					else actions.push(`<button class="btn btn-sm btn-success" data-act="unban" data-acct="${u.account}">Unban</button>`);
					if(!u.deleted) actions.push(`<button class="btn btn-sm danger" data-act="delete" data-acct="${u.account}">刪除</button>`);
					else actions.push(`<button class="btn btn-sm btn-info" data-act="undelete" data-acct="${u.account}">恢復</button>`);
					actions.push(`<button class="btn btn-sm btn-dark" data-act="detail" data-acct="${u.account}">詳情</button>`);
					tr.innerHTML = `
				<td>${u.account || ''}</td>
				<td>${u.email || ''}</td>
				<td>${discord}</td>
				<td>${flags.join('')}</td>
				<td>${(u.created_at||'').split('T')[0]}</td>
						<td class="actions">${actions.join('')}</td>`;
			tbody.appendChild(tr);
		});
		document.getElementById('pagerInfo').textContent = `共 ${data.total} 筆，頁 ${data.page}`;
		log(`載入使用者 ${data.items.length} 筆 (page=${data.page})`);
	} catch(e){
		log('載入失敗: '+e.message);
	}
}

async function onTableClick(e){
	const btn = e.target.closest('button[data-act]');
	if(!btn) return;
	const act = btn.dataset.act; const account = btn.dataset.acct;
	if(!account) return;
	try {
			if(act==='reset'){
			if(!confirm(`重置 ${account} 密碼？`)) return;
			const resp = await fetchJSON(`/api/admin/users/${account}/reset_password`, {method:'POST', body: JSON.stringify({})});
			log(`重置完成 account=${account} ${resp.generated? '新臨時密碼='+resp.new_password:''}`);
			if(resp.generated){
				alert(`臨時密碼：${resp.new_password}`);
			}
		} else if(act==='ban'){
			const reason = prompt('Ban 原因：','違反規範');
			if(reason===null) return;
			await fetchJSON(`/api/admin/users/${account}/ban`, {method:'POST', body: JSON.stringify({reason})});
			log(`已 Ban ${account}`);
			loadUsers();
			} else if(act==='unban'){
				if(!confirm(`解除封鎖 ${account}？`)) return;
				await fetchJSON(`/api/admin/users/${account}/unban`, {method:'POST', body: JSON.stringify({})});
				log(`已解除封鎖 ${account}`);
				loadUsers();
		} else if(act==='delete'){
			const reason = prompt('刪除/停用原因 (軟刪除)：','管理操作');
			if(reason===null) return;
			if(!confirm(`確認將 ${account} 標記為 deleted？`)) return;
			await fetchJSON(`/api/admin/users/${account}`, {method:'DELETE', body: JSON.stringify({reason})});
			log(`標記刪除 ${account}`);
			loadUsers();
			} else if(act==='undelete'){
				if(!confirm(`恢復帳號 ${account}？`)) return;
				await fetchJSON(`/api/admin/users/${account}/undelete`, {method:'POST', body: JSON.stringify({})});
				log(`已恢復 ${account}`);
				loadUsers();
			} else if(act==='detail'){
				try {
					const d = await fetchJSON(`/api/admin/users/${account}`);
					alert(JSON.stringify(d, null, 2));
				} catch(err){
					log('取得詳情失敗: '+err.message);
				}
		}
	} catch(err){
		log(`${act} 失敗: ${err.message}`);
	}
}

document.addEventListener('DOMContentLoaded', () => {
		const btn = document.getElementById('loadUsersBtn');
	if(btn) btn.addEventListener('click', loadUsers);
		const searchBox = document.getElementById('search');
		if(searchBox) searchBox.addEventListener('keydown', e=>{ if(e.key==='Enter'){ loadUsers(); }});
	const tbody = document.querySelector('#usersTable tbody');
	if(tbody) tbody.addEventListener('click', onTableClick);
	loadUsers();
});

