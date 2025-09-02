// 互動 (Engagement) 頁面
(function(){
	const URL = '/server-insight/api/engagement';
	const HEATMAP_URL = '/server-insight/api/heatmap';
	const RETENTION_URL = '/server-insight/api/retention';
	const REFRESH_MS = 30000; // 30 秒
	let gaugeChart, voiceChart, heatmapChart;

	function $(s){return document.querySelector(s);}  
	async function fetchJSON(){
		try{const r=await fetch(URL,{cache:'no-store'});return await r.json();}catch(e){return {status:'error', message:e.message};}
	}

	function buildGauge(ratio){
		const ctx = $('#onlineGauge')?.getContext('2d');
		if(!ctx) return;
		if(gaugeChart) gaugeChart.destroy();
		gaugeChart = new Chart(ctx, {
			type:'doughnut',
			data:{
				labels:['線上','離線'],
				datasets:[{
					data:[ratio, Math.max(0,100-ratio)],
					backgroundColor:['#4e79ff','#2d2f33'],
					borderWidth:0
				}]
			},
			options:{
				plugins:{legend:{display:false}},
				cutout:'70%',
				animation:{duration:500}
			}
		});
	}

	function buildVoice(participants){
		const ctx = $('#voiceParticipantsChart')?.getContext('2d');
		if(!ctx) return;
		if(voiceChart) voiceChart.destroy();
		voiceChart = new Chart(ctx, {
			type:'bar',
			data:{
				labels:['語音參與'],
				datasets:[{
					data:[participants],
					backgroundColor:'#ffb347'
				}]
			},
			options:{
				plugins:{legend:{display:false}},
				scales:{
					y:{beginAtZero:true, ticks:{color:'#ccc'}},
					x:{ticks:{color:'#ccc'}}
				},
				animation:{duration:400}
			}
		});
	}

	function updateMeta(data){
		const onlineMeta = $('#onlineRatioMeta');
		const voiceMeta = $('#voiceMeta');
		if (data.status!=='ok') {
			if(onlineMeta) onlineMeta.textContent='—';
			if(voiceMeta) voiceMeta.textContent='—';
			return;
		}
		if(onlineMeta) onlineMeta.textContent = `${data.online_members}/${data.member_count}`;
		if(voiceMeta) voiceMeta.textContent = `${data.voice_participants}`;
	}

	async function refresh(){
		const data = await fetchJSON();
		if(data.status==='ok'){
			buildGauge(data.online_ratio);
			buildVoice(data.voice_participants);
		}
		updateMeta(data);
		// heatmap & retention 每 2 次 (60 秒) 更新一次避免壓力
		if(!refresh._count) refresh._count=0; refresh._count++;
		if(refresh._count % 2 === 1) return;
		loadHeatmap();
		loadRetention();
	}

	async function loadHeatmap(){
		try {
			const r = await fetch(HEATMAP_URL,{cache:'no-store'}); const j = await r.json();
			if(j.status!=='ok') return;
			const m = j.matrix || [];
			const ctx = document.getElementById('heatmapCanvas')?.getContext('2d');
			if(!ctx) return;
			// 將 7x24 轉成 dataset (Chart.js matrix plugin 不用；用 bar 堆疊替代簡易可視化)
			// 這裡簡化：展平成一維 7*24 = 168，x 軸 index，顏色深度依值
			const flat = []; const labels = [];
			for(let d=0; d<m.length; d++){
				for(let h=0; h<24; h++){
					labels.push(`${d}-${h}`); flat.push(m[d][h]||0);
				}
			}
			const max = Math.max(1,...flat);
			const colors = flat.map(v=>`rgba(78,121,255,${(v/max)||0})`);
			if(heatmapChart) heatmapChart.destroy();
			heatmapChart = new Chart(ctx, {
				type:'bar',
				data:{labels,datasets:[{data:flat, backgroundColor:colors, borderWidth:0}]},
				options:{
					plugins:{legend:{display:false},tooltip:{callbacks:{title:(items)=> items.map(it=>{const [d,h]=it.label.split('-');return `週${d} 時${h}`;})}}},
					scales:{x:{display:false},y:{display:false}},
					animation:false
				}
			});
		}catch(e){/* ignore */}
	}

	async function loadRetention(){
		try {
			const r = await fetch(RETENTION_URL,{cache:'no-store'}); const j = await r.json();
			const tbody = document.querySelector('#retentionTable tbody');
			if(!tbody) return;
			if(j.status!=='ok'){tbody.innerHTML='<tr><td colspan="4" class="text-center text-muted">無法載入</td></tr>';return;}
			if(!Array.isArray(j.cohorts) || j.cohorts.length===0){tbody.innerHTML='<tr><td colspan="4" class="text-center text-muted">暂无資料</td></tr>';return;}
			tbody.innerHTML = j.cohorts.slice(-12).map(c=>`<tr><td>${c.cohort}</td><td>${c.new_users}</td><td>${c.retention7_pct}%</td><td>${c.retention30_pct}%</td></tr>`).join('');
		}catch(e){
			const tbody = document.querySelector('#retentionTable tbody');
			if(tbody) tbody.innerHTML='<tr><td colspan="4" class="text-center text-muted">錯誤</td></tr>';
		}
	}

	document.addEventListener('DOMContentLoaded',()=>{
		if(!document.getElementById('onlineGauge')) return;
		refresh();
		setInterval(refresh, REFRESH_MS);
	});
})();

