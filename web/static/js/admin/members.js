// 成員管理頁面前端邏輯
// 功能：
// 1. 分頁載入 Discord 成員 (/api/members)
// 2. 搜尋成員 (/api/members/search)
// 3. 查看詳細資料 (/api/members/<id>)
// 4. 禁言 (/api/admin/members/<id>/timeout)
// 5. 踢出 (/api/admin/members/<id>/kick)
// 6. 封鎖 (/api/admin/members/<id>/block)
// 注意：所有 API 皆需管理員身分 (後端 admin_required)

// New Members Management Page Script (refactored for filtering, sorting, side-panel detail)
(function(){
	const membersListEl = document.getElementById('membersList');
	const paginationEl = document.getElementById('pagination');
	const searchInput = document.getElementById('searchInput');
	const searchButton = document.getElementById('searchButton');
	const sortSelect = document.getElementById('sortSelect');
	const roleFilter = document.getElementById('roleFilter');
	const clearFiltersBtn = document.getElementById('clearFilters');
	const memberStatsEl = document.getElementById('memberStats');
	const sideDetail = document.getElementById('sideDetail');

	const modalEl = document.getElementById('memberModal');
	const modalContent = document.getElementById('modalContent');
	const timeoutBtn = document.getElementById('timeoutButton');
	const kickBtn = document.getElementById('kickButton');
	const blockBtn = document.getElementById('blockButton');
	const closeBtn = modalEl?.querySelector('.close-btn');

	let currentPage = 1;
	let totalPages = 1;
	let currentMemberId = null;
	let searchMode = false;
	let searchTimer = null;
	let lastQuery = '';
	let lastFetchedPageData = [];
	let roleOptionsLoaded = false;

	function avatarUrl(member){
		try{const user = member.user||{};if(user.avatar){return `https://cdn.discordapp.com/avatars/${user.id}/${user.avatar}.png?size=128`;}
			const idx = user.id ? parseInt(user.id)%6:0;return `https://cdn.discordapp.com/embed/avatars/${idx}.png`;}catch{return 'https://cdn.discordapp.com/embed/avatars/0.png';}}
	function formatDate(iso){if(!iso) return '-';try{return new Date(iso).toLocaleString();}catch{return iso;}}
	function escapeHtml(str){if(str==null)return '';return String(str).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;');}
	function setLoading(msg='載入中...'){membersListEl.innerHTML = `<div class="loading-indicator">${msg}</div>`;}
	function setError(msg){membersListEl.innerHTML = `<div class="error-indicator">${msg}</div>`;}

	async function fetchJSON(url, options={}){
		try{const resp = await fetch(url,{credentials:'include',...options});
			if(resp.status===401||resp.status===403){let msg='未授權';try{const j=await resp.json();if(j.message)msg=j.message;}catch{}setError(msg+` <a href="/auth/login" style="color:#58a6ff;">登入</a>`);return null;}
			if(!resp.ok){console.warn('API error',resp.status);setError(`API 錯誤 (${resp.status})`);return null;}
			if((resp.headers.get('content-type')||'').includes('application/json')) return await resp.json();return null;}catch(e){console.error(e);setError('無法連線伺服器');return null;}}

	function statusClass(s){switch(String(s)){case 'online':return 'status-online';case 'idle':return 'status-idle';case 'dnd':return 'status-dnd';case 'offline':case 'invisible':return 'status-offline';default:return '';}}

	function renderMembers(members){
		lastFetchedPageData = members || [];
		if(!Array.isArray(members) || members.length===0){membersListEl.innerHTML = '<div class="loading-indicator">沒有成員資料</div>';return;}
		const html = members.map(m=>{const u=m.user||{};const name=u.global_name||u.username||'(無名稱)';
			const roles = (m.roles||[]).slice(0,6).map(r=>`<span class="role-chip" title="${r}">${r.substring(0,6)}</span>`).join('');
			const joinedShort = m.joined_at? formatRelative(m.joined_at):'-';
			return `<div class="member-card" data-id="${u.id}" tabindex="0" aria-label="Member ${escapeHtml(name)}">
				<div class="avatar-wrap"><img src="${avatarUrl(m)}" alt="avatar"><span class="status-dot ${statusClass(m.presence_status)}"></span></div>
				<div class="member-info">
					<div class="member-name">${escapeHtml(name)}${isLikelyBot(u)?'<span class="badge">BOT</span>':''}</div>
					<div class="member-meta"><span>ID: ${u.id||'-'}</span><span>加入: ${joinedShort}</span></div>
					<div class="role-chips">${roles}</div>
				</div>
			</div>`;}).join('');
		membersListEl.innerHTML = html;
	}

	function formatRelative(iso){try{const d=new Date(iso);const diff=Date.now()-d.getTime();const sec=Math.floor(diff/1000);if(sec<60) return `${sec}s`;const m=Math.floor(sec/60);if(m<60) return `${m}m`;const h=Math.floor(m/60);if(h<24) return `${h}h`;const day=Math.floor(h/24);if(day<30) return `${day}d`;return d.toLocaleDateString();}catch{return '-';}}
	function isLikelyBot(user){return !!user && /bot/i.test(user.username||'') && !user.global_name;}

	function renderPagination(){
		if(searchMode){paginationEl.innerHTML='';return;}
		if(totalPages<=1){paginationEl.innerHTML='';return;}
		let html='';
		const range = calcPageRange(currentPage,totalPages,2);
		html += `<button class="page-btn" data-page="prev" ${currentPage===1?'disabled':''}>«</button>`;
		range.forEach(p=>{if(p==='...'){html+='<span class="page-ellipsis">...</span>';return;}html+=`<button class="page-btn ${p===currentPage?'active':''}" data-page="${p}">${p}</button>`;});
		html += `<button class="page-btn" data-page="next" ${currentPage===totalPages?'disabled':''}>»</button>`;
		paginationEl.innerHTML=html;
	}
	function calcPageRange(cur,total,window){const pages=[];const start=Math.max(1,cur-window);const end=Math.min(total,cur+window);if(start>1){pages.push(1);if(start>2) pages.push('...');}for(let p=start;p<=end;p++) pages.push(p);if(end<total){if(end<total-1) pages.push('...');pages.push(total);}return pages;}

	async function loadMembers(page=1){
		searchMode=false;currentPage=page;setLoading('載入成員資料中...');
		const {sort,order} = parseSort(sortSelect.value);
		const roleFilterValues = Array.from(roleFilter.selectedOptions).map(o=>o.value).filter(Boolean);
		const roleParam = roleFilterValues.length? `&role=${encodeURIComponent(roleFilterValues.join(','))}`:'';
		const data = await fetchJSON(`/api/members?page=${page}&limit=25&sort=${sort}&order=${order}${roleParam}`);
		if(!data) return;
		totalPages = data.totalPages || 1;
		renderMembers(data.members||[]);
		renderPagination();
		updateStats(data);
		highlightActiveCard();
	}

	function updateStats(data){
		if(!data){memberStatsEl.textContent='—';return;}
		memberStatsEl.textContent = `總數: ${data.totalMembers} • 第 ${data.page}/${data.totalPages} 頁 (${data.source})`;
	}

	function parseSort(val){const [f,o]=val.split(':');return {sort:f, order:o};}

	async function searchMembers(keyword){
		const q=keyword.trim();if(!q){await loadMembers(1);return;}
		lastQuery=q;searchMode=true;setLoading('搜尋中...');
		const data = await fetchJSON(`/api/members/search?query=${encodeURIComponent(q)}`);
		if(!data) return;renderMembers(Array.isArray(data)? data : data.members);updateStats({totalMembers:(Array.isArray(data)?data:data.members).length,page:1,totalPages:1,source:'search'});renderPagination();}

	async function ensureRoles(){
		if(roleOptionsLoaded) return;roleFilter.innerHTML='<option disabled>載入角色中...</option>';
		const data = await fetchJSON('/api/roles');
		if(!data || data.error){roleFilter.innerHTML='';roleOptionsLoaded=true;return;}
		const roles = (data.roles||data)||[];roles.sort((a,b)=> (b.position||0)-(a.position||0));
		roleFilter.innerHTML = roles.map(r=>`<option value="${r.id}">${escapeHtml(r.name)}</option>`).join('');
		roleOptionsLoaded=true;
	}

	async function showMemberDetail(memberId, openModalIfMobile=true){
		currentMemberId = memberId; const mobile = window.matchMedia('(max-width:640px)').matches;
		const targetContainer = mobile ? modalContent : sideDetail;
		if(!mobile){ sideDetail.innerHTML='<div class="loading-indicator">載入中...</div>'; }
		else { modalContent.innerHTML='<div class="loading-indicator">載入中...</div>'; }
		if(mobile && openModalIfMobile) openModal();
		const data = await fetchJSON(`/api/members/${memberId}`);
		if(!data){targetContainer.innerHTML='<div class="error-indicator">無法取得成員資料</div>';return;}
		const u=data.user||{};const roles=(data.roles||[]).map(r=>`<span class="role-chip" title="${r}">${r}</span>`).join('');
		targetContainer.innerHTML=`<div class="detail-header">
			<img src="${avatarUrl(data)}" alt="avatar">
			<div>
				<div class="member-name">${escapeHtml(u.global_name||u.username||'(無名稱)')} ${isLikelyBot(u)?'<span class="badge">BOT</span>':''}</div>
				<div class="member-meta"><span>ID: ${u.id||'-'}</span><span>狀態: ${escapeHtml(data.status||'未知')}</span></div>
			</div>
		</div>
		<div class="separator"></div>
		<div class="detail-body">
			<div class="detail-row"><strong>暱稱:</strong> ${escapeHtml(data.nick||'-')}</div>
			<div class="detail-row"><strong>加入時間:</strong> ${formatDate(data.joined_at)}</div>
			<div class="detail-row"><strong>活動:</strong> ${escapeHtml(data.activity||'-')}</div>
			<div class="detail-row"><strong>身分組:</strong> ${roles || '<span class="text-dim">無</span>'}</div>
		</div>
		<div class="actions-inline">
			<button class="btn warn" id="inlineTimeout"><i class="fas fa-clock"></i> 禁言</button>
			<button class="btn danger" id="inlineKick"><i class="fas fa-door-open"></i> 踢出</button>
			<button class="btn danger-alt" id="inlineBlock"><i class="fas fa-ban"></i> 封鎖</button>
		</div>`;
		bindInlineActions();highlightActiveCard();
	}

	function bindInlineActions(){
		const t=document.getElementById('inlineTimeout');
		const k=document.getElementById('inlineKick');
		const b=document.getElementById('inlineBlock');
		t&&t.addEventListener('click',()=>handleTimeout());
		k&&k.addEventListener('click',()=>postAction(`/api/admin/members/${currentMemberId}/kick`,{}));
		b&&b.addEventListener('click',()=>postAction(`/api/admin/members/${currentMemberId}/block`,{}));
	}
	function handleTimeout(){const minutes=prompt('輸入禁言分鐘數 (預設 10)','10');if(minutes===null)return;const m=parseInt(minutes);if(isNaN(m)||m<=0){alert('分鐘數無效');return;}postAction(`/api/admin/members/${currentMemberId}/timeout`,{duration:m});}

	async function postAction(endpoint, body){
		if(!currentMemberId) return;const action = endpoint.split('/').pop();
		const confirmMsg = {timeout:'確定要禁言該成員嗎？',kick:'確定要踢出該成員嗎？',block:'確定要封鎖該成員嗎？'}[action]||'確定執行此操作？';
		if(!confirm(confirmMsg)) return;
		try{const resp=await fetch(endpoint,{method:'POST',credentials:'include',headers:{'Content-Type':'application/json'},body: body?JSON.stringify(body):'{}'});if(!resp.ok){const t=await resp.text();alert(`操作失敗 (${resp.status})\n${t}`);return;}alert('操作成功');loadMembers(currentPage);showMemberDetail(currentMemberId,false);}catch(e){console.error(e);alert('請求失敗');}}

	function highlightActiveCard(){const cards=[...document.querySelectorAll('.member-card')];cards.forEach(c=>c.classList.toggle('active', c.getAttribute('data-id')===String(currentMemberId)));}

	// Event Listeners
	membersListEl.addEventListener('click', e=>{const card=e.target.closest('.member-card');if(!card)return;const id=card.getAttribute('data-id');if(id) showMemberDetail(id);});
	membersListEl.addEventListener('keydown', e=>{if(e.key==='Enter'){const card=e.target.closest('.member-card');if(card){const id=card.getAttribute('data-id');showMemberDetail(id);}}});
	paginationEl.addEventListener('click', e=>{const btn=e.target.closest('.page-btn');if(!btn)return;const p=btn.getAttribute('data-page');if(p==='prev'&&currentPage>1) loadMembers(currentPage-1);else if(p==='next'&&currentPage<totalPages) loadMembers(currentPage+1);else if(/^[0-9]+$/.test(p)) loadMembers(parseInt(p));});
	searchButton.addEventListener('click',()=>searchMembers(searchInput.value));
	searchInput.addEventListener('input',()=>{clearTimeout(searchTimer);searchTimer=setTimeout(()=>searchMembers(searchInput.value),450);});
	searchInput.addEventListener('keydown',e=>{if(e.key==='Enter'){searchMembers(searchInput.value);}});
	sortSelect.addEventListener('change',()=>{currentPage=1;loadMembers(1);});
	roleFilter.addEventListener('change',()=>{currentPage=1;loadMembers(1);});
	clearFiltersBtn.addEventListener('click',()=>{searchInput.value='';Array.from(roleFilter.options).forEach(o=>o.selected=false);sortSelect.value='joined:desc';loadMembers(1);});

	timeoutBtn.addEventListener('click',()=>handleTimeout());
	kickBtn.addEventListener('click',()=>postAction(`/api/admin/members/${currentMemberId}/kick`,{}));
	blockBtn.addEventListener('click',()=>postAction(`/api/admin/members/${currentMemberId}/block`,{}));

	function openModal(){modalEl.style.display='block';document.body.classList.add('modal-open');}
	function closeModal(){modalEl.style.display='none';document.body.classList.remove('modal-open');}
	closeBtn?.addEventListener('click',closeModal);
	window.addEventListener('click',e=>{if(e.target===modalEl) closeModal();});
	document.addEventListener('keydown',e=>{if(e.key==='Escape') closeModal();});

	document.addEventListener('DOMContentLoaded',()=>{setLoading();ensureRoles();loadMembers(1);});
})();

/* 簡易樣式 (若 CSS 檔未定義) 可選：
.member-card { display:flex; background:#2f3136; padding:10px; border-radius:6px; margin:8px 0; cursor:pointer; transition:background .15s; }
.member-card:hover { background:#3a3d42; }
.member-avatar img { width:48px; height:48px; border-radius:50%; object-fit:cover; }
.member-info { margin-left:10px; font-size:14px; }
.member-name { font-weight:600; }
.pagination-controls { margin-top:12px; display:flex; gap:4px; flex-wrap:wrap; }
.pagination-controls .page-btn { background:#2f3136; color:#ddd; border:1px solid #444; padding:4px 10px; border-radius:4px; }
.pagination-controls .page-btn.active, .pagination-controls .page-btn:hover { background:#5865F2; color:#fff; }
.modal { display:none; position:fixed; z-index:1000; left:0; top:0; width:100%; height:100%; background:rgba(0,0,0,.6); }
.modal-content { background:#2f3136; margin:80px auto; padding:20px; border-radius:8px; width: min(600px,90%); color:#ddd; position:relative; }
.close-btn { position:absolute; right:12px; top:8px; cursor:pointer; font-size:24px; }
.action-btns { margin-top:15px; display:flex; gap:10px; }
#timeoutButton,#kickButton,#blockButton { background:#5865F2; color:#fff; border:none; padding:8px 14px; border-radius:4px; }
#timeoutButton:hover,#kickButton:hover,#blockButton:hover { background:#4752c4; }
*/
