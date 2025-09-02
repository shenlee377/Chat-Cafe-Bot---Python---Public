// Consolidated Bot Management + Enhancements (merged from bot-manage.js + advanced features)
// 功能總覽：
// - 啟動/停止/重啟機器人
// - 顯示狀態 / 系統資源 / 使用統計 / Top commands
// - 取得日誌 (批次 / 即時增量 streaming)
// - Cog 模組載入 / 卸載 / 重載 / 全部重載 + UI 增強
// - Toast 通知
// - 防重複初始化

if(!window.__BOT_STATUS_MERGED__){
	window.__BOT_STATUS_MERGED__ = true;

	/**************** Toast ****************/
	function showToast(message, type = 'info') {
		let container = document.getElementById('toast-container');
		if (!container) {
			container = document.createElement('div');
			container.id = 'toast-container';
			container.style.position = 'fixed';
			container.style.top = '15px';
			container.style.right = '15px';
			container.style.zIndex = '2000';
			container.style.display = 'flex';
			container.style.flexDirection = 'column';
			container.style.gap = '8px';
			document.body.appendChild(container);
		}
		const toast = document.createElement('div');
		toast.className = `toast toast-${type}`;
		toast.textContent = message;
		Object.assign(toast.style, {
			background: type==='success' ? '#3ba55d' : type==='error' ? '#ed4245' : type==='warning' ? '#faa81a' : '#5865F2',
			color:'#fff',padding:'10px 14px',borderRadius:'6px',boxShadow:'0 2px 6px rgba(0,0,0,.4)',opacity:'0',transition:'.3s',fontSize:'14px'
		});
		container.appendChild(toast);
		requestAnimationFrame(()=> toast.style.opacity='1');
		setTimeout(()=>{ toast.style.opacity='0'; setTimeout(()=> toast.remove(), 400); }, 3200);
	}

	/**************** 基本控制與初始化 ****************/
	function authGuard(resp){
		if(resp && (resp.status===401||resp.status===403)){
			showToast('需要管理員登入','error');
			throw new Error('未授權');
		}
		return resp;
	}
	async function startBot() {
		try {
			const resp = authGuard(await fetch('/api/bot/start', {method:'POST', credentials:'include', headers:{'Content-Type':'application/json','X-Requested-With':'XMLHttpRequest'}}));
			const data = await resp.json();
			if(!resp.ok) throw new Error(data.message || data.error || '啟動失敗');
			showToast(data.message || '機器人啟動中','info');
			setTimeout(refreshStats, 3000);
		} catch(e){ showToast('啟動機器人失敗: '+e.message,'error'); }
	}
	async function stopBot() {
		if(!confirm('確定要關閉機器人嗎？')) return;
		try {
			const resp = authGuard(await fetch('/api/bot/stop', {method:'POST', credentials:'include', headers:{'Content-Type':'application/json','X-Requested-With':'XMLHttpRequest'}}));
			const data = await resp.json();
			if(!resp.ok) throw new Error(data.message || data.error || '停止失敗');
			showToast(data.message || '機器人已關閉','success');
			setTimeout(refreshStats, 2000);
		} catch(e){ showToast('關閉機器人失敗: '+e.message,'error'); }
	}
	async function restartBot() {
		if(!confirm('確定要重啟機器人嗎？')) return;
		try {
			const resp = authGuard(await fetch('/api/bot/restart', {method:'POST', credentials:'include', headers:{'Content-Type':'application/json','X-Requested-With':'XMLHttpRequest'}}));
			const data = await resp.json();
			if(!resp.ok) throw new Error(data.message || data.error || '重啟失敗');
			showToast(data.message || '機器人正在重啟','info');
			setTimeout(refreshStats, 5000);
		} catch(e){ showToast('重啟機器人失敗: '+e.message,'error'); }
	}

	async function fetchBotStatus(){
		try {
			const resp = authGuard(await fetch('/api/bot/status', {credentials:'include'}));
			if(!resp.ok) throw new Error('無法獲取機器人狀態');
			const data = await resp.json();
			const indicator = document.getElementById('bot-status-indicator');
			const statusText = document.getElementById('bot-status');
			let isRunning=false, isReady=false;
			switch(data.status){
				case 'online': indicator.className='status-indicator status-online'; isRunning=isReady=true; statusText.textContent='線上'; break;
				case 'starting': indicator.className='status-indicator status-warning'; isRunning=true; statusText.textContent='啟動中'; break;
				case 'stopping': indicator.className='status-indicator status-warning'; isRunning=true; statusText.textContent='正在下線中...'; break;
				case 'offline': case 'not_started': indicator.className='status-indicator status-error'; statusText.textContent='離線'; break;
				case 'error': indicator.className='status-indicator status-error'; statusText.textContent='錯誤'; break;
				default: isRunning = data.is_running; isReady = data.is_ready; indicator.className = isReady? 'status-indicator status-online': isRunning? 'status-indicator status-warning':'status-indicator status-error'; statusText.textContent = isReady? '線上': isRunning? '啟動中':'離線';
			}
			if(data.message) statusText.textContent = data.message;
			const map = {uptime:data.uptime||'未運行',version:data.version||'1.0.0', 'last-restart': data.last_restart? new Date(data.last_restart).toLocaleString():'—', latency: data.latency? data.latency+' ms':'N/A'};
			Object.entries(map).forEach(([id,val])=>{ const el=document.getElementById(id); if(el) el.textContent=val; });
			updateButtonsVisibility(isRunning,isReady);
		} catch(e){ console.error(e); updateButtonsVisibility(false,false); const st=document.getElementById('bot-status'); if(st) st.textContent='無法獲取'; }
	}

	function updateButtonsVisibility(isRunning,isReady){
		const startBtn=document.getElementById('startBotBtn');
		const stopBtn=document.getElementById('stopBotBtn');
		const restartBtn=document.getElementById('restartBotBtn');
		if(!startBtn||!stopBtn||!restartBtn) return;
		if(isReady){ startBtn.style.display='none'; stopBtn.style.display='inline-flex'; restartBtn.style.display='inline-flex'; startBtn.disabled=true; stopBtn.disabled=false; restartBtn.disabled=false; }
		else if(isRunning){ // 包含 starting 或 stopping 過渡狀態
			startBtn.style.display='none';
			stopBtn.style.display='inline-flex';
			restartBtn.style.display='none';
			startBtn.disabled=true; stopBtn.disabled=false; restartBtn.disabled=true;
		}
		else { startBtn.style.display='inline-flex'; stopBtn.style.display='none'; restartBtn.style.display='none'; startBtn.disabled=false; stopBtn.disabled=true; restartBtn.disabled=true; }
	}

	async function fetchSystemStats(){
		try { const r=authGuard(await fetch('/api/system/stats', {credentials:'include'})); if(!r.ok) throw 0; const d=await r.json();
			const cpu=parseFloat(d.resources.cpu_percent)||0; const memPct=parseFloat(d.resources.memory_percent)||0;
			const cpuEl=document.getElementById('cpu-usage'); const memEl=document.getElementById('memory-usage');
			if(cpuEl) cpuEl.textContent=cpu.toFixed(1)+'%'; if(memEl){ const usedMB=Math.round(d.resources.memory_used/1048576); const totMB=Math.round(d.system.memory_total/1048576); memEl.textContent=`${usedMB} MB / ${totMB} MB (${memPct.toFixed(1)}%)`; }
			const cpuBar=document.getElementById('cpu-bar'); if(cpuBar){ cpuBar.style.width=cpu+'%'; cpuBar.className='progress-fill'+(cpu>80?' cpu-danger':cpu>60?' cpu-warning':''); }
			const memBar=document.getElementById('memory-bar'); if(memBar){ memBar.style.width=memPct+'%'; memBar.className='progress-fill'+(memPct>80?' cpu-danger':memPct>60?' cpu-warning':''); }
			const py=document.getElementById('python-version'); const os=document.getElementById('os-info'); if(py) py.textContent=d.system.python_version; if(os) os.textContent=d.system.os+' '+d.system.os_version;
		} catch(e){ ['cpu-usage','memory-usage','python-version','os-info'].forEach(id=>{ const el=document.getElementById(id); if(el) el.textContent='無法獲取'; }); }
	}
	async function fetchUsageStats(){
		try { const r=authGuard(await fetch('/api/bot/usage', {credentials:'include'})); if(!r.ok) throw 0; const d=await r.json();
			const map={'guild-count':d.guild_count||'0','member-count':d.member_count||'0','channel-count':d.channel_count||'0','command-count':d.command_count||'0','voice-connections':d.voice_connections||'0'};
			Object.entries(map).forEach(([id,val])=>{ const el=document.getElementById(id); if(el) el.textContent=val; });
		} catch(e){ ['guild-count','member-count','channel-count','command-count','voice-connections'].forEach(id=>{ const el=document.getElementById(id); if(el) el.textContent='無法獲取'; }); }
	}
	async function fetchTopCommands(){
		try { const r=authGuard(await fetch('/api/bot/top-commands', {credentials:'include'})); if(!r.ok) throw 0; const d=await r.json(); const tbody=document.getElementById('cogs-tbody'); if(!tbody) return; if(!d.length){ tbody.innerHTML='<tr><td colspan="3" style="text-align:center;">沒有命令使用記錄</td></tr>'; return;} tbody.innerHTML=''; d.forEach(c=>{ const tr=document.createElement('tr'); tr.innerHTML=`<td>${c.command}</td><td>${c.usage_count} 次</td><td>${c.last_used}</td>`; tbody.appendChild(tr); }); } catch(e){ const tbody=document.getElementById('cogs-tbody'); if(tbody) tbody.innerHTML='<tr><td colspan="3" style="text-align:center;">無法獲取命令使用記錄</td></tr>'; }
	}
	async function fetchRecentLogs(){
		try { const r=authGuard(await fetch('/api/bot/logs', {credentials:'include'})); if(!r.ok) throw 0; const d=await r.json(); const term=document.getElementById('terminal'); if(!term) return; if(!d.logs||!d.logs.length){ term.innerHTML='<div class="loading">沒有可用的日誌記錄</div>'; return;} term.innerHTML=''; d.logs.forEach(l=>{ const div=document.createElement('div'); div.className='log-entry'; const levelClass=l.is_error? 'error': l.is_warning? 'warning':'info'; div.innerHTML=`<span class="timestamp">${l.timestamp||''}</span><span class="${levelClass}">[${l.level}]</span><span>${l.message}</span>`; term.appendChild(div); }); if(document.getElementById('auto-scroll-toggle')?.checked){ term.scrollTop=term.scrollHeight; } } catch(e){ const term=document.getElementById('terminal'); if(term && term.innerHTML.indexOf('登入')===-1) term.innerHTML='<div class="loading error">無法獲取日誌記錄</div>'; }
	}
	function setupLogControls(){ /* 保留占位 */ }
	async function refreshCogs(){
		try { const r=authGuard(await fetch('/api/bot/cogs', {credentials:'include'})); if(!r.ok) throw 0; const d=await r.json(); const tbody=document.getElementById('cogs-tbody'); if(!tbody) return; if(!d.cogs||!d.cogs.length){ tbody.innerHTML='<tr><td colspan="3" style="text-align:center;">沒有可用的模組</td></tr>'; return;} tbody.innerHTML=''; d.cogs.forEach(c=>{ const tr=document.createElement('tr'); const statusBadge=c.loaded? '<span style="color:#3ba55d;">已載入</span>':'<span style="color:#ed4245;">未載入</span>'; tr.innerHTML=`<td>${c.name}</td><td>${statusBadge}</td><td></td>`; tbody.appendChild(tr); }); } catch(e){ const tbody=document.getElementById('cogs-tbody'); if(tbody) tbody.innerHTML='<tr><td colspan="3" style="text-align:center;">無法獲取模組列表</td></tr>'; }
	}

	/**************** 增強：Cog 操作 + Raw Log Streaming ****************/
	const RAW_LOG_INTERVAL_MS = 3500; let rawLogPosition=0; let rawLogTimer=null; let autoScroll=true;
	function extractBaseName(fullName){ return fullName.split('.').pop(); }
	async function apiPost(url){ const resp=authGuard(await fetch(url,{method:'POST',credentials:'include',headers:{'X-Requested-With':'XMLHttpRequest'}})); const data=await resp.json().catch(()=>({})); if(!resp.ok) throw new Error(data.message||data.error||`HTTP ${resp.status}`); return data; }
	async function loadCog(full){ const base=extractBaseName(full); showToast(`載入 ${base}...`,'info'); try{ const d=await apiPost(`/api/bot/cogs/${encodeURIComponent(base)}/load`); showToast(d.message||'完成','success'); }catch(e){ showToast('載入失敗: '+e.message,'error'); } refreshCogs(); }
	async function unloadCog(full){ const base=extractBaseName(full); if(!confirm(`確定卸載 ${base}?`)) return; showToast(`卸載 ${base}...`,'info'); try{ const d=await apiPost(`/api/bot/cogs/${encodeURIComponent(base)}/unload`); showToast(d.message||'完成','success'); }catch(e){ showToast('卸載失敗: '+e.message,'error'); } refreshCogs(); }
	async function reloadCog(full){ const base=extractBaseName(full); showToast(`重新載入 ${base}...`,'info'); try{ const d=await apiPost(`/api/bot/cogs/${encodeURIComponent(base)}/reload`); showToast(d.message||'完成','success'); }catch(e){ showToast('重載失敗: '+e.message,'error'); } refreshCogs(); }
	async function reloadAllCogs(){ if(!confirm('確定重新載入所有模組？')) return; showToast('重新載入所有模組...','info'); try{ const d=await apiPost('/api/bot/cogs/reload_all'); showToast(d.message||'完成','success'); console.log('Reload all details:', d.details); }catch(e){ showToast('全部重載失敗: '+e.message,'error'); } refreshCogs(); }
	async function pollRawLog(){ try{ const r=authGuard(await fetch(`/api/bot/raw-log?position=${rawLogPosition}`, {credentials:'include'})); if(!r.ok) throw 0; const d=await r.json(); if(typeof d.position==='number'){ appendRawLog(d.content||''); rawLogPosition=d.position; } }catch(e){ /* ignore */ } finally { rawLogTimer=setTimeout(pollRawLog, RAW_LOG_INTERVAL_MS); } }
	function appendRawLog(text){ if(!text) return; const term=document.getElementById('terminal'); if(!term) return; if(term.querySelector('.loading')) term.innerHTML=''; const frag=document.createDocumentFragment(); text.split(/\n/).forEach(line=>{ if(!line) return; const div=document.createElement('div'); div.className='log-line-raw'; if(/ERROR|CRITICAL/.test(line)) div.classList.add('error'); else if(/WARNING/.test(line)) div.classList.add('warning'); div.textContent=line; frag.appendChild(div); }); term.appendChild(frag); if(autoScroll && document.getElementById('auto-scroll-toggle')?.checked){ term.scrollTop=term.scrollHeight; } }
	function startRawLog(){ if(rawLogTimer) return; const term=document.getElementById('terminal'); if(term && !term.innerHTML.trim()) term.innerHTML='<div class="loading">讀取日誌...</div>'; pollRawLog(); }
	function stopRawLog(){ if(rawLogTimer){ clearTimeout(rawLogTimer); rawLogTimer=null; } }
	function enhanceCogsUI(){ const tbody=document.getElementById('cogs-tbody'); if(!tbody) return; [...tbody.querySelectorAll('tr')].forEach(tr=>{ if(tr.dataset.enhanced) return; const tds=tr.querySelectorAll('td'); if(tds.length===3){ const name=tds[0].textContent.trim(); const statusHtml=tds[1].innerHTML; const loaded=/已載入/.test(statusHtml); const actionTd=tds[2]; actionTd.innerHTML=''; const mk=(label,cls,fn)=>{ const b=document.createElement('button'); b.className=`btn btn-sm ${cls} me-1`; b.textContent=label; b.onclick=fn; return b; }; if(loaded){ actionTd.appendChild(mk('重載','btn-warning', ()=>reloadCog(name))); actionTd.appendChild(mk('卸載','btn-danger', ()=>unloadCog(name))); } else { actionTd.appendChild(mk('載入','btn-success', ()=>loadCog(name))); } tr.dataset.enhanced='1'; } }); }
	function enhanceLogControls(){ const refreshBtn=document.getElementById('refreshLog'); if(refreshBtn && !refreshBtn.dataset.enhanced){ refreshBtn.dataset.enhanced='1'; const idle='即時日誌'; const active='停止即時'; refreshBtn.addEventListener('click', ()=>{ if(rawLogTimer){ stopRawLog(); refreshBtn.innerHTML='<i class="fas fa-play"></i>'+idle; showToast('已停止即時日誌','info'); } else { startRawLog(); refreshBtn.innerHTML='<i class="fas fa-stop"></i>'+active; showToast('開始即時日誌','success'); } }); startRawLog(); refreshBtn.innerHTML='<i class="fas fa-stop"></i>'+active; } const autoToggle=document.getElementById('auto-scroll-toggle'); if(autoToggle && !autoToggle.dataset.enhanced){ autoToggle.dataset.enhanced='1'; autoToggle.addEventListener('change', ()=> autoScroll=autoToggle.checked); }}

	/**************** 週期刷新 ****************/
	async function refreshStats(){ const icon=document.querySelector('#refreshBtn i'); if(icon) icon.style.transform='rotate(360deg)'; try { await Promise.all([fetchBotStatus(),fetchSystemStats(),fetchUsageStats(),fetchTopCommands(),fetchRecentLogs()]); } finally { setTimeout(()=>{ if(icon) icon.style.transform=''; },500); enhanceCogsUI(); }}

	/**************** 初始化 ****************/
	function initBotManagement(){ const startBtn=document.getElementById('startBotBtn'); const stopBtn=document.getElementById('stopBotBtn'); const restartBtn=document.getElementById('restartBotBtn'); if(startBtn) startBtn.disabled=false; if(stopBtn) stopBtn.disabled=false; if(restartBtn) restartBtn.disabled=false; refreshStats(); setupLogControls(); refreshCogs().then(()=> enhanceCogsUI()); enhanceLogControls(); setInterval(refreshStats, 30000); setTimeout(()=>{ const r=document.getElementById('refreshBtn'); r?.classList.remove('pulse'); },5000); }

	// Export to window
	Object.assign(window,{startBot,stopBot,restartBot,refreshStats,loadCog,reloadCog,reloadAllCogs,unloadCog});

	document.addEventListener('DOMContentLoaded', initBotManagement);
	if(document.readyState!=='loading') initBotManagement();
}

