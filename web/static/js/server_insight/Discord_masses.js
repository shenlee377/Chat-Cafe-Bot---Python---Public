// 族群 (Audience) 分佈頁面
(function(){
	const URL = '/server-insight/api/audience';
	const REFRESH_MS = 120000; // 2 分鐘
	let chart;

	function $(s){return document.querySelector(s);}  
	function el(tag, cls, html){
		const e=document.createElement(tag); if(cls) e.className=cls; if(html!==undefined) e.innerHTML=html; return e;
	}
	async function fetchJSON(){
		try{const r=await fetch(URL,{cache:'no-store'});return await r.json();}catch(e){return {status:'error', message:e.message};}
	}

	function renderSummary(data){
		const box = $('#audience-summary');
		if(!box) return;
		if(data.status!=='ok'){box.innerHTML='<div class="text-danger small">無法取得資料</div>';return;}
		const total = data.total||0;
		let html = '<div class="row g-2">';
		(data.labels||[]).forEach((lb,i)=>{
			const v = (data.data||[])[i] ?? 0;
			const pct = total? Math.round(v/total*100):0;
			html += `<div class="col-6 col-md-3"><div class="mini-metric p-2 rounded bg-dark-subtle h-100">
					<div class="text-muted small">${lb}</div>
					<div class="fw-semibold">${v} <span class="text-muted small">${pct}%</span></div></div></div>`;
		});
		html += '</div>';
		box.innerHTML = html;
		// 更新時間
		if(data.generated_at){
			box.appendChild(el('div','text-muted small mt-2','更新：'+ new Date(data.generated_at).toLocaleTimeString()));
		}
	}

	function renderPresence(data){
		const box = $('#audience-presence');
		if(!box) return;
		if(data.status!=='ok' || !data.presence){ box.innerHTML = '<div class="text-muted small">暫無線上狀態資料</div>'; return; }
		const map = [
			{k:'online', label:'線上', color:'text-success'},
			{k:'idle', label:'閒置', color:'text-warning'},
			{k:'dnd', label:'請勿打擾', color:'text-danger'},
			{k:'offline', label:'離線', color:'text-secondary'}
		];
		box.innerHTML='';
		map.forEach(m=>{
			const v = data.presence[m.k] ?? 0;
			const col = el('div','col-6 col-md-3');
			col.innerHTML = `<div class="mini-metric p-2 rounded bg-dark-subtle h-100">
				<div class="text-muted small"><i class="fa-solid fa-circle ${m.color} me-1"></i>${m.label}</div>
				<div class="fw-semibold">${v}</div>
			</div>`;
			box.appendChild(col);
		});
	}

	function renderComposition(data){
		const box = $('#audience-composition');
		if(!box) return;
		if(data.status!=='ok' || !data.composition){ box.innerHTML = ''; return; }
		const {bots=0, humans=0} = data.composition;
		box.innerHTML='';
		const items = [
			{label:'人類成員', value:humans, icon:'user'},
			{label:'機器人', value:bots, icon:'robot'}
		];
		items.forEach(it=>{
			const col = el('div','col-6 col-md-3');
			col.innerHTML = `<div class="mini-metric p-2 rounded bg-dark-subtle h-100">
				<div class="text-muted small"><i class="fa-solid fa-${it.icon} me-1"></i>${it.label}</div>
				<div class="fw-semibold">${it.value}</div>
			</div>`;
			box.appendChild(col);
		});
	}

	function renderRolesTop(data){
		const box = $('#audience-roles');
		if(!box) return;
		const roles = data.roles_top || [];
		if(data.status!=='ok' || !roles.length){ box.innerHTML = '<div class="text-muted small">暫無角色排行資料</div>'; return; }
		box.innerHTML='';
		roles.forEach(r=>{
			const badgeColor = r.color ? `style="--role-color:#${Number(r.color).toString(16).padStart(6,'0')};border-left:4px solid var(--role-color);"` : '';
			const col = el('div','col-12 col-md-6');
			col.innerHTML = `<div class="p-2 rounded bg-dark-subtle h-100" ${badgeColor}>
				<div class="d-flex justify-content-between align-items-center">
					<div class="text-truncate"><i class="fa-solid fa-tag text-info me-1"></i>${r.name}</div>
					<div class="fw-semibold">${r.count}</div>
				</div>
			</div>`;
			box.appendChild(col);
		});
	}

	function buildChart(data){
		const ctx = $('#audienceJoinChart')?.getContext('2d');
		if(!ctx) return;
		if(chart) chart.destroy();
		chart = new Chart(ctx, {
			type:'doughnut',
			data:{
				labels:data.labels||[],
				datasets:[{
					data:data.data||[],
					backgroundColor:['#4e79ff','#59c4a8','#ffb347','#e677af'],
					borderColor:'#222',
					borderWidth:1
				}]
			},
			options:{
				plugins:{legend:{labels:{color:'#ddd'}}},
				cutout:'55%'
			}
		});
	}

	async function refresh(){
		const data = await fetchJSON();
		if(data.status==='ok') buildChart(data);
		renderSummary(data);
		renderPresence(data);
		renderComposition(data);
		renderRolesTop(data);
	}

	document.addEventListener('DOMContentLoaded',()=>{
		if(!document.getElementById('audienceJoinChart')) return;
		refresh();
		setInterval(refresh, REFRESH_MS);
	});
})();

