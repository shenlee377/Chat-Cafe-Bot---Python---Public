// Spotify Settings Page Logic
(() => {
	const $ = (sel, ctx=document) => ctx.querySelector(sel);
	const $$ = (sel, ctx=document) => Array.from(ctx.querySelectorAll(sel));
	const api = {
		status: '/spotify/status',
		me: '/spotify/me',
		unlink: '/spotify/unlink',
		prefsGet: '/api/spotify/prefs',
		prefsSave: '/api/spotify/prefs/save',
		scopes: '/spotify/debug/scopes'
	};

	const state = {
		linked: false,
		commands: [],
		prefs: {},
		scopes: []
	};

	function show(el){ el && el.classList.remove('d-none'); }
	function hide(el){ el && el.classList.add('d-none'); }
	function setTxt(el, txt){ if(el) el.textContent = txt; }
	function alertMsg(msg,type='warn'){ const box = $('#sp-alert'); if(!box) return; box.textContent = msg; box.classList.remove('d-none','alert-warning','alert-danger'); box.classList.add(type==='error'?'alert-danger':'alert-warning'); }
	function successMsg(msg){ const box = $('#sp-success'); if(!box) return; box.textContent = msg; box.classList.remove('d-none'); setTimeout(()=>box.classList.add('d-none'), 3000); }
	function clearAlerts(){ ['#sp-alert','#sp-success'].forEach(id=>{ const el=$(id); if(el) el.classList.add('d-none'); }); }

	async function fetchJSON(url, opts={}){
		const r = await fetch(url, Object.assign({credentials:'include'}, opts));
		if(!r.ok) throw new Error(`HTTP ${r.status}`);
		return r.json().catch(()=>({}));
	}

	async function loadStatus(){
		try {
			const data = await fetchJSON(api.status + '?_=' + Date.now());
			state.linked = !!(data && data.linked);
			if(state.linked){
				setTxt($('#sp-account-badge'),'已連結'); $('#sp-account-badge').classList.replace('bg-secondary','bg-success');
				show($('#sp-unlink-btn')); hide($('#sp-link-btn'));
			} else {
				setTxt($('#sp-account-badge'),'未連結'); $('#sp-account-badge').classList.remove('bg-success'); $('#sp-account-badge').classList.add('bg-secondary');
				show($('#sp-link-btn')); hide($('#sp-unlink-btn'));
			}
		} catch(e){ console.warn(e); alertMsg('無法取得 Spotify 狀態'); }
	}

	async function loadProfile(){
		if(!state.linked) return;
		try {
			const me = await fetchJSON(api.me + '?_=' + Date.now());
			if(me && me.id){
				setTxt($('#sp-display-name'), me.display_name || '-');
				setTxt($('#sp-user-id'), me.id);
				setTxt($('#sp-product'), me.product || '-');
				if(me.scopes){ state.scopes = me.scopes.split(/\s+/).filter(Boolean); setTxt($('#sp-scopes-count'), state.scopes.length); }
			}
		} catch(e){ console.warn('loadProfile', e); }
	}

	// Mock command list (should fetch from API in future)
	const defaultCommands = [
		{ name: 'sp_profile', desc: '顯示 Spotify 使用者資料' },
		{ name: 'sp_playlists', desc: '列出播放清單' },
		{ name: 'sp_tracks', desc: '列出收藏曲目' },
		{ name: 'sp_search', desc: '搜尋 Spotify 資料' },
		{ name: 'sp_now', desc: '顯示目前播放狀態' },
		{ name: 'sp_play_uri', desc: '播放指定 URI 或恢復播放' },
		{ name: 'sp_pause', desc: '暫停播放' },
		{ name: 'sp_resume', desc: '恢復播放' },
		{ name: 'sp_next', desc: '下一首' },
		{ name: 'sp_prev', desc: '上一首' },
		{ name: 'sp_seek', desc: '跳轉到指定秒數' },
		{ name: 'sp_volume', desc: '調整音量' },
		{ name: 'sp_queue_add', desc: '加入佇列' },
		{ name: 'sp_devices', desc: '列出裝置' },
		{ name: 'sp_transfer', desc: '切換裝置' },
		{ name: 'sp_party', desc: '列出 / 建立 一起聽派對' },
		{ name: 'sp_party_join', desc: '加入派對' },
		{ name: 'sp_party_leave', desc: '離開派對' },
		{ name: 'sp_party_disband', desc: '解散派對' }
	];

	function renderCommandToggles(){
		const wrap = $('#sp-commands-list');
		if(!wrap) return;
		wrap.innerHTML = '';
		defaultCommands.forEach(cmd => {
			const enabled = state.prefs?.commands?.[cmd.name] !== false; // default true
			const id = 'cmd_' + cmd.name;
			const div = document.createElement('div');
			div.className = 'cmd-item';
			div.innerHTML = `
				<div class="flex-grow-1 pe-2">
					<div class="cmd-name">/${cmd.name}</div>
					<div class="cmd-desc">${cmd.desc}</div>
				</div>
				<div class="form-check form-switch m-0">
					<input class="form-check-input" type="checkbox" id="${id}" ${enabled?'checked':''} data-cmd="${cmd.name}">
				</div>`;
			wrap.appendChild(div);
		});
	}

		async function loadPrefs(){
			try {
				const data = await fetchJSON(api.prefsGet + '?_=' + Date.now());
				state.prefs = data.prefs || {};
				// apply toggles
				const map = {
					pref_show_in_site: 'show_in_site',
					pref_allow_sp_now_share: 'allow_sp_now_share',
					pref_mask_song_title: 'mask_song_title',
					pref_share_recent: 'share_recent',
					pref_party_allow_join: 'party_allow_join',
					pref_party_allow_follow_playback: 'party_allow_follow_playback',
					pref_party_allow_control: 'party_allow_control',
					pref_party_auto_end: 'party_auto_end',
					pref_block_dm_requests: 'block_dm_requests'
				};
				Object.entries(map).forEach(([id, key])=>{ const el = $('#'+id); if(el) el.checked = !!state.prefs[key]; });
				$('#pref_party_max_members').value = state.prefs.party_max_members ?? 10;
				$('#pref_rate_limit').value = state.prefs.rate_limit ?? 3;
				$('#pref_custom_status_template').value = state.prefs.custom_status_template || '';
				renderCommandToggles();
				setTxt($('#prefs-updated-at'), data.updated_at || '-');
				// 黑名單渲染
				renderBlacklist();
			} catch(e){ console.warn('loadPrefs', e); state.prefs = {}; renderCommandToggles(); renderBlacklist(); }
		}

		function renderBlacklist(){
			const list = $('#party_blacklist_list');
			if(!list) return;
			list.innerHTML = '';
			const arr = Array.isArray(state.prefs.party_blacklist) ? state.prefs.party_blacklist : [];
			if(arr.length === 0){
				list.innerHTML = '<li class="list-group-item text-muted">目前無黑名單</li>';
				return;
			}
			arr.forEach((item, idx) => {
				const li = document.createElement('li');
				li.className = 'list-group-item d-flex justify-content-between align-items-center';
				li.innerHTML = `<span>${item}</span><button type="button" class="btn btn-sm btn-outline-danger" data-idx="${idx}"><i class="fas fa-trash"></i></button>`;
				li.querySelector('button').onclick = function(){
					arr.splice(idx,1); state.prefs.party_blacklist = arr; renderBlacklist(); };
				list.appendChild(li);
			});
		}

		$('#party_blacklist_add')?.addEventListener('click', ()=>{
			const input = $('#party_blacklist_input');
			if(!input) return;
			const val = input.value.trim();
			if(!val) return;
			if(!Array.isArray(state.prefs.party_blacklist)) state.prefs.party_blacklist = [];
			if(state.prefs.party_blacklist.includes(val)) return;
			state.prefs.party_blacklist.push(val);
			input.value = '';
			renderBlacklist();
		});

		function collectPrefs(){
			const prefs = {};
			const map = {
				show_in_site: '#pref_show_in_site',
				allow_sp_now_share: '#pref_allow_sp_now_share',
				mask_song_title: '#pref_mask_song_title',
				share_recent: '#pref_share_recent',
				party_allow_join: '#pref_party_allow_join',
				party_allow_follow_playback: '#pref_party_allow_follow_playback',
				party_allow_control: '#pref_party_allow_control',
				party_auto_end: '#pref_party_auto_end',
				block_dm_requests: '#pref_block_dm_requests'
			};
			Object.entries(map).forEach(([k,sel])=>{ const el=$(sel); prefs[k] = !!(el && el.checked); });
			prefs.party_max_members = parseInt($('#pref_party_max_members').value)||10;
			prefs.rate_limit = Math.max(1, parseInt($('#pref_rate_limit').value)||3);
			prefs.custom_status_template = $('#pref_custom_status_template').value.trim();
			// commands
			prefs.commands = {};
			$$('#sp-commands-list input[data-cmd]').forEach(chk => { prefs.commands[chk.dataset.cmd] = chk.checked; });
			// 黑名單
			prefs.party_blacklist = Array.isArray(state.prefs.party_blacklist) ? state.prefs.party_blacklist : [];
			return prefs;
		}

	async function savePrefs(){
		clearAlerts();
		const payload = { prefs: collectPrefs() };
		try {
			const r = await fetch(api.prefsSave, { method:'POST', credentials:'include', headers:{'Content-Type':'application/json'}, body: JSON.stringify(payload) });
			const js = await r.json().catch(()=>({}));
			if(!r.ok || js.error){ throw new Error(js.error||'儲存失敗'); }
			successMsg('已儲存'); setTxt($('#prefs-updated-at'), js.updated_at || new Date().toISOString());
		} catch(e){ alertMsg(e.message||'儲存失敗','error'); }
	}

	async function unlink(){
		if(!confirm('確定要解除 Spotify 連結？這將刪除 token。')) return;
		try { await fetch(api.unlink,{method:'POST',credentials:'include'}); location.reload(); } catch(e){ alertMsg('解除失敗'); }
	}

	async function showScopesModal(){
		const body = $('#scopes-modal-body'); if(!body) return;
		body.textContent = '載入中...';
		try { const data = await fetchJSON(api.scopes+'?_='+Date.now()); const scopes = data.scopes || state.scopes || []; body.innerHTML = scopes.map(s=>`<div><code>${s}</code></div>`).join('') || '<div class="text-muted">無資料</div>'; }
		catch(e){ body.innerHTML = '<div class="text-danger">讀取失敗</div>'; }
		const modalEl = $('#scopesModal'); if(window.bootstrap && modalEl){ new bootstrap.Modal(modalEl).show(); }
	}

	function bind(){
		$('#sp-reload')?.addEventListener('click', ()=>{ loadAll(); });
		$('#sp-save')?.addEventListener('click', savePrefs);
		$('#sp-unlink-btn')?.addEventListener('click', unlink);
		$('#sp-link-btn')?.addEventListener('click', ()=>{ window.location.href='/spotify/oauth/start'; });
		$('#btn-show-scopes')?.addEventListener('click', showScopesModal);
		$('#btn-force-refresh')?.addEventListener('click', ()=>{ loadProfile(); });
		$('#btn-reset-advanced')?.addEventListener('click', ()=>{
			['pref_block_dm_requests','pref_rate_limit','pref_custom_status_template'].forEach(id=>{ const el=$('#'+id); if(!el) return; if(el.type==='checkbox') el.checked=false; else if(el.type==='number') el.value=3; else el.value=''; });
		});
	}

	async function loadAll(){
		clearAlerts();
		await loadStatus();
		await Promise.all([loadProfile(), loadPrefs()]);
	}

	document.addEventListener('DOMContentLoaded', ()=>{ bind(); loadAll(); });
})();
