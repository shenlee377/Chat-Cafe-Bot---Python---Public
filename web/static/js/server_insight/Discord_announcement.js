// 公告 (Announcements) 頁面
(function(){
	const URL = '/server-insight/api/announcements';
	const REFRESH_MS = 60000; // 60 秒
	let activityChart;

	function $(s){return document.querySelector(s);}  
	async function fetchJSON(){
		try{const r=await fetch(URL,{cache:'no-store'});return await r.json();}catch(e){return {status:'error', message:e.message};}
	}

	function renderSummary(data){
		const el = $('#ann-summary');
		if(!el) return;
		if(data.status!=='ok') {el.innerHTML='<p class="error">無法載入公告資料</p>';return;}
		el.innerHTML = `
			<div class="metric"><span class="label">公告頻道數</span><span class="value">${data.announcement_channels}</span></div>
			<div class="metric"><span class="label">活動指標</span><span class="value">${data.estimated_activity_score}</span></div>
			<div class="metric"><span class="label">24h 公告數</span><span class="value">${data.events_24h ?? 0}</span></div>
			<div class="metric"><span class="label">24h 平均字數</span><span class="value">${data.avg_content_length_24h ?? 0}</span></div>
		`;
		const ts = $('#ann-last-updated');
		if(ts) ts.textContent = data.generated_at ? new Date(data.generated_at).toLocaleTimeString() : new Date().toLocaleTimeString();
		// Top channels list if available
		const topWrapId = 'ann-top-channels';
		let topWrap = document.getElementById(topWrapId);
		if(!topWrap){
			 topWrap = document.createElement('div');
			 topWrap.id = topWrapId;
			 topWrap.className = 'top-channels';
			 el.parentElement?.appendChild(topWrap);
		}
		if(Array.isArray(data.top_channels_24h) && data.top_channels_24h.length){
			 topWrap.innerHTML = '<h4 style="margin-top:1rem;">Top 公告頻道 (24h)</h4>' +
			 '<ul>'+ data.top_channels_24h.map(c=>`<li>${c.channel_name || c.channel_id}: ${c.count}</li>`).join('') + '</ul>';
		} else {
			 topWrap.innerHTML = '';
		}
	}

	function buildActivity(data){
		const ctx = $('#annActivityChart')?.getContext('2d');
		if(!ctx) return;
		// 時間序列暫以最近 events_24h 內的 created_at 轉成每小時 bin
		let labels = [];
		let counts = [];
		if(Array.isArray(data.recent_events) && data.recent_events.length){
			const hourMap = {};
			data.recent_events.forEach(ev=>{
				if(!ev.created_at) return;
				const hour = ev.created_at.substring(0,13).replace('T',' '); // YYYY-MM-DD HH
				hourMap[hour] = (hourMap[hour]||0)+1;
			});
			labels = Object.keys(hourMap).sort();
			counts = labels.map(l=>hourMap[l]);
		} else {
			labels = ['無資料'];
			counts = [0];
		}
		if(activityChart) activityChart.destroy();
		activityChart = new Chart(ctx, {
			type:'bar',
			data:{ labels, datasets:[{label:'公告數 (最近)', data:counts, backgroundColor:'#4e79ff'}] },
			options:{
				plugins:{legend:{display:false}},
				scales:{y:{beginAtZero:true, ticks:{color:'#ccc'}}, x:{ticks:{color:'#ccc'}}},
				animation:{duration:400}
			}
		});
	}

	let latestEvents = [];
	function populateTable(data){
		const tbody = $('#ann-table tbody');
		if(!tbody) return;
		if(data.status!=='ok' || !Array.isArray(data.recent_events)){
			tbody.innerHTML = '<tr><td colspan="6" style="text-align:center;opacity:.6;">無公告事件</td></tr>';
			return;
		}
		latestEvents = data.recent_events;
		renderRange(30);
	}

	function renderRange(days){
		const tbody = $('#ann-table tbody');
		if(!tbody) return;
		const cutoff = Date.now() - days*86400000;
		const rows = latestEvents.filter(ev=>{
			if(!ev.created_at) return false;
			try{ return new Date(ev.created_at).getTime() >= cutoff; }catch(e){ return false; }
		}).map(ev=>{
			const time = ev.created_at ? ev.created_at.replace('T',' ').slice(0,16) : '';
			return `<tr>
				<td>${time}</td>
				<td>${ev.channel_name||ev.channel_id}</td>
				<td>${ev.content_length}</td>
				<td>${(ev.mentions_roles||0)+(ev.mentions_users||0)}</td>
				<td>${ev.attachments||0}</td>
				<td>${ev.reactions||0}</td>
			</tr>`;
		}).join('');
		tbody.innerHTML = rows || `<tr><td colspan="6" style="text-align:center;opacity:.6;">所選區間無資料</td></tr>`;
	}

	function setupRangeButtons(){
		const wrap = document.querySelector('.range-btns');
		if(!wrap) return;
		wrap.addEventListener('click',e=>{
			if(e.target.tagName!=='BUTTON') return;
			[...wrap.querySelectorAll('button')].forEach(b=>b.classList.remove('active'));
			e.target.classList.add('active');
			renderRange(parseInt(e.target.dataset.range,10));
		});
	}

	async function refresh(){
		const data = await fetchJSON();
		renderSummary(data);
		buildActivity(data);
		populateTable(data);
	}

		document.addEventListener('DOMContentLoaded',()=>{
			if(!document.getElementById('annActivityChart')) return;
			setupRangeButtons();
			refresh();
			setInterval(refresh, REFRESH_MS);
		});
})();

