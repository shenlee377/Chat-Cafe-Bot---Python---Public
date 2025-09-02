// 成長概覽頁面 JS
// 主要功能：
// 1. 取得 /api/summary 與 /api/growth 資料
// 2. 使用 Chart.js 繪製會員與語音房成長折線圖
// 3. 顯示快速指標與摘要卡
// 4. 支援時間範圍下拉選擇與自動刷新

(function() {
	const SUMMARY_URL = '/server-insight/api/summary';
	const GROWTH_URL = '/server-insight/api/growth';
	const REFRESH_INTERVAL_MS = 60000; // 60 秒

	let growthChart = null;
	let lastGrowthData = null;

	function $(sel) { return document.querySelector(sel); }
	function el(tag, cls, html) {
		const e = document.createElement(tag);
		if (cls) e.className = cls;
		if (html !== undefined) e.innerHTML = html;
		return e;
	}

	async function fetchJSON(url) {
		try {
			const r = await fetch(url, {cache:'no-store'});
			return await r.json();
		} catch (e) {
			return {status:'error', message:e.message};
		}
	}

	function renderSummary(data) {
		const box = $('#summary-card');
		if (!box) return;
		if (data.status !== 'ok' && data.status !== 'stale') {
			box.innerHTML = `<div class="text-danger small">摘要無法取得：${data.message || data.status}</div>`;
			return;
		}
		const items = [
			{label:'總成員', value:data.member_count, icon:'users'},
			{label:'線上', value:`${data.online_members}`, icon:'circle-dot', extra:`${Math.round(data.online_members / Math.max(data.member_count,1) *100)}%`},
			{label:'文字頻道', value:data.text_channels, icon:'hashtag'},
			{label:'語音頻道', value:data.voice_channels, icon:'microphone-lines'}
		];
		box.innerHTML = '';
		items.forEach(it => {
			const card = el('div','metric-item mb-2', `
				<div class="d-flex justify-content-between align-items-center">
					<div><i class="fa-solid fa-${it.icon} me-1 text-primary"></i>${it.label}</div>
					<div class="fw-bold">${it.value} ${it.extra? `<span class="text-muted small ms-1">${it.extra}</span>`:''}</div>
				</div>`);
			box.appendChild(card);
		});
		const ts = new Date(data.retrieved_at || Date.now());
		let meta = `更新：${ts.toLocaleTimeString()}`;
		if (data.status === 'stale') meta += '（快照）';
		box.appendChild(el('div','text-muted small mt-2', meta));
	}

	function buildGrowthChart(payload) {
		const ctx = $('#growthChart')?.getContext('2d');
		if (!ctx) return;
		if (growthChart) {
			growthChart.destroy();
		}
		growthChart = new Chart(ctx, {
			type:'line',
			data:{
				labels: payload.labels,
				datasets:[
					{
						label:'成員數',
						data: payload.members,
						borderColor:'#4e79ff',
						backgroundColor:'rgba(78,121,255,0.15)',
						tension:.25,
						pointRadius:2
					},
					{
						label:'語音房數',
						data: payload.voice_rooms,
						borderColor:'#ffb347',
						backgroundColor:'rgba(255,179,71,0.20)',
						tension:.25,
						pointRadius:2,
						yAxisID:'y2'
					}
				]
			},
			options:{
				responsive:true,
				interaction:{mode:'index', intersect:false},
				stacked:false,
				plugins:{
					legend:{labels:{color:'#ddd'}},
					tooltip:{callbacks:{}}
				},
				scales:{
					y:{
						beginAtZero:true,
						ticks:{color:'#ccc'}
					},
						y2:{
							beginAtZero:true,
							position:'right',
							grid:{drawOnChartArea:false},
							ticks:{color:'#ccc'}
						},
					x:{ticks:{color:'#bbb'}}
				}
			}
		});
	}

	function renderGrowthMeta(data) {
		const meta = $('#growth-meta');
		if (!meta) return;
		if (data.status !== 'ok') { meta.textContent = '成長資料取得失敗'; return; }
		const members = data.members;
		if (!members?.length) { meta.textContent = '尚無歷史資料'; return; }
		const first = members[0];
		const last = members[members.length-1];
		const diff = last - first;
		const pct = data.member_growth_percent;
		const arrow = diff > 0 ? '▲' : (diff < 0 ? '▼' : '→');
		meta.innerHTML = `期間成員：<span class="fw-bold">${first}</span> → <span class="fw-bold">${last}</span> (${arrow} ${diff}，${pct}%)`;
	}

	function renderQuickMetrics(dataGrowth, dataSummary) {
		const box = $('#quick-metrics');
		if (!box) return;
		if (dataGrowth.status !== 'ok') { box.innerHTML = '<div class="text-danger small">無法載入</div>'; return; }
		const members = dataGrowth.members;
		const last = members[members.length-1];
		const prev = members[members.length-2] ?? last;
		const dayDelta = last - prev;
		const voiceLast = dataGrowth.voice_rooms[dataGrowth.voice_rooms.length-1];
		const summaryOk = (dataSummary && dataSummary.status==='ok');
		const onlineRatio = summaryOk ? Math.round(dataSummary.online_members / Math.max(dataSummary.member_count,1)*100) : null;
		const metrics = [
			{label:'區間成長率', value:`${dataGrowth.member_growth_percent}%`},
			{label:'前日差異', value:(dayDelta>=0?'+':'')+dayDelta},
			{label:'最新語音房', value:voiceLast},
			{label:'線上比例', value: onlineRatio!=null? onlineRatio+'%':'—'}
		];
		box.innerHTML = '';
		metrics.forEach(m => {
			const col = el('div','col-6 col-md-3');
			col.innerHTML = `<div class="mini-metric p-2 rounded bg-dark-subtle h-100">
				<div class="text-muted small">${m.label}</div>
				<div class="fw-semibold fs-6">${m.value}</div>
			</div>`;
			box.appendChild(col);
		});
	}

	async function loadAll() {
		const daySel = $('#growth-days');
		const days = daySel ? parseInt(daySel.value,10) : 30;
		const [summary, growth] = await Promise.all([
			fetchJSON(SUMMARY_URL),
			fetchJSON(`${GROWTH_URL}?days=${days}`)
		]);
		renderSummary(summary);
		if (growth.status==='ok') {
			lastGrowthData = growth;
			buildGrowthChart(growth);
		}
		renderGrowthMeta(growth);
		renderQuickMetrics(growth, summary);
	}

	function setupEvents() {
		const daySel = $('#growth-days');
		if (daySel) daySel.addEventListener('change', loadAll);
	}

	function initAutoRefresh() {
		setInterval(loadAll, REFRESH_INTERVAL_MS);
	}

	document.addEventListener('DOMContentLoaded', () => {
		if (!document.getElementById('growthChart')) return; // guard: only on this page
		setupEvents();
		loadAll();
		initAutoRefresh();
	});
})();

