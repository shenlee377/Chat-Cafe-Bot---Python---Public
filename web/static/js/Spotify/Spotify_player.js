(function(){
  // Mini/Expanded Spotify Player Controller
  const qs = sel => document.querySelector(sel);
  const on = (el, evt, fn) => el && el.addEventListener(evt, fn);

  const state = {
    expanded: false,
    playing: false,
    track: null,
    progressMs: 0,
    durationMs: 0,
    volume: 0.7,
    lyrics: { lines: [], idx: -1 },
  // lyrics rendering cache/diff helpers
  lyricsKey: null,
  lastLyricsIdx: -1,
  lyricsCount: 0,
  lyricsUserScrollUntil: 0,
  autoScroll: false,
  devices: [],
  // scrub/drag state
  scrubbing: false,
  scrubMs: 0,
  trackId: null,
  };

  // Elements
  const el = {
    mini: qs('#sp-mini-player'),
    expandPanel: qs('#sp-expanded'),
    swipeIndicator: qs('.sp-swipe-indicator'),
    // mini
    art: qs('#mp-art'), title: qs('#mp-title'), artist: qs('#mp-artist'),
    lyricsLine: qs('#mp-lyrics-line'),
    btnPrev: qs('#mp-prev'), btnPlay: qs('#mp-play'), btnNext: qs('#mp-next'), btnExpand: qs('#mp-expand'),
    // expanded
  xpArt: qs('#xp-art'), xpTitle: qs('#xp-title'), xpArtist: qs('#xp-artist'),
  xpProgressBar: qs('#xp-progress'), xpProgressWrap: qs('#xp-progress-wrap'),
  xpProgressHandle: qs('#xp-progress-handle'),
  xpProgressTip: qs('#xp-progress-tip'),
    xpElapsed: qs('#xp-elapsed'), xpTotal: qs('#xp-total'),
    xpPrev: qs('#xp-prev'), xpPlay: qs('#xp-play'), xpNext: qs('#xp-next'),
    xpVolume: qs('#xp-volume'), xpVolumeVal: qs('#xp-volume-val'),
    xpLyrics: qs('#xp-lyrics'),
    xpToggleScroll: qs('#xp-lyrics-autoscroll'),
    xpToggleTs: qs('#xp-lyrics-ts'),
  xpLyOffsetDec: qs('#xp-lyrics-offset-dec'), xpLyOffsetInc: qs('#xp-lyrics-offset-inc'),
  xpLyOffsetVal: qs('#xp-lyrics-offset-val'), xpLyOffsetReset: qs('#xp-lyrics-offset-reset'),
    xpFontDown: qs('#xp-lyrics-font-dec'), xpFontUp: qs('#xp-lyrics-font-inc'),
    xpLyricsCopy: qs('#xp-lyrics-copy'),
    xpJumpCurrent: qs('#xp-jump-current'),
    xpClose: qs('#xp-close'),
  // tabs
  tabLyrics: qs('#xp-tab-lyrics'),
  tabDevices: qs('#xp-tab-devices'),
  secLyrics: qs('#xp-lyrics-section'),
  secDevices: qs('#xp-devices-section'),
  devList: qs('#xp-devices-list'),
  devRefresh: qs('#xp-refresh-devices'),
  };

  if(!el.mini){ return; }
  // 標記頁面存在迷你播放器，讓主內容留出底部空間
  try{ document.body.classList.add('has-mini-player'); }catch(_e){}

  // 將展開層移動到 <body> 直接子層，避免受任何父層 stacking context 影響（例如頂欄/抽屜的 z-index）
  try{
    if(el.expandPanel && el.expandPanel.parentElement !== document.body){
      document.body.appendChild(el.expandPanel);
    }
  }catch(_e){}

  // Ownership/view-only detection from page root
  const root = document.querySelector('.spotify-root');
  const isOwner = root?.getAttribute('data-is-owner') === '1';
  const targetUser = root?.getAttribute('data-target-user') || '';
  const isViewOnly = !isOwner && !!targetUser;

  function msToClock(ms){ ms=Math.max(0,ms|0); const s=Math.floor(ms/1000); const m=(s/60)|0; const ss=(s%60).toString().padStart(2,'0'); return `${m}:${ss}`; }

  function setExpanded(v){
    state.expanded = !!v;
    if(!el.expandPanel) return;
    el.expandPanel.classList.toggle('d-none', !state.expanded);
    // ARIA states
    try{
      const btn = el.btnExpand;
      if(btn){ btn.setAttribute('aria-expanded', state.expanded? 'true':'false'); }
      el.expandPanel.setAttribute('aria-hidden', state.expanded? 'false':'true');
    }catch(_e){}
    document.body.classList.toggle('sp-expanded-open', state.expanded);
  // 可選：展開時鎖 body 捲動
  document.body.style.overflow = state.expanded ? 'hidden' : '';
  // Focus management: move focus to dialog on open and restore on close
  try{
    if(state.expanded){
      // Save previous focus before moving focus to panel
      state._lastFocus = document.activeElement;
      el.expandPanel.focus();
      enableFocusTrap(true);
    } else {
      enableFocusTrap(false);
      if(state._lastFocus && typeof state._lastFocus.focus==='function') state._lastFocus.focus();
    }
  }catch(_e){}
  // 桌面展開時，強制顯示歌詞欄，避免分頁狀態遺留造成空白
  try{
    const isDesktop = window.matchMedia('(min-width: 992px)').matches;
    if(state.expanded && isDesktop){
      if(el.tabLyrics) el.tabLyrics.classList.add('active');
      if(el.tabDevices) el.tabDevices.classList.remove('active');
      if(el.secLyrics) el.secLyrics.classList.remove('d-none');
      if(el.secDevices) el.secDevices.classList.add('d-none');
  }
  }catch(_e){}
  }

  // Public API: allow Spotify.js to push state/lyrics into this component via events
  window.SpMiniPlayer = {
    updatePlayback(payload){
      // payload: {playing, progressMs, durationMs, track:{name,artists[],album.images[]}}
      state.playing = !!payload.playing;
      // 若正在拖曳，僅更新曲目與總長度，不覆寫預覽中的進度
      if(!state.scrubbing){
        state.progressMs = payload.progressMs|0;
      }
      state.durationMs = payload.durationMs|0;
      const newTrack = payload.track || null;
      // 曲目變更時，終止拖曳狀態避免錯位
      const newId = newTrack && (newTrack.id || (newTrack.name+':' + (newTrack.artists?.[0]?.name||'')) ) || null;
      if(state.trackId && newId && state.trackId !== newId){ state.scrubbing = false; }
      state.track = newTrack;
      state.trackId = newId;
      render();
      // 若展開且允許自動捲動，在播放進行中時盡量保持目前行居中
      maybeAutoScroll(false);
    },
    updateLyrics(lyrics){
      // lyrics: {lines:[{t,text}], idx, key?}
      const incoming = lyrics || { lines: [], idx: -1 };
      const incomingKey = incoming.key || computeLyricsKey(incoming.lines);
      const needRebuild = (state.lyricsKey !== incomingKey) || ((state.lyricsCount|0) !== ((incoming.lines||[]).length|0));

      // Always keep mini preview up-to-date
      state.lyrics = { lines: incoming.lines||[], idx: incoming.idx|0 };
      renderLyricsPreview();

      // Expanded panel: rebuild only when key/length changed, otherwise just toggle active line
      if(state.expanded && el.xpLyrics){
        if(needRebuild){
          state.lyricsKey = incomingKey;
          state.lyricsCount = (incoming.lines||[]).length|0;
          renderLyricsFull(true);
          // 強制捲動一次至目前行
          maybeAutoScroll(true);
        } else {
          const prevIdx = state.lastLyricsIdx;
          updateActiveLyricLine(incoming.idx|0);
          if(prevIdx !== (incoming.idx|0)){
            maybeAutoScroll(false);
          }
        }
      }
    },
  setVolume(v){ if(typeof v==='number'){ state.volume = Math.max(0, Math.min(1, v)); if(el.xpVolume){ el.xpVolume.value = Math.round(state.volume*100); el.xpVolumeVal.textContent = Math.round(state.volume*100)+'%'; } } },
  // Optional APIs for keyboard shortcuts / external controls
  adjustVolume(delta){
    const cur = Math.max(0, Math.min(1, (state.volume||0) + (delta||0)));
    state.volume = cur;
    if(el.xpVolume){ el.xpVolume.value = String(Math.round(cur*100)); el.xpVolume.dispatchEvent(new Event('input')); }
  },
  toggleMute(){
    const prev = state.volume||0;
    if(prev>0){ state._prevVol = prev; }
    const to = (state.volume>0) ? 0 : (state._prevVol && state._prevVol>0 ? state._prevVol : 1);
    state.volume = to;
    if(el.xpVolume){ el.xpVolume.value = String(Math.round(to*100)); el.xpVolume.dispatchEvent(new Event('input')); }
  },
  toggleAutoScroll(){
    const v = autoScrollEnabled();
    const nv = !v;
    localStorage.setItem('spotify.panel.lyricsAutoScroll', nv ? '1':'0');
    localStorage.setItem('sp.lyrics.autoscroll', nv ? '1':'0');
    state.autoScroll = nv;
    if(el.xpToggleScroll){
      el.xpToggleScroll.classList.toggle('active', nv);
      el.xpToggleScroll.setAttribute('aria-pressed', nv? 'true':'false');
    }
    if(nv){ maybeAutoScroll(true); }
  },
  };

  function render(){
    const t = state.track;
    const artUrl = t?.album?.images?.[0]?.url || '';
    if(el.art){ el.art.src = artUrl; }
    if(el.xpArt){ el.xpArt.src = artUrl; }
    if(el.title){ el.title.textContent = t?.name || '—'; }
    if(el.artist){ el.artist.textContent = (t?.artists||[]).map(a=>a.name).join(', ') || ''; }
    if(el.xpTitle){ el.xpTitle.textContent = t?.name || '—'; }
    if(el.xpArtist){ el.xpArtist.textContent = (t?.artists||[]).map(a=>a.name).join(', ') || ''; }

    const playIcon = state.playing ? 'fa-pause' : 'fa-play';
    [el.btnPlay, el.xpPlay].forEach(btn=>{
      if(!btn) return;
      btn.innerHTML = `<i class="fa ${playIcon}"></i>`;
    });

    if(el.xpElapsed){ el.xpElapsed.textContent = msToClock(state.scrubbing ? state.scrubMs : state.progressMs); }
    if(el.xpTotal){ el.xpTotal.textContent = msToClock(state.durationMs); }
    if(el.xpProgressBar){
      const basis = state.scrubbing ? state.scrubMs : state.progressMs;
      const pct = state.durationMs? Math.min(100, Math.max(0, (basis/state.durationMs)*100)) : 0;
      el.xpProgressBar.style.width = pct.toFixed(1)+'%';
      try{
        el.xpProgressBar.setAttribute('aria-valuenow', String(basis|0));
        el.xpProgressBar.setAttribute('aria-valuemin', '0');
        el.xpProgressBar.setAttribute('aria-valuemax', String(state.durationMs|0));
      }catch(_e){}
      // Update slider ARIA on wrap and handle position
      try{
        if(el.xpProgressWrap){
          el.xpProgressWrap.setAttribute('aria-valuemin','0');
          el.xpProgressWrap.setAttribute('aria-valuemax', String(state.durationMs|0));
          el.xpProgressWrap.setAttribute('aria-valuenow', String(basis|0));
          el.xpProgressWrap.setAttribute('aria-valuetext', `${msToClock(basis)} / ${msToClock(state.durationMs)}`);
        }
        if(el.xpProgressHandle){ el.xpProgressHandle.style.left = pct.toFixed(2)+'%'; }
      }catch(_e){}
    }

    renderLyricsPreview();
    if(state.expanded){ renderLyricsFull(); }
  }

  function renderLyricsPreview(){
    if(!el.lyricsLine) return;
    const idx = state.lyrics.idx|0;
    const line = state.lyrics.lines?.[idx];
    const newText = line?.text || '';
    
    // Only update if text actually changed to avoid unnecessary DOM updates
    if(el.lyricsLine.textContent !== newText) {
      el.lyricsLine.textContent = newText;
      
      // Add subtle animation for new lyrics
      if(newText && el.lyricsLine.textContent) {
        el.lyricsLine.style.opacity = '0.7';
        requestAnimationFrame(() => {
          el.lyricsLine.style.opacity = '';
        });
      }
    }
  }

  function renderLyricsFull(force){
    const container = el.xpLyrics; if(!container) return;
    const lines = state.lyrics.lines || [];
    
    // Enhanced rendering with better performance
    const currentIdx = state.lyrics.idx|0;
    
    if(!lines.length) {
      container.innerHTML = '<div class="text-muted lyrics-not-found">查無歌詞或未提供同步歌詞</div>';
      return;
    }
    
    // If not forced and key/length unchanged, skip full rebuild
    if(!force && container._lyricsKey === state.lyricsKey && container._lyricsCount === lines.length){
      updateActiveLyricLine(state.lyrics.idx|0);
      return;
    }

    // Build HTML string for better performance than createElement loop
    const isClickable = isOwner && !isViewOnly;
    container.classList.toggle('lyrics-clickable', isClickable);
    
    const lyricsHTML = lines.map((ln, i) => {
      const isActive = i === currentIdx;
      const timestamp = ln.t || ln.ts || 0;
      const text = escapeHtml(ln.text || '');
      const timeStr = formatTime(timestamp);
      
      return `<div class="lyric-line ${isActive ? 'active' : ''}" data-ts="${timestamp}" data-index="${i}">
        <span class="ts">${timeStr}</span>
        <span class="tx">${text}</span>
      </div>`;
    }).join('');
    
    container.innerHTML = lyricsHTML;
    container._lyricsKey = state.lyricsKey;
    container._lyricsCount = lines.length;

    // 建立使用者捲動偵測，以抑制自動捲動一段時間
    bindLyricsScrollSuppression();
    
    // Bind click events for owners only
    if(isClickable && !container._clickBound) {
      container.addEventListener('click', handleLyricClick, false);
      container._clickBound = true;
    }
  }

  function updateActiveLyricLine(idx){
    const container = el.xpLyrics; if(!container) return;
    const prev = container.querySelector('.lyric-line.active');
    if(prev) prev.classList.remove('active');
    const next = container.querySelector(`.lyric-line[data-index="${idx}"]`);
    if(next) next.classList.add('active');
    state.lastLyricsIdx = idx;
  }

  function computeLyricsKey(lines){
    try{
      if(!Array.isArray(lines) || !lines.length) return 'empty';
      const n = Math.min(5, lines.length);
      let sig = '';
      for(let i=0;i<n;i++){
        const ln = lines[i];
        sig += String(ln.t||ln.ts||0) + '|' + (ln.text||'') + '\n';
      }
      sig += '#' + lines.length;
      return sig;
    }catch(_e){ return 'unk'; }
  }

  function bindLyricsScrollSuppression(){
    if(!el.xpLyrics || el.xpLyrics._boundScrollSup) return;
    el.xpLyrics._boundScrollSup = true;
    const sup = (ms)=>{ state.lyricsUserScrollUntil = Date.now() + (ms||3000); };
    let lastTop = el.xpLyrics.scrollTop;
    el.xpLyrics.addEventListener('scroll', ()=>{
      // 忽略自動捲動造成的變化（由標記控制）
      if(state._isAutoScrolling) return;
      const cur = el.xpLyrics.scrollTop;
      if(Math.abs(cur - lastTop) > 4){ sup(3500); }
      lastTop = cur;
    }, {passive:true});
    // 滑輪/觸控手勢 -> 視為明確的使用者操作，延長抑制
    el.xpLyrics.addEventListener('wheel', ()=> sup(5000), {passive:true});
    let tsY = null, tsAt = 0;
    el.xpLyrics.addEventListener('touchstart', (e)=>{ tsY = e.touches[0].clientY; tsAt = Date.now(); }, {passive:true});
    el.xpLyrics.addEventListener('touchmove', (e)=>{
      if(tsY==null) return; const dy = Math.abs(e.touches[0].clientY - tsY); if(dy>18 && Date.now()-tsAt>80) sup(6000);
    }, {passive:true});
    el.xpLyrics.addEventListener('touchend', ()=>{ tsY=null; }, {passive:true});
  }

  function autoScrollEnabled(){
    // 以本模組內狀態為主，若未初始化則讀 localStorage
    if(typeof state.autoScroll !== 'boolean'){
      const v = localStorage.getItem('spotify.panel.lyricsAutoScroll') === '1' || localStorage.getItem('sp.lyrics.autoscroll') === '1';
      state.autoScroll = !!v;
    }
    return !!state.autoScroll;
  }

  function maybeAutoScroll(force){
    // 僅在展開模式、存在內容、允許自動捲動且未被使用者捲動抑制時執行
    if(!state.expanded || !el.xpLyrics) return;
    if(!autoScrollEnabled() && !force) return;
    if(Date.now() <= (state.lyricsUserScrollUntil||0) && !force) return;
    const idx = state.lyrics.idx|0;
    const active = el.xpLyrics.querySelector('.lyric-line.active') || el.xpLyrics.querySelector(`.lyric-line[data-index="${idx}"]`);
    if(!active) return;
    centerLine(active);
    state.lastLyricsIdx = idx;
  }

  function centerLine(lineEl){
    // 將目前行置中顯示；平滑捲動並避免觸發使用者捲動抑制
    if(!el.xpLyrics) return;
    const host = el.xpLyrics;
    const hostTop = host.scrollTop;
    const viewH = host.clientHeight;
    const target = Math.max(0, lineEl.offsetTop - Math.floor(viewH/2) + Math.floor(lineEl.offsetHeight/2));
    const dist = Math.abs(target - hostTop);
    const duration = Math.max(180, Math.min(700, dist/2));
    smoothScrollTo(host, target, duration);
  }

  function smoothScrollTo(container, targetTop, duration){
    const start = container.scrollTop;
    const change = targetTop - start;
    let startTime = null;
    state._isAutoScrolling = true;
    function step(ts){
      if(startTime===null) startTime = ts;
      const p = Math.min(1, (ts - startTime)/duration);
      const eased = 1 - Math.pow(1-p, 3); // easeOutCubic
      container.scrollTop = start + change * eased;
      if(p<1){ requestAnimationFrame(step); }
      else { state._isAutoScrolling = false; }
    }
    requestAnimationFrame(step);
  }

  function handleLyricClick(e) {
    const lyricLine = e.target.closest('.lyric-line');
    if (!lyricLine) return;
    
    const ts = parseInt(lyricLine.dataset.ts || '0', 10) || 0;
    const index = parseInt(lyricLine.dataset.index || '0', 10) || 0;
    
    // Visual feedback
    lyricLine.style.transform = 'scale(0.98)';
    setTimeout(() => {
      lyricLine.style.transform = '';
    }, 150);
    
    // Seek to timestamp
    postJson('/spotify/player/seek', {position_ms: ts}).catch(() => {
      console.warn('Failed to seek to lyrics position');
    });
  }

  function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
  }

  function formatTime(ms) {
    const seconds = Math.floor(ms / 1000);
    const minutes = Math.floor(seconds / 60);
    const remainingSeconds = seconds % 60;
    return `${minutes}:${remainingSeconds.toString().padStart(2, '0')}`;
  }

  async function loadDevices(){
    if(!el.devList) return;
    el.devList.textContent = '載入中...';
    try{
      const r = await fetch('/spotify/player/devices', {headers:{'Accept':'application/json'}, cache:'no-store'});
      if(!r.ok){ el.devList.textContent = '讀取失敗'; return; }
      const j = await r.json();
      const list = j?.devices || [];
      state.devices = list;
      if(!list.length){ el.devList.innerHTML = '<div class="text-muted">沒有可用裝置</div>'; return; }
      el.devList.innerHTML = list.map(d=>{
        const icon = d.type==='Computer'? 'fa-desktop' : (d.type==='Smartphone'? 'fa-mobile-alt' : (d.type==='Speaker'? 'fa-volume-up' : 'fa-headphones'));
        const badge = d.is_active? '<span class="badge bg-success ms-2">作用中</span>' : '';
        const disabled = (d.is_active || isViewOnly)? 'disabled' : '';
        return `<div class="d-flex align-items-center justify-content-between py-2 border-bottom border-secondary">
          <div class="d-flex align-items-center gap-2">
            <i class="fas ${icon} text-muted"></i>
            <div>
              <div class="fw-semibold">${d.name||'(未命名)'} ${badge}</div>
              <div class="small text-muted">${d.type||'-'}${d.is_restricted?' · 受限制':''}</div>
            </div>
          </div>
          ${isViewOnly? '' : `<button class="btn btn-sm btn-outline-light" data-act="transfer" data-id="${d.id}" ${disabled}><i class="fas fa-share"></i> 切到此裝置</button>`}
        </div>`;
      }).join('');
      el.devList.querySelectorAll('[data-act="transfer"]').forEach(btn=>{
        btn.addEventListener('click', async ()=>{
          const id = btn.getAttribute('data-id');
          const r = await postJson('/spotify/player/transfer', {device_id:id, play:true});
          if(r && r.ok){ btn.disabled = true; setTimeout(()=>{ loadDevices(); }, 800); }
        });
      });
    }catch(_e){ el.devList.textContent = '讀取失敗'; }
  }

  // Controls -> delegate to existing endpoints used in Spotify.js
  async function postJson(url, body){
    // Safe POST helper: never throws; returns { ok:boolean, status?:number, error?:string, ...parsedJson }
    let res;
    try{
  res = await fetch(url, {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body||{}), credentials:'same-origin'});
    }catch(err){
      console.warn('[Spotify_player] Request failed', url, err);
      return { ok:false, status:0, error: (err&&err.message)||'network-error' };
    }

    const ct = res.headers.get('content-type')||'';
    let data = null;
    try{
      if(ct.includes('application/json')){ data = await res.json(); }
      else { data = await res.text(); }
    }catch(_e){ /* ignore parse errors */ }

    if(!res.ok){
  const msg = (data && (data.error||data.message)) || (typeof data==='string'? data.slice(0,200) : '');
      console.warn(`[Spotify_player] HTTP ${res.status} on ${url}`, msg);
  // Surface backend hint/code if available
  const hint = (data && data.hint) ? data.hint : undefined;
  const code = (data && data.error && typeof data.error === 'string') ? data.error : undefined;
  return { ok:false, status: res.status, error: msg, hint, code };
    }

    // If JSON object, include it; else just mark ok
    if(data && typeof data==='object') return Object.assign({ ok:true }, data);
    return { ok:true };
  }

  // 在切歌後，主動拉取最新播放器狀態並注入主面板，讓歌詞立即切換
  function refreshMainState(delayMs){
    const wait = typeof delayMs==='number'? Math.max(0, delayMs) : 0;
    setTimeout(async ()=>{
      try{
        const res = await fetch('/spotify/player/state', { headers:{'Accept':'application/json'}, cache:'no-store', credentials:'same-origin' });
        if(!res.ok) return;
        const data = await res.json();
        if(window.SpInjectPlayerState && data){ window.SpInjectPlayerState(data); }
      }catch(_e){}
    }, wait);
  }

  on(el.btnExpand, 'click', ()=> setExpanded(!state.expanded));
  // 當展開時預設顯示歌詞分頁
  on(el.btnExpand, 'click', ()=>{
    if(state.expanded){ showTab('lyrics'); }
  });
  on(el.btnPrev, 'click', async ()=>{
    const r = await postJson('/spotify/player/previous');
  if(!r.ok){ alert(r.hint || `上一首失敗：${r.error||'未知錯誤'}`); }
  else { refreshMainState(0); refreshMainState(300); refreshMainState(900); }
  });
  on(el.btnNext, 'click', async ()=>{
    const r = await postJson('/spotify/player/next');
  if(!r.ok){ alert(r.hint || `下一首失敗：${r.error||'未知錯誤'}`); }
  else { refreshMainState(0); refreshMainState(300); refreshMainState(900); }
  });
  on(el.btnPlay, 'click', async ()=>{
    const url = state.playing? '/spotify/player/pause':'/spotify/player/play';
    // 若可取得 Web Playback SDK 的裝置 ID，帶上 query 讓後端直接播放到該裝置
    let playUrl = url;
    try{
      const did = (window.SpotifySDK && window.SpotifySDK.deviceId) ? String(window.SpotifySDK.deviceId) : '';
      if(did && url.endsWith('/play')){ playUrl = `${url}?device_id=${encodeURIComponent(did)}`; }
    }catch(_e){}
    const r = await postJson(playUrl);
    if(!r.ok){
      alert(r.hint || (r.code==='NO_ACTIVE_DEVICE'? '找不到作用中的播放裝置，請在 Spotify App 播放一首歌或到裝置列表切換裝置。' : `操作失敗：${r.error||'未知錯誤'}`));
    }
  });
  on(el.xpPrev, 'click', async ()=>{
    const r = await postJson('/spotify/player/previous');
  if(!r.ok){ alert(r.hint || `上一首失敗：${r.error||'未知錯誤'}`); }
  else { refreshMainState(0); refreshMainState(300); refreshMainState(900); }
  });
  on(el.xpNext, 'click', async ()=>{
    const r = await postJson('/spotify/player/next');
  if(!r.ok){ alert(r.hint || `下一首失敗：${r.error||'未知錯誤'}`); }
  else { refreshMainState(0); refreshMainState(300); refreshMainState(900); }
  });
  on(el.xpPlay, 'click', async ()=>{
    const url = state.playing? '/spotify/player/pause':'/spotify/player/play';
    let playUrl = url;
    try{
      const did = (window.SpotifySDK && window.SpotifySDK.deviceId) ? String(window.SpotifySDK.deviceId) : '';
      if(did && url.endsWith('/play')){ playUrl = `${url}?device_id=${encodeURIComponent(did)}`; }
    }catch(_e){}
    const r = await postJson(playUrl);
    if(!r.ok){
      alert(r.hint || (r.code==='NO_ACTIVE_DEVICE'? '找不到作用中的播放裝置，請在 Spotify App 播放一首歌或到裝置列表切換裝置。' : `操作失敗：${r.error||'未知錯誤'}`));
    }
  });

  // Debounce timer for saving volume preference to server
  let _volPrefDebounce = null;

  on(el.xpVolume, 'input', (e)=>{
    const vRaw = parseFloat(e.target.value||'0');
    const v = Math.max(0, Math.min(1, vRaw/100));
  state.volume = v; el.xpVolumeVal.textContent = Math.round(vRaw)+'%';
  try{ el.xpVolume.setAttribute('aria-valuenow', String(Math.round(vRaw))); }catch(_e){}
  try{
    el.xpVolume.setAttribute('aria-valuemin','0');
    el.xpVolume.setAttribute('aria-valuemax','100');
    el.xpVolume.setAttribute('aria-label','音量');
  }catch(_e){}
    // Try apply immediately if Web Playback SDK is active via existing global hook
    if(window.SpotifySDK && typeof window.SpotifySDK.setVolume==='function'){
      window.SpotifySDK.setVolume(v).catch(()=>{});
    } else {
      // Fallback: 僅擁有者且非唯讀才呼叫後端，避免 400 噪音
      if(isOwner && !isViewOnly){
        fetch('/spotify/player/volume', {
          method:'POST',
          headers:{'Content-Type':'application/json','Accept':'application/json'},
          body: JSON.stringify({volume_percent: Math.round(v*100)}),
          credentials:'same-origin'
        }).catch(()=>{});
      }
    }
  try{ localStorage.setItem('sp.volume.percent', String(Math.round(v*100))); }catch(_e){}

    // Save user preference (debounced) when owner
    if(isOwner && !isViewOnly){
      if(_volPrefDebounce) clearTimeout(_volPrefDebounce);
      _volPrefDebounce = setTimeout(()=>{
        try{
          fetch('/spotify/prefs/volume', {
            method:'POST',
            headers:{'Content-Type':'application/json','Accept':'application/json'},
            body: JSON.stringify({ volume_percent: Math.round(v*100) }),
            credentials:'same-origin'
          }).catch(()=>{});
        }catch(_e){}
      }, 250);
    }
  });
  // 初始化音量值：優先使用 SDK 目前音量，其次 localStorage，否則 100%
  (function initVolume(){
    try{
      const apply = (v)=>{ if(el.xpVolume){ el.xpVolume.value = String(v); el.xpVolume.dispatchEvent(new Event('input')); } };
      if(window.SpotifySDK && typeof window.SpotifySDK.getVolume==='function'){
        window.SpotifySDK.getVolume().then((fv)=>{
          if(typeof fv==='number' && Number.isFinite(fv)){
            apply(Math.round(Math.max(0, Math.min(1, fv)) * 100));
            return;
          }
          // 若無法由 SDK 取得，嘗試後端偏好（僅擁有者），否則退回 localStorage
          if(isOwner && !isViewOnly){
            fetch('/spotify/prefs/volume', { headers:{'Accept':'application/json'}, credentials:'same-origin', cache:'no-store' })
              .then(r=>r.ok ? r.json() : null)
              .then(j=>{
                if(j && typeof j.volume_percent==='number'){
                  apply(Math.max(0, Math.min(100, j.volume_percent|0)));
                } else {
                  const saved = localStorage.getItem('sp.volume.percent');
                  let v = 100; if(saved!=null){ const n=Math.max(0,Math.min(100,parseInt(saved,10)||0)); if(Number.isFinite(n)) v=n; }
                  apply(v);
                }
              })
              .catch(()=>{
                const saved = localStorage.getItem('sp.volume.percent');
                let v = 100; if(saved!=null){ const n=Math.max(0,Math.min(100,parseInt(saved,10)||0)); if(Number.isFinite(n)) v=n; }
                apply(v);
              });
          } else {
            const saved = localStorage.getItem('sp.volume.percent');
            let v = 100; if(saved!=null){ const n=Math.max(0,Math.min(100,parseInt(saved,10)||0)); if(Number.isFinite(n)) v=n; }
            apply(v);
          }
        }).catch(()=>{
          if(isOwner && !isViewOnly){
            fetch('/spotify/prefs/volume', { headers:{'Accept':'application/json'}, credentials:'same-origin', cache:'no-store' })
              .then(r=>r.ok ? r.json() : null)
              .then(j=>{
                if(j && typeof j.volume_percent==='number'){
                  apply(Math.max(0, Math.min(100, j.volume_percent|0)));
                } else {
                  const saved = localStorage.getItem('sp.volume.percent');
                  let v = 100; if(saved!=null){ const n=Math.max(0,Math.min(100,parseInt(saved,10)||0)); if(Number.isFinite(n)) v=n; }
                  apply(v);
                }
              })
              .catch(()=>{
                const saved = localStorage.getItem('sp.volume.percent');
                let v = 100; if(saved!=null){ const n=Math.max(0,Math.min(100,parseInt(saved,10)||0)); if(Number.isFinite(n)) v=n; }
                apply(v);
              });
          } else {
            const saved = localStorage.getItem('sp.volume.percent');
            let v = 100; if(saved!=null){ const n=Math.max(0,Math.min(100,parseInt(saved,10)||0)); if(Number.isFinite(n)) v=n; }
            apply(v);
          }
        });
      } else {
        // 無 SDK：先拿後端偏好（擁有者），否則 localStorage
        if(isOwner && !isViewOnly){
          fetch('/spotify/prefs/volume', { headers:{'Accept':'application/json'}, credentials:'same-origin', cache:'no-store' })
            .then(r=>r.ok ? r.json() : null)
            .then(j=>{
              if(j && typeof j.volume_percent==='number'){
                apply(Math.max(0, Math.min(100, j.volume_percent|0)));
              } else {
                const saved = localStorage.getItem('sp.volume.percent');
                let v = 100; if(saved!=null){ const n=Math.max(0,Math.min(100,parseInt(saved,10)||0)); if(Number.isFinite(n)) v=n; }
                apply(v);
              }
            })
            .catch(()=>{
              const saved = localStorage.getItem('sp.volume.percent');
              let v = 100; if(saved!=null){ const n=Math.max(0,Math.min(100,parseInt(saved,10)||0)); if(Number.isFinite(n)) v=n; }
              apply(v);
            });
        } else {
          const saved = localStorage.getItem('sp.volume.percent');
          let v = 100; if(saved!=null){ const n=Math.max(0,Math.min(100,parseInt(saved,10)||0)); if(Number.isFinite(n)) v=n; }
          apply(v);
        }
      }
    }catch(_e){}
  })();

  // Progress seek via clicking progress bar is not wired here (Bootstrap progress). Optional: future enhancement.
  // Drag-to-seek with preview; commit on release
  (function initScrub(){
    if(!el.xpProgressWrap) return;
    const getX = (ev)=>{
      if(ev.touches && ev.touches[0]) return ev.touches[0].clientX;
      if(ev.changedTouches && ev.changedTouches[0]) return ev.changedTouches[0].clientX;
      return ev.clientX;
    };
    const mqlReduce = window.matchMedia('(prefers-reduced-motion: reduce)');
    const updateFromEvent = (ev)=>{
      if(!state.durationMs) return;
      const rect = el.xpProgressWrap.getBoundingClientRect();
      const ratio = Math.max(0, Math.min(1, (getX(ev) - rect.left) / rect.width));
      state.scrubMs = Math.round(state.durationMs * ratio);
      // 即時更新 UI 預覽
      if(!state.scrubbing){ state.scrubbing = true; el.xpProgressWrap.classList.add('is-scrubbing'); }
      render();
      // tooltip 位置與文字
      if(el.xpProgressTip){
        const tip = el.xpProgressTip;
        const x = rect.left + ratio * rect.width;
        tip.style.left = `${x - rect.left}px`;
        tip.textContent = msToClock(state.scrubMs);
        if(!mqlReduce.matches){
          tip.classList.add('show');
          tip.classList.remove('d-none');
        } else {
          tip.classList.add('d-none');
        }
      }
    };
    const commit = ()=>{
      if(!state.scrubbing) return;
      const pos = Math.max(0, Math.min(state.scrubMs|0, state.durationMs|0));
      state.scrubbing = false;
      try{ el.xpProgressWrap.classList.remove('is-scrubbing'); }catch(_e){}
      // tooltip 收回
      if(el.xpProgressTip){ el.xpProgressTip.classList.remove('show'); }
      // 優先嘗試 SDK（若外部有暴露），否則走後端 /seek
      try{
        if(window.SpotifySDK && typeof window.SpotifySDK.seek === 'function'){
          window.SpotifySDK.seek(pos).then(()=>{ try{ window.SpAfterSeek && window.SpAfterSeek(pos); }catch(_e){}; }).catch(()=>{ postJson('/spotify/player/seek', {position_ms: pos}).then(()=>{ try{ window.SpAfterSeek && window.SpAfterSeek(pos); }catch(_e){}; }).catch(()=>{}); });
        } else {
          postJson('/spotify/player/seek', {position_ms: pos}).then(()=>{ try{ window.SpAfterSeek && window.SpAfterSeek(pos); }catch(_e){}; }).catch(()=>{});
        }
      }catch(_e){ postJson('/spotify/player/seek', {position_ms: pos}).catch(()=>{}); }
    };
    const onDown = (ev)=>{ ev.preventDefault(); updateFromEvent(ev); document.addEventListener('pointermove', onMove); document.addEventListener('pointerup', onUp, {once:true}); };
    const onMove = (ev)=>{ updateFromEvent(ev); };
    const onUp = (ev)=>{ document.removeEventListener('pointermove', onMove); updateFromEvent(ev); commit(); };
    // Use Pointer Events for unified mouse/touch
    el.xpProgressWrap.style.cursor = 'pointer';
    el.xpProgressWrap.addEventListener('pointerdown', onDown);
    // Keyboard accessibility on slider
    el.xpProgressWrap.addEventListener('keydown', (e)=>{
      if(!state.durationMs) return;
      const stepSmall = 5000; // 5s
      const stepLarge = 10000; // 10s
      let basis = state.scrubbing ? state.scrubMs : state.progressMs;
      let handled = true;
      switch(e.key){
        case 'ArrowLeft': basis = Math.max(0, basis - stepSmall); break;
        case 'ArrowRight': basis = Math.min(state.durationMs, basis + stepSmall); break;
        case 'PageDown': basis = Math.max(0, basis - stepLarge); break;
        case 'PageUp': basis = Math.min(state.durationMs, basis + stepLarge); break;
        case 'Home': basis = 0; break;
        case 'End': basis = state.durationMs; break;
        case 'Enter': case ' ': // commit current preview
          // Seek to current preview/time
          postJson('/spotify/player/seek', {position_ms: basis}).catch(()=>{});
          break;
        default: handled = false;
      }
      if(handled){
        e.preventDefault();
        state.scrubbing = true; el.xpProgressWrap.classList.add('is-scrubbing');
        state.scrubMs = basis|0; render();
      }
    });
    // hover 顯示（桌面）
    el.xpProgressWrap.addEventListener('pointerenter', (ev)=>{
      if(mqlReduce.matches) return;
      if(el.xpProgressTip){ el.xpProgressTip.classList.remove('d-none'); el.xpProgressTip.classList.add('show'); }
    });
    el.xpProgressWrap.addEventListener('pointermove', (ev)=>{
      if(!state.durationMs) return;
      if(!el.xpProgressTip) return;
      const rect = el.xpProgressWrap.getBoundingClientRect();
      const ratio = Math.max(0, Math.min(1, (getX(ev) - rect.left) / rect.width));
      const ms = Math.round(state.durationMs * ratio);
      el.xpProgressTip.style.left = `${ratio * rect.width}px`;
      el.xpProgressTip.textContent = msToClock(ms);
    });
    el.xpProgressWrap.addEventListener('pointerleave', ()=>{
      if(el.xpProgressTip){ el.xpProgressTip.classList.remove('show'); }
    });
  })();

  // Keyboard shortcuts when expanded
  (function initHotkeys(){
    const handler = (e)=>{
      if(!state.expanded) return;
      const tag = (e.target && e.target.tagName)||'';
      if(/INPUT|TEXTAREA|SELECT/.test(tag)) return;
      if(e.code === 'Space'){
        e.preventDefault();
        postJson(state.playing? '/spotify/player/pause':'/spotify/player/play').catch(()=>{});
      } else if(e.code === 'ArrowLeft'){
        const pos = Math.max(0, (state.scrubbing? state.scrubMs : state.progressMs) - 5000);
        postJson('/spotify/player/seek', {position_ms: pos}).catch(()=>{});
      } else if(e.code === 'ArrowRight'){
        const pos = Math.min(state.durationMs, (state.scrubbing? state.scrubMs : state.progressMs) + 5000);
        postJson('/spotify/player/seek', {position_ms: pos}).catch(()=>{});
      } else if(e.code === 'ArrowUp'){
        const nv = Math.min(1, (state.volume||0) + 0.05);
        state.volume = nv; if(el.xpVolume){ el.xpVolume.value = Math.round(nv*100); el.xpVolume.dispatchEvent(new Event('input')); }
      } else if(e.code === 'ArrowDown'){
        const nv = Math.max(0, (state.volume||0) - 0.05);
        state.volume = nv; if(el.xpVolume){ el.xpVolume.value = Math.round(nv*100); el.xpVolume.dispatchEvent(new Event('input')); }
      }
    };
    document.addEventListener('keydown', handler);
  })();

  on(el.xpToggleScroll, 'click', ()=>{
  const v = autoScrollEnabled();
  const nv = !v;
    localStorage.setItem('spotify.panel.lyricsAutoScroll', nv ? '1':'0');
    localStorage.setItem('sp.lyrics.autoscroll', nv ? '1':'0');
  state.autoScroll = nv;
    el.xpToggleScroll.classList.toggle('active', nv);
    el.xpToggleScroll.setAttribute('aria-pressed', nv? 'true':'false');
  // 開啟當下立即置中
  if(nv){ maybeAutoScroll(true); }
  });
  on(el.xpToggleTs, 'click', ()=>{
    const host = el.xpLyrics; if(!host) return;
    host.classList.toggle('show-ts');
    if(el.xpToggleTs){
      const active = host.classList.contains('show-ts');
      el.xpToggleTs.setAttribute('aria-pressed', active? 'true':'false');
    }
  });
  // Lyrics time offset: delegate to Spotify.js if available
  const adjustLyricsOffset = (deltaMs)=>{
    try{
      if(window.SpAdjustLyricsOffset){ window.SpAdjustLyricsOffset(deltaMs); return; }
    }catch(_e){}
    // Fallback: store in localStorage so main panel can pick it up
    try{
      const key = 'sp.lyrics.offset.ms';
      const cur = parseInt(localStorage.getItem(key)||'0',10)||0;
      const nv = Math.max(-5000, Math.min(5000, cur + (deltaMs|0)));
      localStorage.setItem(key, String(nv));
      updateOffsetBadge(nv);
    }catch(_e){}
  };
  on(el.xpLyOffsetDec, 'click', ()=> adjustLyricsOffset(-500));
  on(el.xpLyOffsetInc, 'click', ()=> adjustLyricsOffset(+500));
  on(el.xpLyOffsetReset, 'click', ()=>{
    try{
      if(window.SpAdjustLyricsOffset){ window.SpAdjustLyricsOffset(-999999); }
      else { localStorage.setItem('sp.lyrics.offset.ms','0'); updateOffsetBadge(0); }
    }catch(_e){}
  });
  function updateOffsetBadge(val){
    try{
      if(el.xpLyOffsetVal){ const v = Number(val); const s = (v>0?'+':'') + v + 'ms'; el.xpLyOffsetVal.textContent = s; }
    }catch(_e){}
  }
  // 初始化偏移值徽章
  (function initOffsetBadge(){
    try{
      const v = parseInt(localStorage.getItem('sp.lyrics.offset.ms')||'0',10)||0;
      updateOffsetBadge(v);
    }catch(_e){}
  })();
  // Copy lyrics (plain text)
  on(el.xpLyricsCopy, 'click', async ()=>{
    try{
      const host = el.xpLyrics; if(!host) return;
      const lines = Array.from(host.querySelectorAll('.lyric-line .tx')).map(n=>n.textContent.trim()).filter(Boolean);
      const text = lines.join('\n');
      if(!text){ return; }
      await navigator.clipboard.writeText(text);
      // Brief feedback via title toggle
      el.xpLyricsCopy.classList.add('btn-success');
      setTimeout(()=>{ el.xpLyricsCopy.classList.remove('btn-success'); }, 800);
    }catch(_e){}
  });
  on(el.xpFontDown, 'click', ()=>{
    const cur = parseFloat(localStorage.getItem('spotify.panel.lyricsFont')||localStorage.getItem('sp.lyrics.font')||'1');
    const nv = Math.max(0.8, cur-0.05);
    localStorage.setItem('spotify.panel.lyricsFont', nv.toFixed(2));
    localStorage.setItem('sp.lyrics.font', nv.toFixed(2));
    if(el.xpLyrics){ el.xpLyrics.style.fontSize = `${nv}rem`; }
  });
  on(el.xpFontUp, 'click', ()=>{
    const cur = parseFloat(localStorage.getItem('spotify.panel.lyricsFont')||localStorage.getItem('sp.lyrics.font')||'1');
    const nv = Math.min(1.6, cur+0.05);
    localStorage.setItem('spotify.panel.lyricsFont', nv.toFixed(2));
    localStorage.setItem('sp.lyrics.font', nv.toFixed(2));
    if(el.xpLyrics){ el.xpLyrics.style.fontSize = `${nv}rem`; }
  });
  on(el.xpJumpCurrent, 'click', ()=>{
    // 置中目前行，並清除抑制以立即捲動
    state.lyricsUserScrollUntil = 0;
    maybeAutoScroll(true);
  });
  on(el.xpClose, 'click', ()=> setExpanded(false));
  // ESC 關閉、點擊背景空白關閉（點擊內容不觸發）
  document.addEventListener('keydown', (e)=>{ if(e.key==='Escape' && state.expanded){ setExpanded(false); }});
  if(el.expandPanel){
    el.expandPanel.addEventListener('click', (e)=>{
      if(!state.expanded) return;
      // 僅在點到 overlay 背景（而非內部內容）時關閉
      if(e.target === el.expandPanel){ setExpanded(false); }
    });
  }

  // Basic focus trap inside dialog when open
  function enableFocusTrap(enable){
    if(!el.expandPanel) return;
    if(enable){
      if(state._trapHandler) return;
      state._trapHandler = (e)=>{
        if(!state.expanded) return;
        if(e.key !== 'Tab') return;
        const root = el.expandPanel;
        const focusables = root.querySelectorAll('a[href], button:not([disabled]), textarea, input, select, [tabindex]:not([tabindex="-1"])');
        const list = Array.from(focusables).filter(n=> n.offsetParent !== null);
        if(list.length===0) return;
        const first = list[0];
        const last = list[list.length-1];
        if(e.shiftKey && document.activeElement === first){ e.preventDefault(); last.focus(); }
        else if(!e.shiftKey && document.activeElement === last){ e.preventDefault(); first.focus(); }
      };
      document.addEventListener('keydown', state._trapHandler, true);
    } else {
      if(state._trapHandler){ document.removeEventListener('keydown', state._trapHandler, true); state._trapHandler=null; }
    }
  }

  function showTab(which){
    const isLyrics = which==='lyrics';
    if(el.tabLyrics){ el.tabLyrics.classList.toggle('active', isLyrics); }
    if(el.tabDevices){ el.tabDevices.classList.toggle('active', !isLyrics); }
    if(el.secLyrics){ el.secLyrics.classList.toggle('d-none', !isLyrics); }
    if(el.secDevices){ el.secDevices.classList.toggle('d-none', isLyrics); if(!isLyrics){ loadDevices(); } }
    try{
      if(el.tabLyrics) el.tabLyrics.setAttribute('aria-selected', isLyrics? 'true':'false');
      if(el.tabDevices) el.tabDevices.setAttribute('aria-selected', !isLyrics? 'true':'false');
    }catch(_e){}
  }
  on(el.tabLyrics, 'click', ()=> showTab('lyrics'));
  on(el.tabDevices, 'click', ()=> showTab('devices'));
  on(el.devRefresh, 'click', ()=> loadDevices());

  // 視窗尺寸切換時，桌面自動切回歌詞，避免版位錯亂
  try{
    const mql = window.matchMedia('(min-width: 992px)');
    mql.addEventListener?.('change', (e)=>{
      if(e.matches && state.expanded){ showTab('lyrics'); }
    });
  }catch(_e){}

  // ====== SWIPE GESTURE IMPLEMENTATION ======
  (function initSwipeGesture(){
    if(!el.mini) return;
    
    let swipeState = {
      startY: null,
      startTime: null,
      swiping: false,
      threshold: 50, // Minimum distance for swipe
      maxTime: 300,   // Maximum time for swipe gesture
      velocity: 0
    };

    const getPointerY = (e) => {
      return e.touches ? e.touches[0].clientY : e.clientY;
    };

    const updateSwipeVisual = (deltaY) => {
      const progress = Math.min(Math.abs(deltaY) / 100, 1);
      
      if(deltaY < 0) { // Swiping up
        el.mini.style.transform = `translateY(${Math.max(deltaY * 0.3, -30)}px)`;
        el.mini.style.boxShadow = `0 ${-4 - progress * 8}px ${20 + progress * 12}px rgba(0,0,0,${0.35 + progress * 0.15})`;
        
        // Update swipe indicator
        if(el.swipeIndicator) {
          el.swipeIndicator.style.opacity = Math.min(progress * 2, 1);
          el.swipeIndicator.style.background = `rgba(29, 185, 84, ${Math.min(progress * 1.5, 1)})`;
        }
      }
    };

    const resetSwipeVisual = () => {
      el.mini.style.transform = '';
      el.mini.style.boxShadow = '';
      el.mini.classList.remove('sp-swiping', 'sp-swipe-up');
      
      if(el.swipeIndicator) {
        el.swipeIndicator.style.opacity = '';
        el.swipeIndicator.style.background = '';
      }
    };

    const handleSwipeStart = (e) => {
      // Only handle swipes on the mini player itself, not on buttons
      const target = e.target;
      if(target.closest('.btn-transport, .mp-more')) return;
      
      swipeState.startY = getPointerY(e);
      swipeState.startTime = Date.now();
      swipeState.swiping = true;
      
      el.mini.classList.add('sp-swiping');
      
      // Prevent default touch behaviors
      e.preventDefault();
    };

    const handleSwipeMove = (e) => {
      if(!swipeState.swiping || swipeState.startY === null) return;
      
      const currentY = getPointerY(e);
      const deltaY = currentY - swipeState.startY;
      const deltaTime = Date.now() - swipeState.startTime;
      
      // Calculate velocity
      swipeState.velocity = Math.abs(deltaY) / deltaTime;
      
      updateSwipeVisual(deltaY);
      
      e.preventDefault();
    };

    const handleSwipeEnd = (e) => {
      if(!swipeState.swiping || swipeState.startY === null) return;
      
      const currentY = getPointerY(e.changedTouches ? e.changedTouches[0] : e);
      const deltaY = currentY - swipeState.startY;
      const deltaTime = Date.now() - swipeState.startTime;
      
      swipeState.swiping = false;
      
      // Determine if swipe should trigger expansion
      const shouldExpand = (
        deltaY < -swipeState.threshold && // Swipe up
        deltaTime < swipeState.maxTime &&  // Within time limit
        (Math.abs(deltaY) > swipeState.threshold || swipeState.velocity > 0.3) // Either distance or velocity threshold
      );
      
      if(shouldExpand) {
        // Add special class for swipe-initiated expansion
        if(el.expandPanel) {
          el.expandPanel.classList.add('sp-from-swipe');
          setTimeout(() => {
            el.expandPanel?.classList.remove('sp-from-swipe');
          }, 300);
        }
        setExpanded(true);
      }
      
      // Reset visual state
      setTimeout(resetSwipeVisual, 150);
      
      // Reset swipe state
      swipeState.startY = null;
      swipeState.startTime = null;
    };

    // Add touch event listeners for swipe gesture
    el.mini.addEventListener('touchstart', handleSwipeStart, { passive: false });
    el.mini.addEventListener('touchmove', handleSwipeMove, { passive: false });
    el.mini.addEventListener('touchend', handleSwipeEnd);
    el.mini.addEventListener('touchcancel', () => {
      swipeState.swiping = false;
      resetSwipeVisual();
      swipeState.startY = null;
      swipeState.startTime = null;
    });

    // Optional: Also support mouse events for desktop testing
    if(window.matchMedia('(pointer: fine)').matches) {
      el.mini.addEventListener('mousedown', handleSwipeStart);
      document.addEventListener('mousemove', (e) => {
        if(swipeState.swiping) handleSwipeMove(e);
      });
      document.addEventListener('mouseup', (e) => {
        if(swipeState.swiping) handleSwipeEnd(e);
      });
    }
  })();

  // Init switches
  (function initPrefs(){
  const auto = localStorage.getItem('spotify.panel.lyricsAutoScroll') === '1' || localStorage.getItem('sp.lyrics.autoscroll') === '1';
  state.autoScroll = !!auto;
  if(el.xpToggleScroll){ el.xpToggleScroll.classList.toggle('active', auto); el.xpToggleScroll.setAttribute('aria-pressed', auto? 'true':'false'); }
  const f = parseFloat(localStorage.getItem('spotify.panel.lyricsFont')||localStorage.getItem('sp.lyrics.font')||'1');
  if(el.xpLyrics){ el.xpLyrics.style.fontSize = `${f}rem`; }
    // Disable transport controls for view-only
    if(isViewOnly){
      [el.btnPrev, el.btnPlay, el.btnNext, el.xpPrev, el.xpPlay, el.xpNext, el.xpVolume].forEach(b=>{ if(b){ b.disabled = true; b.classList.add('disabled'); }});
    }
  })();

})();
