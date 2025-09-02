async function refreshSpotifyStatus(){
  const statusEl = document.getElementById('spotify-status');
  const noteEl = document.getElementById('spotify-extra-note');
  const linkBtn = document.getElementById('spotify-link-btn');
  const unlinkBtn = document.getElementById('spotify-unlink-btn');
  const playerPanel = document.getElementById('player-panel');
  try {
    const res = await fetch('/spotify/status');
    const j = await res.json();
    if(!j.logged_in){
      statusEl.innerHTML = '<span class="text-warning">尚未登入</span>';
      linkBtn.disabled = true;
      unlinkBtn.classList.add('d-none');
      noteEl.textContent = '請先登入後再進行 Spotify 授權。';
      playerPanel?.classList.add('d-none');
      return;
    }
    linkBtn.disabled = false;
    if(!j.linked){
      statusEl.innerHTML = '<span class="text-danger">尚未連結</span>';
      linkBtn.classList.remove('d-none');
      unlinkBtn.classList.add('d-none');
      linkBtn.textContent = '開始連結';
      noteEl.textContent = '尚未連結，點擊「開始連結」。';
      playerPanel?.classList.add('d-none');
    } else {
      statusEl.innerHTML = `已連結：<strong>${j.display_name || j.id}</strong>`;
      linkBtn.textContent = '重新連結';
      unlinkBtn.classList.remove('d-none');
      noteEl.textContent = '如需更新權限可重新連結。';
      playerPanel?.classList.remove('d-none');
      loadPlayerState();
      loadDevices();
    }
  } catch (e) {
    statusEl.textContent = '讀取狀態失敗: ' + e;
  }
}

document.getElementById('spotify-link-btn').addEventListener('click', () => {
  window.location.href = '/spotify/oauth/start';
});

document.getElementById('spotify-unlink-btn').addEventListener('click', async () => {
  if(!confirm('確定要解除 Spotify 連結？')) return;
  const res = await fetch('/spotify/unlink', {method: 'POST'});
  if(res.ok){
    refreshSpotifyStatus();
  } else {
    alert('解除失敗');
  }
});

refreshSpotifyStatus();

// ================= 播放控制 =================

const playerStateEl = document.getElementById('player-state');
const volRange = document.getElementById('vol-range');
const volLabel = document.getElementById('vol-label');
const deviceSelect = document.getElementById('device-select');

function msToTime(ms){
  const s = Math.floor(ms/1000);
  return `${Math.floor(s/60)}:${(s%60).toString().padStart(2,'0')}`;
}

async function loadPlayerState(){
  if(!playerStateEl) return;
  playerStateEl.textContent = '載入中...';
  try {
    const res = await fetch('/spotify/player/state');
    const j = await res.json();
    if(j.error){
      playerStateEl.textContent = '狀態取得失敗: ' + j.error;
      return;
    }
    if(Object.keys(j).length === 0){
      playerStateEl.textContent = '沒有作用中播放裝置。';
      return;
    }
    const item = j.item || {};
    const name = item.name || '—';
    const artists = (item.artists||[]).map(a=>a.name).slice(0,3).join(', ');
    const progress = j.progress_ms || 0;
    const duration = item.duration_ms || 0;
    const isPlaying = j.is_playing;
    const device = (j.device||{}).name || '—';
    playerStateEl.innerHTML = `裝置: <strong>${device}</strong><br>狀態: ${isPlaying?'播放中':'暫停'}<br>曲目: ${name} - ${artists}<br>進度: ${msToTime(progress)} / ${msToTime(duration)}`;
  } catch(e){
    playerStateEl.textContent = '狀態錯誤: ' + e;
  }
}

async function simplePost(url, body){
  const res = await fetch(url, {method:'POST', headers:{'Content-Type':'application/json'}, body: body?JSON.stringify(body):null});
  if(!res.ok){
    const t = await res.text();
    throw new Error(t);
  }
  return res.json();
}

async function loadDevices(){
  if(!deviceSelect) return;
  deviceSelect.innerHTML = '<option>讀取中...</option>';
  try {
    const res = await fetch('/spotify/player/devices');
    const j = await res.json();
    if(j.error){
      deviceSelect.innerHTML = '<option>取得失敗</option>';
      return;
    }
    const list = j.devices || [];
    if(!list.length){
      deviceSelect.innerHTML = '<option value="">無裝置 (請先開啟 Spotify)</option>';
      return;
    }
    deviceSelect.innerHTML='';
    list.forEach(d=>{
      const opt = document.createElement('option');
      opt.value = d.id;
      opt.textContent = `${d.is_active?'* ':''}${d.name} (${d.type})`;
      deviceSelect.appendChild(opt);
    });
  } catch(e){
    deviceSelect.innerHTML = '<option>錯誤</option>';
  }
}

document.getElementById('btn-now')?.addEventListener('click', ()=>{loadPlayerState();});
document.getElementById('btn-prev')?.addEventListener('click', async ()=>{ try{ await simplePost('/spotify/player/previous'); loadPlayerState(); }catch(e){ alert('上一首失敗'); }});
document.getElementById('btn-next')?.addEventListener('click', async ()=>{ try{ await simplePost('/spotify/player/next'); loadPlayerState(); }catch(e){ alert('下一首失敗'); }});
document.getElementById('btn-play')?.addEventListener('click', async ()=>{ try{ await simplePost('/spotify/player/play'); loadPlayerState(); }catch(e){ alert('播放失敗'); }});
document.getElementById('btn-pause')?.addEventListener('click', async ()=>{ try{ await simplePost('/spotify/player/pause'); loadPlayerState(); }catch(e){ alert('暫停失敗'); }});
document.getElementById('btn-seek')?.addEventListener('click', async ()=>{ const s = parseInt(document.getElementById('seek-seconds').value,10); if(isNaN(s)||s<0){alert('秒數錯誤');return;} try{ await simplePost('/spotify/player/seek',{position_ms: s*1000}); loadPlayerState(); }catch(e){ alert('跳轉失敗'); }});
volRange?.addEventListener('input', ()=>{ volLabel.textContent = volRange.value + '%'; });
volRange?.addEventListener('change', async ()=>{ try{ await simplePost('/spotify/player/volume',{volume_percent: parseInt(volRange.value,10)}); }catch(e){ alert('音量設定失敗'); }});
document.getElementById('btn-queue')?.addEventListener('click', async ()=>{ const uri = document.getElementById('queue-uri').value.trim(); if(!uri){alert('請輸入 URI');return;} try{ await simplePost('/spotify/player/queue/add',{uri}); alert('已加入'); }catch(e){ alert('加入失敗'); }});
document.getElementById('btn-refresh-devices')?.addEventListener('click', ()=>{ loadDevices(); });
document.getElementById('btn-transfer')?.addEventListener('click', async ()=>{ const id = deviceSelect.value; if(!id){alert('請選擇裝置');return;} try{ await simplePost('/spotify/player/transfer',{device_id:id, play:true}); loadPlayerState(); loadDevices(); }catch(e){ alert('切換失敗'); }});

// 週期性更新狀態
setInterval(()=>{ if(!document.hidden){ loadPlayerState(); } }, 15000);
