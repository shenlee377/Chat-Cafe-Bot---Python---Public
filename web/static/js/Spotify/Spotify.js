(function(){
  const $ = (sel,root=document)=>root.querySelector(sel);
  const $$ = (sel,root=document)=>Array.from(root.querySelectorAll(sel));
  const api = async (url, opts={})=>{
    const r = await fetch(url, Object.assign({headers:{'Accept':'application/json'}, credentials:'same-origin', cache:'no-store'}, opts));
    let j = null; try{ j = await r.json(); }catch{}
    return {ok:r.ok,status:r.status,data:j};
  };
  // 簡化版 POST 包裝，統一錯誤格式
  async function doPost(url, body){
    try{
      const r = await fetch(url, {
        method:'POST',
        headers:{'Content-Type':'application/json','Accept':'application/json'},
        credentials:'same-origin',
        cache:'no-store',
        body: body? JSON.stringify(body): '{}'
      });
      const j = await r.json().catch(()=>({}));
      return Object.assign({ok:r.ok,status:r.status}, j);
    }catch(e){
      return {ok:false,error:'NETWORK',message:String(e&&e.message||e)};
    }
  }
  const state = { linked:false, loggedIn:false, product:null, scopes:null, lastPlayer:null, party:null, polling:null, pollInterval:2500, tickTimer:null, nextEdgeTimer:null, lastProgressTs:0, recent:[], isOwner:false, targetUser:null, isViewOnly:false, sdk:null, sdkConnected:false, sdkDeviceId:null, sdkTokenExp:0, lyricsAutoScroll:false, lyricsUserScrollUntil:0, _isAutoScrolling:false, sse:null, sseActive:false, _lyricsToken:0, _lyricsTargetKey:'', _lyricsCache: new Map(), _lastTrackKey: '', _queueRefreshTimer: null };

  // Minimal toast utility
  function spToast(msg, type='info', timeout=2600){
    try{
      const box = document.getElementById('sp-toast-container');
      if(!box) return;
      const item = document.createElement('div');
      item.className = `sp-toast sp-toast-${type}`;
      item.style.cssText = 'background:rgba(0,0,0,.82); color:#fff; padding:8px 12px; border-radius:8px; margin-top:8px; box-shadow:0 6px 20px rgba(0,0,0,.25); pointer-events:auto; transition:opacity .2s, transform .2s;';
      item.textContent = String(msg||'');
      box.appendChild(item);
      setTimeout(()=>{ item.style.opacity='0.0'; item.style.transform='translateY(6px)'; setTimeout(()=>{ try{ item.remove(); }catch(_){} }, 220); }, timeout);
    }catch(_e){}
  }

  // 🚀 Enhanced API Caching System
  const cache = {
    data: new Map(),
    timestamps: new Map(),
    TTL: {
      profile: 5 * 60 * 1000,    // 5 minutes
      playlists: 2 * 60 * 1000,  // 2 minutes  
      tracks: 1 * 60 * 1000,     // 1 minute
      recent: 30 * 1000,         // 30 seconds
      search: 5 * 60 * 1000,     // 5 minutes
      default: 1 * 60 * 1000     // 1 minute default
    },
    
    get(key, ttl = null) {
      const data = this.data.get(key);
      const timestamp = this.timestamps.get(key);
      if (!data || !timestamp) return null;
      
      const maxAge = ttl || this.TTL[key.split(':')[0]] || this.TTL.default;
      if (Date.now() - timestamp > maxAge) {
        this.delete(key);
        return null;
      }
      return data;
    },
    
    set(key, data) {
      this.data.set(key, data);
      this.timestamps.set(key, Date.now());
      
      // Auto-cleanup old entries to prevent memory leaks
      if (this.data.size > 100) {
        const oldestKeys = Array.from(this.timestamps.entries())
          .sort(([,a], [,b]) => a - b)
          .slice(0, 20)
          .map(([key]) => key);
        oldestKeys.forEach(key => this.delete(key));
      }
    },
    
    delete(key) {
      this.data.delete(key);
      this.timestamps.delete(key);
    },
    
    clear() {
      this.data.clear();
      this.timestamps.clear();
    }
  };

  // 🎨 Enhanced Loading State Management
  const loadingStates = {
    show(element, type = 'default') {
      if (!element) return;
      try{
        element.setAttribute('aria-busy','true');
        element.setAttribute('aria-live','polite');
      }catch(_e){}
      
      const skeletons = {
        default: '<div class="loading-skeleton"><div class="skeleton-line"></div><div class="skeleton-line short"></div></div>',
        track: `<div class="loading-skeleton track-skeleton">
          <div class="skeleton-avatar"></div>
          <div class="skeleton-content">
            <div class="skeleton-line"></div>
            <div class="skeleton-line short"></div>
          </div>
        </div>`.repeat(3),
        playlist: `<div class="loading-skeleton playlist-skeleton">
          <div class="skeleton-avatar large"></div>
          <div class="skeleton-content">
            <div class="skeleton-line"></div>
            <div class="skeleton-line short"></div>
          </div>
        </div>`.repeat(4),
        player: `<div class="loading-skeleton player-skeleton">
          <div class="skeleton-avatar large"></div>
          <div class="skeleton-content">
            <div class="skeleton-line"></div>
            <div class="skeleton-line short"></div>
            <div class="skeleton-progress"></div>
          </div>
        </div>`
      };
      
      element.innerHTML = skeletons[type] || skeletons.default;
      element.classList.add('loading');
    },
    
    hide(element) {
      if (!element) return;
      element.classList.remove('loading');
      try{ element.removeAttribute('aria-busy'); }catch(_e){}
    }
  };

  // 🖼️ Image Optimization System
  const imageOptimizer = {
    observer: null,
    
    init() {
      if (this.observer) return;
      
      this.observer = new IntersectionObserver((entries) => {
        entries.forEach(entry => {
          if (entry.isIntersecting) {
            const img = entry.target;
            const src = img.dataset.src;
            if (src) {
              // Load image with WebP fallback
              this.loadImage(img, src);
              this.observer.unobserve(img);
            }
          }
        });
      }, {
        rootMargin: '50px'
      });
    },
    
    loadImage(img, src) {
      // Try WebP format first for better compression
      const webpSrc = src.replace(/\.(jpg|jpeg|png)/, '.webp');
      
      const testImg = new Image();
      testImg.onload = () => {
        img.src = webpSrc;
        img.classList.add('loaded');
      };
      testImg.onerror = () => {
        // Fallback to original format
        img.src = src;
        img.classList.add('loaded');
      };
      
      testImg.src = webpSrc;
    },
    
    observe(img) {
      if (this.observer && img.dataset.src) {
        img.classList.add('lazy');
        this.observer.observe(img);
      }
    }
  };

  // 🎵 Advanced Queue Management
  const queueManager = {
    // Reordering disabled until backend supports it safely
    init() { /* no-op */ }
  };

  // 🧩 Desktop Panel Drag & Drop Reordering
  const panelDragManager = {
    enabled: false,
    container: null,
    draggingEl: null,
    placeholder: null,
  startFromHandle: false,
    orderKey(){
      // 依使用者/檢視模式分開保存
      const who = state.targetUser || 'me';
      const mode = state.isOwner && !state.isViewOnly ? 'owner' : 'viewer';
      return { key: `spotify.panel.order.v2:${who}:${mode}`, mode };
    },
    getPanels(){ return Array.from((this.container||document).querySelectorAll('.sp-panel.sp-section')); },
    readOrderLocal(){ try{ const {key}=this.orderKey(); return JSON.parse(localStorage.getItem(key)||'[]')||[]; }catch{ return []; } },
    saveOrderLocal(ids){ try{ const {key}=this.orderKey(); localStorage.setItem(key, JSON.stringify(ids)); }catch{} },
    async readOrderServer(){
      try{
        const uq = state.targetUser? (`?user=${encodeURIComponent(state.targetUser)}`) : '';
        const r = await fetch(`/spotify/panel/order${uq}`, {headers:{'Accept':'application/json'}, credentials:'same-origin', cache:'no-store'});
        if(!r.ok) return [];
        const j = await r.json().catch(()=>({}));
        return Array.isArray(j.order)? j.order : [];
      }catch{ return []; }
    },
    async saveOrder(){
      if(!this.container) return;
      const ids = this.getPanels().map(p=>p.id||p.getAttribute('data-sp-section')||'');
      this.saveOrderLocal(ids);
      // 僅擁有者嘗試保存到後端
      if(state.isOwner && !state.isViewOnly){
        try{ await fetch('/spotify/panel/order', {method:'POST', headers:{'Content-Type':'application/json','Accept':'application/json'}, credentials:'same-origin', body: JSON.stringify({ order: ids, mode: 'owner' })}); }catch(_e){}
      }
    },
    async applySavedOrder(){
      if(!this.container) return;
      let saved = await this.readOrderServer();
      if(!saved || !saved.length){ saved = this.readOrderLocal(); }
      if(!saved || !saved.length) return;
      const map = new Map(this.getPanels().map(p=>[p.id||p.getAttribute('data-sp-section')||'', p]));
      const frag = document.createDocumentFragment();
      // 先依 saved 順序附加
      saved.forEach(id=>{ const el = map.get(id); if(el){ frag.appendChild(el); map.delete(id);} });
      // 再把其餘未列入的也附加
      Array.from(map.values()).forEach(el=> frag.appendChild(el));
      this.container.appendChild(frag);
    },
    isDesktop(){
      // 放寬為只要指標為 fine（滑鼠/觸控板）即可啟用，避免桌面小視窗被關閉
      return window.matchMedia && window.matchMedia('(pointer: fine)').matches;
    },
    addHandle(panel){
      try{
        const head = panel.querySelector('.sp-panel-head');
        if(!head || head.querySelector('.sp-drag-handle')) return;
        const btn = document.createElement('button');
        btn.type='button';
        btn.className='btn btn-panel-action sp-drag-handle';
        btn.setAttribute('aria-label','拖曳排序');
        btn.innerHTML='<i class="fas fa-grip-vertical"></i>';
        // 讓手把本身也可作為可拖動來源
        btn.setAttribute('draggable','true');
        btn.addEventListener('mousedown', (ev)=>{
          this.startFromHandle = true;
          // 防止按鈕自身造成焦點或選取影響拖拽
          try{ ev.preventDefault(); }catch(_e){}
        });
        // 手把的 dragstart 直接啟動對應面板拖拽（在部分瀏覽器較穩定）
        btn.addEventListener('dragstart', (e)=>{
          const p = btn.closest('.sp-panel.sp-section');
          if(!p) return;
          this.draggingEl = p;
          p.classList.add('dragging');
          try{ e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', p.id || 'sp-panel'); }catch(_e){}
          // 建立 placeholder
          this.placeholder = document.createElement('div');
          this.placeholder.className='sp-panel sp-section sp-panel-placeholder';
          this.placeholder.style.height = p.getBoundingClientRect().height + 'px';
          p.after(this.placeholder);
        });
        // 若使用者放開滑鼠但未成功觸發 dragstart，也清理旗標
        document.addEventListener('mouseup', ()=>{ this.startFromHandle=false; }, {capture:true, once:false});
        head.appendChild(btn);
      }catch(_e){}
    },
    makeDraggable(panel){
      panel.setAttribute('draggable','true');
      panel.classList.add('draggable');
      panel.addEventListener('dragstart', (e)=>{
        // 僅允許從拖拽手把啟動（或事件目標在手把內）
        const fromHandle = this.startFromHandle || (e.target && e.target.closest && e.target.closest('.sp-drag-handle'));
        if(!fromHandle){ e.preventDefault(); return; }
        this.draggingEl = panel;
        panel.classList.add('dragging');
        e.dataTransfer.effectAllowed = 'move';
        try{ e.dataTransfer.setData('text/plain', panel.id || 'sp-panel'); }catch(_e){}
        // 建立 placeholder
        this.placeholder = document.createElement('div');
        this.placeholder.className='sp-panel sp-section sp-panel-placeholder';
        this.placeholder.style.height = panel.getBoundingClientRect().height + 'px';
        panel.after(this.placeholder);
      });
      panel.addEventListener('dragend', ()=>{
        panel.classList.remove('dragging');
        this.startFromHandle = false;
        // 清理 placeholder 若仍存在
        if(this.placeholder && this.placeholder.parentNode){ this.placeholder.remove(); }
        this.placeholder = null; this.draggingEl = null;
        this.saveOrder();
      });
    },
    handleDragOver(e){
      if(!this.draggingEl) return;
      e.preventDefault();
      e.dataTransfer.dropEffect = 'move';
  const target = (e.target && (e.target.closest && e.target.closest('.sp-panel.sp-section'))) || null;
      if(!target){
        // 拖在空白處：把 placeholder 放到最後
        if(this.placeholder && this.container && this.placeholder.parentNode !== this.container){
          this.container.appendChild(this.placeholder);
        }
        return;
      }
      if(target===this.draggingEl || target===this.placeholder) return;
      const rect = target.getBoundingClientRect();
      const before = (e.clientY - rect.top) < (rect.height/2);
      if(before) target.parentNode.insertBefore(this.placeholder, target);
      else target.after(this.placeholder);
    },
    handleDrop(e){
      if(!this.draggingEl || !this.placeholder) return;
      e.preventDefault();
      // 確保放置於容器中
      if(this.placeholder.parentNode === this.container){
        this.placeholder.replaceWith(this.draggingEl);
      }else{
        this.container.appendChild(this.draggingEl);
      }
      // Cleanup dragging state and placeholder to prevent stuck visuals
      try{ this.draggingEl.classList.remove('dragging'); }catch(_e){}
      if(this.placeholder && this.placeholder.parentNode){
        try{ this.placeholder.remove(); }catch(_e){}
      }
      this.placeholder = null;
      this.draggingEl = null;
      this.saveOrder();
    },
    enable(){
      if(this.enabled) return;
      this.container = document.querySelector('.sp-layout');
      if(!this.container) return;
      // 載入已保存順序（需先於啟用前整理 DOM）
      this.applySavedOrder();
      // 準備所有面板
      this.getPanels().forEach(p=>{ this.addHandle(p); this.makeDraggable(p); });
      // 容器事件（拖入排序計算）
      this._over = this.handleDragOver.bind(this);
      this._drop = this.handleDrop.bind(this);
      this.container.addEventListener('dragover', this._over);
      this.container.addEventListener('drop', this._drop);
      this.enabled = true;
    },
    disable(){
      if(!this.enabled || !this.container) return;
      this.getPanels().forEach(p=>{ p.removeAttribute('draggable'); p.classList.remove('draggable','dragging'); });
      this.container.removeEventListener('dragover', this._over);
      this.container.removeEventListener('drop', this._drop);
      // 清理 handle（保留亦可，這裡選擇保留，僅停用拖拽）
      this.enabled = false;
    },
    init(){
      const onResize = ()=>{ this.isDesktop()? this.enable(): this.disable(); };
      onResize();
      window.addEventListener('resize', ()=>{ clearTimeout(this._rt); this._rt = setTimeout(onResize, 200); });
    }
  };

  // ⌨️ Keyboard Shortcuts and Accessibility
  const keyboardManager = {
    shortcuts: new Map([
      ['Space', () => this.togglePlayback()],
      ['ArrowLeft', () => this.previousTrack()],
      ['ArrowRight', () => this.nextTrack()],
      ['ArrowUp', () => this.volumeUp()],
      ['ArrowDown', () => this.volumeDown()],
      ['KeyM', () => this.toggleMute()],
      ['KeyS', () => this.focusSearch()],
      ['KeyL', () => this.toggleLyricsAutoScroll()],
      ['KeyR', () => this.refreshAll()],
      ['Escape', () => this.closeModals()]
    ]),
    
    init() {
      document.addEventListener('keydown', this.handleKeydown.bind(this));
      this.addAriaLabels();
      this.improveScreenReaderSupport();
    },
    
    handleKeydown(e) {
      // Don't intercept if user is typing in an input
      if (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA') {
        return;
      }
      
      const key = e.code;
      const action = this.shortcuts.get(key);
      
      if (action && (e.ctrlKey || e.metaKey)) {
        e.preventDefault();
        action.call(this);
      }
    },
    
    async togglePlayback() {
      try {
        const isPlaying = state.lastPlayer?.is_playing;
        await doPost(`/spotify/player/${isPlaying ? 'pause' : 'play'}`);
        setTimeout(loadPlayer, 300);
      } catch (e) {
        console.error('Playback control failed:', e);
      }
    },
    
    async previousTrack() {
      try {
        await doPost('/spotify/player/previous');
        setTimeout(loadPlayer, 500);
      } catch (e) {
        console.error('Previous track failed:', e);
      }
    },
    
    async nextTrack() {
      try {
        await doPost('/spotify/player/next');
        setTimeout(loadPlayer, 500);
      } catch (e) {
        console.error('Next track failed:', e);
      }
    },
    
    volumeUp() {
      if (window.SpMiniPlayer && typeof window.SpMiniPlayer.adjustVolume === 'function') {
        window.SpMiniPlayer.adjustVolume(0.1);
      }
    },
    
    volumeDown() {
      if (window.SpMiniPlayer && typeof window.SpMiniPlayer.adjustVolume === 'function') {
        window.SpMiniPlayer.adjustVolume(-0.1);
      }
    },
    
    toggleMute() {
      if (window.SpMiniPlayer && typeof window.SpMiniPlayer.toggleMute === 'function') {
        window.SpMiniPlayer.toggleMute();
      }
    },
    
    focusSearch() {
      const searchInput = $('#sp-search-input');
      if (searchInput) {
        searchInput.focus();
        searchInput.select();
      }
    },
    
    toggleLyricsAutoScroll() {
      if (window.SpMiniPlayer && typeof window.SpMiniPlayer.toggleAutoScroll === 'function') {
        window.SpMiniPlayer.toggleAutoScroll();
      }
    },
    
    refreshAll() {
      loadPlayer();
      loadRecent();
      loadQueue();
    },
    
    closeModals() {
      // Close any open modals or overlays
      const modals = document.querySelectorAll('.modal.show');
      modals.forEach(modal => {
        const bsModal = bootstrap.Modal.getInstance(modal);
        if (bsModal) bsModal.hide();
      });
    },
    
    addAriaLabels() {
      // Add missing aria-labels for better screen reader support
      const elements = [
        { selector: '#sp-refresh-all', label: '重新整理所有資料' },
        { selector: '#sp-link-btn', label: '連結 Spotify 帳號' },
        { selector: '#sp-open-web', label: '開啟 Spotify 網頁版' },
        { selector: '#sp-copy-share', label: '複製分享連結' },
        { selector: '.sp-nav-btn', label: '切換面板' }
      ];
      
      elements.forEach(({ selector, label }) => {
        const elements = document.querySelectorAll(selector);
        elements.forEach(el => {
          if (!el.getAttribute('aria-label')) {
            el.setAttribute('aria-label', label);
          }
        });
      });
    },
    
    improveScreenReaderSupport() {
      // Add live regions for dynamic content updates
      const liveRegion = document.createElement('div');
      liveRegion.setAttribute('aria-live', 'polite');
      liveRegion.setAttribute('aria-atomic', 'false');
      liveRegion.className = 'sr-only';
      liveRegion.id = 'sp-live-region';
      document.body.appendChild(liveRegion);
      
      // Announce important state changes
      this.announceStateChanges();
    },
    
    announceStateChanges() {
      const liveRegion = $('#sp-live-region');
      if (!liveRegion) return;
      
      // Monitor player state changes
      const originalRenderPlayer = renderPlayer;
      renderPlayer = function(data) {
        originalRenderPlayer(data);
        if (data?.item) {
          liveRegion.textContent = `正在播放：${data.item.name} - ${data.item.artists?.map(a => a.name).join(', ')}`;
        }
      };
    }
  };

  // 讓外部（迷你播放器）可要求目前狀態一次性推播
  window.SpPushToMini = function(){
    try{
      if(window.SpMiniPlayer && state.lastPlayer){
        const d = state.lastPlayer;
        const t = d?.item || null;
        window.SpMiniPlayer.updatePlayback({
          playing: !!d?.is_playing,
          progressMs: d?.progress_ms||0,
          durationMs: t?.duration_ms||0,
          track: t,
        });
        const idx = typeof state.lyrics?._lastIdx==='number'? state.lyrics._lastIdx : -1;
  window.SpMiniPlayer.updateLyrics({ lines: state.lyrics?.lines||[], idx, key: (state.lyrics?.fetchedFor||'') });
      }
    }catch(_e){}
  };

  // 提供快速注入最新 player 狀態（例如使用者點「上一首/下一首」後立即刷新畫面與歌詞）
  window.SpInjectPlayerState = function(playerObj){
    try{
      if(!playerObj || typeof playerObj !== 'object') return;
      state.lastPlayer = playerObj;
      state.lastProgressTs = Date.now();
      renderPlayer(playerObj);
    }catch(_e){}
  };

  // Sync hook: called by expanded/mini player after a successful seek
  window.SpAfterSeek = function(positionMs){
    try{
      if(!state.lastPlayer || !state.lastPlayer.item) return;
      const total = state.lastPlayer.item.duration_ms||0;
      const pos = Math.max(0, Math.min(Number(positionMs)||0, total));
      state.lastPlayer.progress_ms = pos;
      state.lastProgressTs = Date.now();
      // Update lyrics highlight immediately for better UX
      try{ highlightLyrics(pos); }catch(_e){}
      // Re-render hero to refresh progress bar/time
      renderPlayer(state.lastPlayer);
    }catch(_e){}
  };

  function fmtDuration(ms){ if(!ms&&ms!==0) return '-'; const s=Math.floor(ms/1000); const m=Math.floor(s/60); const r=s%60; return `${m}:${r.toString().padStart(2,'0')}`; }
  // 輕量化進度更新：避免每秒整個重繪
  function updateProgressUI(progress, total){
    const bar = $('#sp-progress-bar'); if(bar){
      const pct = total? Math.min(100, Math.max(0, (progress/total)*100)) : 0;
      bar.style.width = pct + '%';
      bar.setAttribute('aria-valuenow', String(progress));
      bar.setAttribute('aria-valuemax', String(total||0));
    }
    const t1 = $('#sp-time-elapsed'); if(t1) t1.textContent = fmtDuration(progress);
    const t2 = $('#sp-time-total'); if(t2) t2.textContent = fmtDuration(total||0);
  }
  function elTrack(item, opts={}){
    if(!item) return '<div class="empty">無資料</div>';
    const t = item.track || item;
    if(!t) return '<div class="empty">(無 track)</div>';
    const img = t.album?.images?.[2]?.url || t.album?.images?.[1]?.url || t.album?.images?.[0]?.url || '';
    const name = t.name || '(未命名)';
    const artists = (t.artists||[]).map(a=>a.name).join(', ');
    const openUrl = t.external_urls?.spotify || (t.id? `https://open.spotify.com/track/${t.id}` : '#');
    const owner = !!opts.owner;
    const index = opts.index || 0;
    
    // Enhanced image with lazy loading support
    const imgElement = img ? 
      `<img class="cover lazy" data-src="${img}" alt="${name} 專輯封面" loading="lazy">` :
      `<div class="cover placeholder"><i class="fas fa-music"></i></div>`;
    
    const controls = owner ? `
      <div class="btn-group btn-group-sm ms-2" role="group">
        <a class="btn btn-outline-light" href="${openUrl}" target="_blank" rel="noopener" title="開啟 Spotify" aria-label="在 Spotify 中開啟 ${name}"><i class="fas fa-external-link-alt"></i></a>
        <button class="btn btn-success" data-act="addq" data-uri="${t.uri||''}" title="加入佇列" aria-label="將 ${name} 加入佇列"><i class="fas fa-plus"></i></button>
        <button class="btn btn-primary" data-act="playnow" data-uri="${t.uri||''}" title="立即播放" aria-label="立即播放 ${name}"><i class="fas fa-play"></i></button>
      </div>`
    : `
      <div class="ms-2">
        <a class="btn btn-outline-light btn-sm" href="${openUrl}" target="_blank" rel="noopener" title="開啟 Spotify" aria-label="在 Spotify 中開啟 ${name}"><i class="fas fa-external-link-alt"></i></a>
      </div>`;
      
    const trackElement = `<div class="track-item d-flex align-items-center" 
      data-uri="${t.uri||''}" 
      data-index="${index}" 
      tabindex="0" 
      role="listitem" 
      aria-label="${name} by ${artists}">
      ${imgElement}
      <div class="flex-grow-1">
        <div class="fw-semibold">${name}</div>
        <div class="text-muted small">${artists}</div>
      </div>
      <div class="text-muted small" aria-label="播放時長">${fmtDuration(t.duration_ms)}</div>
      ${controls}
    </div>`;
    
    return trackElement;
  }

  async function playNowUri(uri){
    if(!uri) return;
    try{
      // 嘗試使用 Web Playback SDK 裝置
      await ensureWebPlayback();
      let tries=0;
      const waitReady=()=> new Promise(res=>{
        const t = setInterval(()=>{
          if(state.sdkConnected && state.sdkDeviceId){ clearInterval(t); res(true); }
          else if(++tries>25){ clearInterval(t); res(false); }
        }, 200);
      });
      const ok = await waitReady();
      const body = { uris:[uri] };
      if(ok && state.sdkDeviceId){
        await doPost(`/spotify/player/play?device_id=${encodeURIComponent(state.sdkDeviceId)}`, body);
      } else {
        await doPost('/spotify/player/play', body);
      }
      setTimeout(()=>{ loadPlayer(); loadQueue(); }, 800);
    }catch(e){ alert('播放失敗，請確認已連結 Spotify 並擁有控制權'); }
  }

  // 將 URI 加入佇列的防呆輔助：限制類型並在沒有作用中裝置時自動嘗試轉移
  async function addToQueueWithGuards(uri){
    if(!uri) return { ok:false, error: 'MISSING_URI' };
    // 僅允許 track 或 episode 類型加入佇列；playlist/album 會導致 400
    try{
      const seg = String(uri).split(':');
      const type = seg[1] || '';
      if(type !== 'track' && type !== 'episode'){
        return { ok:false, error: 'UNSUPPORTED_URI', hint: '只能將單曲或 Podcast 集數加入佇列。若要播放清單或專輯，請使用「播放」按鈕。' };
      }
    }catch(_e){ /* 忽略 */ }
    let resp = await doPost('/spotify/player/queue/add', { uri });
    if(resp && resp.error === 'NO_ACTIVE_DEVICE'){
      try{
        const transferred = await autoTransferIfPossible();
        if(transferred){ resp = await doPost('/spotify/player/queue/add', { uri }); }
      }catch(_e){ /* 忽略 */ }
    }
    return resp;
  }

  function bindTrackItemActions(root){
    if(!root) return;
    root.querySelectorAll('[data-act="addq"]').forEach(btn=>{
      btn.addEventListener('click', async ()=>{
        const uri = btn.getAttribute('data-uri');
        if(!uri) return;
  const resp = await addToQueueWithGuards(uri);
        if(resp && resp.error){ alert(resp.hint || ('加入佇列失敗：'+resp.error)); }
        else { loadQueue(); }
      });
    });
    root.querySelectorAll('[data-act="playnow"]').forEach(btn=>{
      btn.addEventListener('click', async ()=>{
        const uri = btn.getAttribute('data-uri');
        if(!uri) return;
        await playNowUri(uri);
      });
    });
  }

  function renderProfile(d){
    const root = $('#sp-profile');
    if(!d){ 
      root.innerHTML='<div class="empty">讀取失敗</div>'; 
      // Reset avatar state on error
      const av = $('#sp-hero-avatar');
      const placeholder = $('.hero-avatar.placeholder');
      if(av) av.classList.add('d-none');
      if(placeholder) placeholder.style.display = '';
      return; 
    }
    
    // Handle hero avatar display logic
    const av = $('#sp-hero-avatar');
    const placeholder = $('.hero-avatar.placeholder');
    
    if(d.images?.[0]?.url){
      // User has avatar - show image, hide placeholder
      if(av){ 
        av.src = d.images[0].url; 
        av.classList.remove('d-none');
        
        // Add error handling for failed avatar loads
        av.onerror = function() {
          av.classList.add('d-none');
          if(placeholder) placeholder.style.display = '';
        };
        
        av.onload = function() {
          if(placeholder) placeholder.style.display = 'none';
        };
      }
    } else {
      // User has no avatar - hide image, show placeholder
      if(av) {
        av.classList.add('d-none');
        av.src = ''; // Clear any previous src
      }
      if(placeholder) placeholder.style.display = '';
    }
    root.innerHTML = `
      <div class="d-flex align-items-center gap-3 mb-2">
        <img src="${d.images?.[0]?.url||''}" style="width:64px;height:64px;border-radius:8px;object-fit:cover;background:#111" alt="pfp">
        <div>
          <div class="h6 mb-1">${d.display_name||d.id}</div>
          <div class="text-muted small">ID: ${d.id}</div>
          <div class="text-muted small">產品: ${d.product||'-'}</div>
        </div>
      </div>
      <div class="small text-muted">關注藝人：<span id="sp-following-count">--</span></div>
    `;
  }

  function renderPlaylists(d){
    const root = $('#sp-playlists');
    if(!d){ root.innerHTML='<div class="empty">讀取失敗</div>'; return; }
  const owner = state.isOwner && !state.isViewOnly;
    const items = (d.items||[]).map(p=>{
      const img = p.images?.[2]?.url||p.images?.[1]?.url||p.images?.[0]?.url||'';
      const openUrl = p.external_urls?.spotify || (p.id? `https://open.spotify.com/playlist/${p.id}` : '#');
      const total = p.tracks?.total||0;
      const controls = owner ? `
        <div class="btn-group btn-group-sm ms-2" role="group">
          <a class="btn btn-outline-light" href="${openUrl}" target="_blank" rel="noopener" title="開啟 Spotify"><i class="fas fa-external-link-alt"></i></a>
          <button class="btn btn-primary" data-act="playctx" data-context="${p.uri||''}" title="立即播放此清單"><i class="fas fa-play"></i></button>
        </div>`
        : `
        <div class="ms-2"><a class="btn btn-outline-light btn-sm" href="${openUrl}" target="_blank" rel="noopener" title="開啟 Spotify"><i class="fas fa-external-link-alt"></i></a></div>`;
      return `<div class="playlist-item d-flex align-items-center">
  ${img ? `<img class=\"cover lazy\" data-src=\"${img}\" alt=\"\" loading=\"lazy\">` : `<div class=\"cover placeholder\"><i class=\"fas fa-music\"></i></div>`}
        <div class="flex-grow-1">
          <div class="fw-semibold">${p.name}</div>
          <div class="text-muted small">${total} 首曲目</div>
        </div>
        ${controls}
      </div>`;
    });
    root.innerHTML = items.join('') || '<div class="empty">沒有播放清單</div>';
    if(owner){
      // 綁定播放清單播放（以 context 播放；Spotify 不支援將 playlist 直接加入佇列）
      root.querySelectorAll('[data-act="playctx"]').forEach(btn=>{
        btn.addEventListener('click', async ()=>{
          const ctx = btn.getAttribute('data-context');
          if(!ctx) return;
          try{
            await ensureWebPlayback();
            let tries=0; const waitReady=()=> new Promise(res=>{ const t=setInterval(()=>{ if(state.sdkConnected&&state.sdkDeviceId){clearInterval(t);res(true);} else if(++tries>25){clearInterval(t);res(false);} },200); });
            const ok = await waitReady();
            const body = { context_uri: ctx };
            if(ok && state.sdkDeviceId){ await doPost(`/spotify/player/play?device_id=${encodeURIComponent(state.sdkDeviceId)}`, body); }
            else { await doPost('/spotify/player/play', body); }
            setTimeout(()=>{ loadPlayer(); loadQueue(); }, 800);
          }catch(e){ alert('播放清單失敗，請確認已連結且擁有控制權'); }
        });
      });
    }
  // Lazy load playlist thumbnails
  root.querySelectorAll('img.lazy').forEach(img => { imageOptimizer.observe(img); });
  }

  function renderTracks(d){
    const root = $('#sp-tracks');
    if(!d){ root.innerHTML='<div class="empty">讀取失敗</div>'; return; }
    const owner = state.isOwner && !state.isViewOnly;
    const items = (d.items||[]).map((it, index) => elTrack(it, {owner, index}));
    root.innerHTML = items.join('') || '<div class="empty">尚無收藏曲目</div>';
    
    if(owner) {
      bindTrackItemActions(root);
    }
    
    // Initialize lazy loading for images
    root.querySelectorAll('img.lazy').forEach(img => {
      imageOptimizer.observe(img);
    });
  }

  function renderRecent(d){
    const root = $('#sp-recent');
    if(!d){ root.innerHTML='<div class="empty">讀取失敗</div>'; return; }
    // 若後端回傳錯誤（我們在 loadRecent 時包裝成 {_error:true, error, hint}）
    if(d._error){
      const hint = d.hint ? `<div class="text-muted small mt-1">${d.hint}</div>` : '';
      root.innerHTML = `<div class="empty">讀取失敗 (${d.error||'ERROR'})${hint}</div>`;
      return;
    }
    const owner = state.isOwner && !state.isViewOnly;
    const items = (d.items||[]).map((it, index) => elTrack(it, {owner, index}));
    root.innerHTML = items.join('') || '<div class="empty">沒有最近播放</div>';
    
    if(owner) {
      bindTrackItemActions(root);
    }
    
    // Initialize lazy loading for images
    root.querySelectorAll('img.lazy').forEach(img => {
      imageOptimizer.observe(img);
    });
  }

  function renderPlayer(d){
    const root = $('#sp-player');
    if(!d){ root.innerHTML='<div class="empty">無法取得狀態</div>'; tryFallbackLyrics(); return; }
    const isPlaying = !!d.is_playing;
    let track = d.item || null;
    if(!track){ root.innerHTML='<div class="empty">沒有正在播放的曲目</div>'; tryFallbackLyrics(); return; }
    // 若曲目變更，節流刷新佇列（避免頻繁 429）
    try{
      const keyNow = (track.id || track.uri || (track.name+'|'+((track.artists||[])[0]?.name||'')));
      if(keyNow && keyNow !== state._lastTrackKey){
        state._lastTrackKey = keyNow;
        if(state._queueRefreshTimer) clearTimeout(state._queueRefreshTimer);
        // 延遲 600ms，讓 Spotify 的 queue API 同步到最新
        state._queueRefreshTimer = setTimeout(()=>{ try{ loadQueue(); }catch(_e){} }, 600);
      }
    }catch(_e){}
    const img = track.album?.images?.[2]?.url || track.album?.images?.[1]?.url || track.album?.images?.[0]?.url || '';
    const progress = d.progress_ms||0; const total = track.duration_ms||0; const pct = total? (progress/total*100).toFixed(1):0;
    root.innerHTML = `
      <div class="d-flex gap-3 mb-2">
        <img class="cover" src="${img}">
        <div class="flex-grow-1">
          <div class="fw-semibold">${track.name||'(未命名)'}</div>
          <div class="text-muted small">${(track.artists||[]).map(a=>a.name).join(', ')}</div>
          <div class="progress mt-1">
            <div id="sp-progress-bar" class="progress-bar" role="progressbar" style="width:${pct}%" aria-valuenow="${progress}" aria-valuemin="0" aria-valuemax="${total}"></div>
          </div>
          <div class="d-flex justify-content-between text-muted small mt-1">
            <span id="sp-time-elapsed">${fmtDuration(progress)}</span><span id="sp-time-total">${fmtDuration(total)}</span>
          </div>
          <div class="mt-1"><span class="badge ${isPlaying?'bg-success':'bg-secondary'}">${isPlaying? '播放中':'已暫停'}</span></div>
        </div>
      </div>`;
    state.lastPlayer = d; state.lastProgressTs = Date.now();
    // 同步音量到迷你/展開播放器（若後端提供裝置音量）
    try{
      const volp = d?.device?.volume_percent;
      if(typeof volp === 'number' && window.SpMiniPlayer && typeof window.SpMiniPlayer.setVolume==='function'){
        window.SpMiniPlayer.setVolume(Math.max(0, Math.min(1, volp/100)));
      }
    }catch(_e){}
    // 推送到迷你播放器
    try{
      if(window.SpMiniPlayer){
        const t = d?.item || null;
        window.SpMiniPlayer.updatePlayback({
          playing: !!d?.is_playing,
          progressMs: d?.progress_ms||0,
          durationMs: t?.duration_ms||0,
          track: t,
        });
      }
    }catch(_e){}
    // 裝置名稱顯示（若可用）
    const devEl = $('#sp-device-name');
    if(devEl){
      const name = d.device?.name || '';
      if(name){ devEl.classList.remove('d-none'); devEl.innerHTML = `<i class="fas fa-headphones"></i> ${name}`; }
      else { devEl.classList.add('d-none'); }
    }
    // 更新 favicon 與文件標題
    updateFaviconAndTitle(img, track);
    // 歌詞抓取（一次），高亮改由本地 tick 主導
    scheduleLyricsLoad(track, progress, isPlaying);
    // 依狀態調整輪詢間隔
    adjustPolling();
    // 在曲目接近結束時預約一次即時抓取，縮短切歌延遲
    if(state.nextEdgeTimer){ clearTimeout(state.nextEdgeTimer); state.nextEdgeTimer=null; }
    if(isPlaying && total>0 && progress>=0){
      const remain = Math.max(0, total - progress);
      // 加個緩衝 200ms，避免時間誤差
      if(remain > 400 && remain < 20*60*1000){
        state.nextEdgeTimer = setTimeout(()=>{ loadPlayer(); }, remain + 200);
      }
    }
  }

  function renderDevices(d){
    const root = $('#sp-devices');
    if(!root) return;
    if(!d){ root.innerHTML='<div class="empty">讀取失敗</div>'; return; }
    const devices = d.devices||[];
    if(!devices.length){ root.innerHTML='<div class="empty">沒有可用裝置</div>'; return; }
    root.innerHTML = devices.map(dev=>{
      const icon = dev.type==='Computer'?'fa-desktop': (dev.type==='Smartphone'?'fa-mobile-alt': (dev.type==='Speaker'?'fa-volume-up':'fa-headphones'));
      const active = dev.is_active ? '<span class="badge bg-success">作用中</span>' : '';
      return `<div class="device-item">
        <i class="fas ${icon} text-muted"></i>
        <div class="flex-grow-1">
          <div class="name">${dev.name||'(未命名)'}</div>
          <div class="text-muted small">${dev.type||'-'}${dev.is_restricted?' · 受限制':''}</div>
        </div>
        ${active}
        <button class="btn btn-sm btn-outline-light owner-only" data-owner-required="true" data-act="transfer" data-id="${dev.id}"><i class="fas fa-share"></i> 切到此裝置</button>
      </div>`;
    }).join('');
    // 綁定 transfer
    root.querySelectorAll('[data-act="transfer"]').forEach(btn=>{
      btn.addEventListener('click', async ()=>{
        const id = btn.getAttribute('data-id');
        await doPost('/spotify/player/transfer',{device_id:id, play:true});
        setTimeout(()=>{ loadPlayer(); loadDevices(); }, 1000);
      });
    });
  }

  function renderQueue(d){
    const root = $('#sp-queue');
    if(!root) return;
    if(!d){ root.innerHTML='<div class="empty">讀取失敗</div>'; return; }
    const cur = d.currently_playing || d.current_track || null;
    const q = d.queue || [];
    const owner = state.isOwner && !state.isViewOnly;
    
    const curHtml = cur ? `<div class="mb-2"><div class="text-muted small">正在播放</div>${elTrack(cur, {owner, index: -1})}</div>` : '';
    const list = q.length ? q.map((it, index) => elTrack(it, {owner, index})).join('') : '<div class="empty">佇列為空</div>';
    
    root.innerHTML = `${curHtml}<div class="text-muted small mt-2 mb-1">接續播放</div><div class="queue-list" role="list" aria-label="播放佇列">${list}</div>`;
    // 預抓下一首的歌詞，切歌能即時顯示
    try{
      const nextItem = q && q.length ? (q[0].track || q[0]) : null;
      if(nextItem && window.SpPrefetchLyricsFor){ window.SpPrefetchLyricsFor(nextItem); }
    }catch(_e){}
    
    if(owner){ 
      bindTrackItemActions(root);
      // Drag-reorder temporarily disabled (await backend endpoint)
    }
    
    // Initialize lazy loading for images
    root.querySelectorAll('img.lazy').forEach(img => {
      imageOptimizer.observe(img);
    });
  }

  function setLinkState(j){
    const badge = $('#sp-link-state');
    const linkBtn = $('#sp-link-btn');
    const refreshAll = $('#sp-refresh-all');
    const openWeb = $('#sp-open-web');
    const main = $('#sp-main');
    const viewOnlyBadge = $('#sp-viewonly-indicator');
    // 若核心元素缺失，安全跳過（可能載入到錯誤頁面或模板變更）
    if(!badge){
      console.warn('[Spotify] 缺少 #sp-link-state 元素，略過狀態渲染');
      return;
    }
  // 若模板注入 is_owner，強化判斷
  const container = document.querySelector('.spotify-root');
  if(container){ state.isOwner = container.getAttribute('data-is-owner')==='1'; state.targetUser = state.targetUser || container.getAttribute('data-target-user')||''; }
  // 記錄登入狀態
  state.loggedIn = !!j.logged_in;
  const isViewOnly = !!j.view_only || (!state.isOwner && !!state.targetUser && state.targetUser !== '');
  state.isViewOnly = isViewOnly;
    if(viewOnlyBadge){ viewOnlyBadge.classList.toggle('d-none', !isViewOnly); }
    if(!j.logged_in && !isViewOnly){
      badge.className='badge bg-danger';
      badge.textContent='未登入';
      if(linkBtn) linkBtn.style.display='none';
      if(refreshAll) refreshAll.style.display='none';
      if(main) main.style.display='none';
      showNotice('請先登入以使用 Spotify 面板');
      return;
    }
  if(!j.linked){
      badge.className='badge bg-warning text-dark';
      badge.textContent=isViewOnly? '尚未連結 (分享)' : '未連結';
      // 分享模式不允許直接連結
      if(linkBtn) linkBtn.style.display= isViewOnly? 'none':'inline-block';
      if(refreshAll) refreshAll.style.display='none';
      if(openWeb) openWeb.classList.add('d-none');
      if(main) main.style.display='none';
      showNotice(isViewOnly? '此使用者尚未連結 Spotify' : '尚未連結 Spotify，請先進行授權');
      return;
  }
    state.linked = true; state.product = j.product; 
    badge.className='badge '+ (isViewOnly? 'bg-secondary':'bg-success');
    badge.textContent= isViewOnly? '已連結 (唯讀)' : '已連結';
  if(linkBtn) linkBtn.style.display='none';
    if(refreshAll) refreshAll.style.display= isViewOnly? 'none':'inline-block';
  if(openWeb){ openWeb.classList.toggle('d-none', false); }
    if(main) main.style.display='block';
    const prod = $('#sp-product'); if(prod){ prod.textContent = (j.product||'-').toUpperCase(); prod.classList.remove('d-none'); prod.classList.toggle('bg-dark', true); }
  // 控制權限：唯讀模式禁用所有 owner-only 控制
    if(isViewOnly){
      $$('.owner-only').forEach(el=>{
        el.classList.add('disabled');
        try{ el.setAttribute('aria-disabled','true'); }catch(_e){}
        el.querySelectorAll('button, input').forEach(c=>{ c.disabled=true; try{ c.setAttribute('aria-disabled','true'); }catch(_e){} });
      });
    } else {
      $$('.owner-only').forEach(el=>{
        el.classList.remove('disabled');
        try{ el.removeAttribute('aria-disabled'); }catch(_e){}
        el.querySelectorAll('button, input').forEach(c=>{ c.disabled=false; try{ c.removeAttribute('aria-disabled'); }catch(_e){} });
      });
      ensurePolling();
    }
  }

  function buildUserQuery(){
    const params = new URLSearchParams(window.location.search);
    const urlUser = params.get('user');
    const u = urlUser || (state.isViewOnly && state.targetUser ? state.targetUser : '');
    return u? ('?user='+encodeURIComponent(u)) : '';
  }

  async function loadStatus(){
    // 先嘗試使用 SSR 初始狀態（若存在），立即呈現
    try{
      const node = document.getElementById('sp-initial');
      if(node && node.textContent){
        const init = JSON.parse(node.textContent||'{}');
        if(init && (typeof init==='object')){
          setLinkState(init);
        }
      }
    }catch(_e){}
    // 再以 API 校正最新狀態
    const {data} = await api('/spotify/status'+buildUserQuery());
    if(data){
      // 從後端校正 view_only/target_user
      if(typeof data.view_only !== 'undefined') state.isViewOnly = !!data.view_only;
      if(data.target_user) state.targetUser = data.target_user;
      setLinkState(data);
      // 擁有者模式：嘗試載入保存的音量偏好，初始化滑桿與顯示
      try{
        if(state.isOwner && !state.isViewOnly){
          const pref = await api('/spotify/prefs/volume');
          if(pref.ok && pref.data){
            const v = pref.data.volume_percent;
            if(typeof v==='number'){
              const slider = document.getElementById('sp-volume');
              if(slider){ slider.value = String(v); const lab=$('#sp-volume-val'); if(lab) lab.textContent=String(v); }
              // 同步展開播放器的音量 UI（若存在）
              try{
                const xp = document.getElementById('xp-volume');
                if(xp){ xp.value = String(v); const xpl=$('#xp-volume-val'); if(xpl) xpl.textContent = String(v)+'%'; }
              }catch(_e){}
              // 若 SDK 已可用也同步一次
              try{ if(window.SpotifySDK && typeof window.SpotifySDK.setVolume==='function'){ window.SpotifySDK.setVolume(v/100); } }catch(_e){}
            }
          }
        }
      }catch(_e){}
      // 僅已連結情況下刷新內容，避免未登入/未連結噴 401
      if(data.linked) refreshAll();
    }
  }

  async function loadProfile(){
    const {ok,data} = await api('/spotify/me'+buildUserQuery());
    renderProfile(ok?data:null);
    if(ok){ state.product = data.product; }
  }
  async function loadFollowing(){
    // 取得關注藝人數量並更新到 #sp-following-count（若元素不存在則忽略）
    const el = document.getElementById('sp-following-count');
    if(!el) return;
    const {ok,data} = await api('/spotify/following/artists'+buildUserQuery());
    if(ok){
      try{
        const total = (data?.artists?.total ?? data?.total ?? (Array.isArray(data?.items)? data.items.length : 0));
        el.textContent = typeof total === 'number' ? total : '--';
      }catch{ el.textContent = '--'; }
    } else {
      el.textContent = '--';
    }
  }
  async function loadPlaylists(){
    const cacheKey = `playlists:${state.targetUser || 'me'}`;
    const cached = cache.get(cacheKey);
    if (cached) {
      renderPlaylists(cached);
      return;
    }
    
    const element = $('#sp-playlists');
    loadingStates.show(element, 'playlist');
    
    const {ok,data} = await api('/spotify/playlists'+buildUserQuery());
    loadingStates.hide(element);
    
    if (ok && data) {
      cache.set(cacheKey, data);
    }
    renderPlaylists(ok?data:null);
  }
  
  async function loadTracks(){
    const cacheKey = `tracks:${state.targetUser || 'me'}`;
    const cached = cache.get(cacheKey);
    if (cached) {
      renderTracks(cached);
      return;
    }
    
    const element = $('#sp-tracks');
    loadingStates.show(element, 'track');
    
    const {ok,data} = await api('/spotify/library/tracks'+buildUserQuery());
    loadingStates.hide(element);
    
    if (ok && data) {
      cache.set(cacheKey, data);
    }
    renderTracks(ok?data:null);
  }
  
  async function loadRecent(){
    const cacheKey = `recent:${state.targetUser || 'me'}`;
    const cached = cache.get(cacheKey);
    if (cached) {
      renderRecent(cached);
      return;
    }
    
    const element = $('#sp-recent');
    loadingStates.show(element, 'track');
    
    const {ok,data,status} = await api('/spotify/player/recent'+buildUserQuery());
    loadingStates.hide(element);
    
    if(ok){
      state.recent = data.items||[];
      cache.set(cacheKey, data);
      renderRecent(data);
    } else {
      state.recent = [];
      // 後端 400 可能回傳 {error, message, hint}; 將 hint 顯示給使用者以利診斷 (例如缺少 scope)
      renderRecent(data? {_error:true, error:data.error, hint:data.hint || data.message}: null);
    }
  }
  async function loadPlayer(){
    if(!state.linked) return;
    
    const element = $('#sp-player');
    loadingStates.show(element, 'player');
    
    const primary = await api('/spotify/player/state'+buildUserQuery());
    loadingStates.hide(element);
    
    if(primary.ok){
      let d = primary.data;
      const empty = !d || Object.keys(d).length===0 || !d.item;
      if(empty){
        // 回退使用 /currently-playing 端點再試一次
        const alt = await api('/spotify/player/current'+buildUserQuery());
        if(alt.ok && alt.data && (alt.data.item || alt.data.currently_playing_type)){
          // 標記使用回退資料
            d = Object.assign({ _fallback:true }, alt.data);
        }
      }
      renderPlayer(d);
    } else {
      // 顯示提示
      showNoticeFromError(primary.data);
      renderPlayer(null);
    }
  }

  async function autoTransferIfPossible(){
    const notice = $('#sp-notice');
    const dev = await api('/spotify/player/devices');
    if(!dev.ok){ return false; }
    const devices = dev.data?.devices||[];
    if(!devices.length){
  if(notice){ notice.style.display='block'; notice.textContent='沒有可用裝置，請先在官方 App 登入並播放。'; }
  try{ spToast('沒有可用裝置，請在 Spotify App 播放一首歌後重試', 'info'); }catch(_e){}
      return false;
    }
    // 已有 active 裝置則不轉移
    if(devices.some(d=>d.is_active)) return true;
    const target = devices.find(d=>d.type==='Computer')||devices[0];
    const res = await doPost('/spotify/player/transfer',{device_id: target.id, play:true});
    if(res && res.ok){
      if(notice){ notice.style.display='block'; notice.textContent='已自動切換裝置：'+ (target.name||'(未命名)'); }
      return true;
    }
    return false;
  }
  async function loadDevices(){
    const {ok,data} = await api('/spotify/player/devices');
    renderDevices(ok?data:null);
  }
  async function loadQueue(){
    const {ok,data,status} = await api('/spotify/player/queue'+buildUserQuery());
    renderQueue(ok?data:null);
  }
  async function loadParty(){
    // 後端尚未實作一起聽 API，暫時顯示占位
    $('#sp-party').innerHTML='<div class="text-muted">(等待後端一起聽 API) 若已加入，請稍後刷新。</div>';
  }

  function refreshAll(){
    if(!state.linked) return;
    if(!state.loggedIn && !state.isViewOnly) return;
    loadProfile(); loadFollowing();
    if(!state.isViewOnly){ loadDevices(); }
    loadPlaylists(); loadTracks(); loadRecent(); loadPlayer(); loadQueue(); loadParty();
  }

  function tickLocalProgress(){
    if(!state.lastPlayer || !state.lastPlayer.is_playing) return;
    const item = state.lastPlayer.item; if(!item) return;
    const elapsed = Date.now() - state.lastProgressTs; // ms since last fetch
    const total = item.duration_ms||0;
    const cur = state.lastPlayer.progress_ms||0;
    const newProgress = Math.min(cur + elapsed, total);
    // Update cached state and last ts for next tick
    state.lastPlayer.progress_ms = newProgress;
    state.lastProgressTs = Date.now();
    // Update progress bar/time only (avoid full re-render flicker)
    const bar = document.getElementById('sp-progress-bar');
    if(bar){ updateProgressUI(newProgress, total); }
    // Keep mini player progress in sync without rebuilding everything
    try{
      if(window.SpMiniPlayer && state.lastPlayer){
        window.SpMiniPlayer.updatePlayback({
          playing: true,
          progressMs: newProgress,
          durationMs: total,
          track: item,
        });
      }
    }catch(_e){}
    // Update lyrics highlight frequently for better sync
    if (state.lyrics?.lines?.length > 0) {
      const currentKey = trackKey(item);
      if (currentKey && state.lyrics.fetchedFor === currentKey) {
        highlightLyrics(newProgress);
      }
    }
    // If progress UI wasn't present (first paint or DOM replaced), do a safe re-render
    if(!bar){
      try{ renderPlayer(state.lastPlayer); }catch(_e){}
    }
  }
  // 由 SDK 事件即時更新畫面，避免整頁重抓
  function updatePlayerLive(){
    if(!state.lastPlayer) return;
    renderPlayer(state.lastPlayer);
  try{ updateMediaSessionFromState(state.lastPlayer); }catch(_e){}
  }

  function getDesiredPollInterval(){
    const hasLyrics = state.lyrics?.lines?.length > 0;
    const isPlaying = state.lastPlayer?.is_playing;
    
    if(state.sdkConnected) {
      // More frequent updates when lyrics are active
      const baseInterval = document.visibilityState === 'hidden' ? 15000 : 10000;
      return hasLyrics && isPlaying ? Math.min(baseInterval, 5000) : baseInterval;
    }
    
    if(document.visibilityState === 'hidden') return 8000;
    
    if(isPlaying) {
      // Higher frequency when lyrics are syncing
      return hasLyrics ? 2000 : 2500;
    }
    
    return 5000;
  }
  // 根據可見性、播放狀態與 SDK 連線調整輪詢間隔
  function adjustPolling(){
  if(!state.linked || state.isViewOnly) return; // 未連結或唯讀不輪詢
  // 若 SSE 已啟用，停止輪詢（以 SSE 為主）
  if(state.sseActive){ if(state.polling){ clearInterval(state.polling); state.polling=null; } return; }
    const desired = getDesiredPollInterval();
    if(state.pollInterval !== desired){
      state.pollInterval = desired;
      if(state.polling){ clearInterval(state.polling); state.polling = null; }
      state.polling = setInterval(()=>{
        loadPlayer();
        // 補充輕量同步的資料
        if(!state.isViewOnly){ loadQueue(); }
      }, state.pollInterval);
    }
  }
  // 啟動本地進度 tick 與初始輪詢
  function ensurePolling(){
    if(!state.tickTimer){
      const interval = (state.lyrics?.lines?.length > 0) ? 180 : 220;
      state.tickTimer = setInterval(()=>{ try{ tickLocalProgress(); }catch(_){} }, interval);
      state.tickTimer._interval = interval;
    }
    // 嘗試啟用 SSE（僅擁有者；唯讀模式不開啟）
    try{ maybeStartSSE(); }catch(_e){}
    adjustPolling();
  }

  // ====== SSE: 即時播放狀態推播 ======
  function sseUrl(){
    const uq = buildUserQuery();
    return `/spotify/player/stream${uq}`;
  }
  function setLiveIndicator(on){
    const dot = document.getElementById('sp-live-indicator');
    if(!dot) return;
    dot.classList.toggle('d-none', !on);
  }
  // Manage offline banner and retry
  (function initConnectivityUX(){
    const banner = document.getElementById('sp-offline-banner');
    const retryBtn = document.getElementById('sp-retry-btn');
    function updateBanner(){ if(!banner) return; banner.classList.toggle('d-none', navigator.onLine); }
    window.addEventListener('online', updateBanner);
    window.addEventListener('offline', updateBanner);
    updateBanner();
    if(retryBtn){ retryBtn.addEventListener('click', ()=>{ try{ loadPlayer(); if(!state.isViewOnly){ loadQueue(); } }catch(_e){} }); }
  })();
  function startSSE(){
    if(state.sse){ try{ state.sse.close(); }catch(_){} state.sse=null; }
    if(state.isViewOnly) return; // 分享檢視不啟用 SSE
    if(!state.linked) return;
    try{
      const es = new EventSource(sseUrl(), { withCredentials: true });
      state.sse = es; state.sseActive = true; setLiveIndicator(true);
      es.onmessage = (ev)=>{
        if(!ev || !ev.data) return;
        try{
          const data = JSON.parse(ev.data);
          if(data && typeof data === 'object'){
            state.lastPlayer = data; state.lastProgressTs = Date.now();
            renderPlayer(data);
          }
        }catch(_e){}
      };
      es.addEventListener('warn', (ev)=>{ /* 可選：顯示提示 */ });
      es.addEventListener('error', (ev)=>{
        // Token 過期或連線失敗，關閉並回退輪詢
        stopSSE();
        adjustPolling();
      });
    }catch(_e){ state.sseActive = false; setLiveIndicator(false); }
  }
  function stopSSE(){
    setLiveIndicator(false);
    state.sseActive = false;
    try{ state.sse && state.sse.close(); }catch(_e){}
    state.sse = null;
  }
  function maybeStartSSE(){
    if(state.sseActive || state.sse) return;
    if(!state.linked) return;
    if(state.isViewOnly) return;
    // 僅在頁面可見時建立 SSE，隱藏時停止以節省資源
    if(document.visibilityState === 'hidden') return;
    startSSE();
  }

  // ====== iOS PWA 背景控制（Media Session + 可選保活） ======
  function isIosPWA(){
    const ua = navigator.userAgent || '';
    const isIOS = /iPad|iPhone|iPod/.test(ua) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
    const isStandalone = window.matchMedia('(display-mode: standalone)').matches || window.navigator.standalone === true;
    return isIOS && isStandalone;
  }
  function isIOSDevice(){
    const ua = navigator.userAgent || '';
    return /iPad|iPhone|iPod/.test(ua) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  }
  function updateMediaSessionFromState(p){
    if(!('mediaSession' in navigator)) return;
    const t = p?.item; if(!t) return;
    const art = t.album?.images || [];
    navigator.mediaSession.metadata = new MediaMetadata({
      title: t.name||'',
      artist: (t.artists||[]).map(a=>a.name).join(', '),
      album: t.album?.name||'',
      artwork: art.map(img=>({src: img.url, sizes: (img.width||img.height)? `${img.width||img.height}x${img.height||img.width}` : '512x512', type: 'image/jpeg'}))
    });
    navigator.mediaSession.playbackState = p.is_playing? 'playing':'paused';
  }
  function registerMediaSessionHandlers(){
    if(!('mediaSession' in navigator)) return;
    try{
      navigator.mediaSession.setActionHandler('play', async ()=>{ await doPost('/spotify/player/play'); setTimeout(loadPlayer, 300); });
      navigator.mediaSession.setActionHandler('pause', async ()=>{ await doPost('/spotify/player/pause'); setTimeout(loadPlayer, 300); });
      navigator.mediaSession.setActionHandler('previoustrack', async ()=>{ await doPost('/spotify/player/previous'); setTimeout(loadPlayer, 300); });
      navigator.mediaSession.setActionHandler('nexttrack', async ()=>{ await doPost('/spotify/player/next'); setTimeout(loadPlayer, 300); });
      navigator.mediaSession.setActionHandler('seekto', (details)=>{ /* 可選：若需要可串 /seek */ });
    }catch(_e){}
  }
  // 可選的「靜音保活」：iOS PWA 在部分版本需要有活躍的 AudioContext 才會穩定提供鎖屏控制
  async function ensureKeepAliveAudio(){
    if(!isIosPWA()) return;
    if(state._keepAlive) return;
    try{
      const ctx = new (window.AudioContext || window.webkitAudioContext)();
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      gain.gain.value = 0.00001; // 幾乎無聲
      osc.connect(gain).connect(ctx.destination);
      osc.start();
      state._keepAlive = {ctx,osc,gain};
    }catch(_e){}
  }
  // ====== Web Playback SDK Integration ======
  async function ensureWebPlayback(){
    if(state.isViewOnly) return; // view-only 不初始化 SDK
    if(!state.isOwner) return;
    // iOS Safari / PWA 目前不支援 Spotify Web Playback SDK，本頁僅作為遙控器
    if(isIOSDevice()){
      const n = $('#sp-notice');
      if(n){ n.style.display='block'; n.textContent='iOS Safari / PWA 不支援 Spotify 網頁播放器，請在 Spotify App 播放或切換到其他裝置。'; }
      const btn = document.getElementById('sp-use-web-player');
      if(btn){ btn.classList.add('d-none'); }
      return;
    }
    if((state.product||'').toLowerCase() !== 'premium'){
      // 非 Premium 提示一次
      const n = $('#sp-notice');
  if(n && !n.dataset.premiumWarned){ n.dataset.premiumWarned='1'; n.style.display='block'; n.textContent='需要 Spotify Premium 才能使用即時播放器'; try{ spToast('需要 Spotify Premium 才能使用即時播放器', 'warning'); }catch(_e){} }
      return;
    }
    if(window.Spotify && window.Spotify.Player){ return initWebPlayback(); }
    // 動態載入 SDK
    if(document.getElementById('sp-sdk-script')) return; // 正在載入
    const s = document.createElement('script');
    s.id = 'sp-sdk-script'; s.src = 'https://sdk.scdn.co/spotify-player.js'; s.defer = true; s.onload = ()=>{};
    document.head.appendChild(s);
    window.onSpotifyWebPlaybackSDKReady = ()=>{ initWebPlayback(); };
  }
  async function getSDKToken(){
    const now = Date.now();
    if(state.sdkTokenExp - now > 30_000 && state._sdkToken){ return state._sdkToken; }
    const r = await api('/spotify/token');
    if(!r.ok || !r.data || !r.data.access_token){ throw new Error('NO_TOKEN'); }
    state._sdkToken = r.data.access_token;
    try{ state.sdkTokenExp = Date.parse(r.data.expires_at||'') || (now + 50*60*1000); }catch{ state.sdkTokenExp = now + 50*60*1000; }
    return state._sdkToken;
  }
  function sdkToPlayerState(s){
    // 轉換 SDK 狀態成我們的 renderPlayer 需要的結構
    if(!s) return null;
    const cur = s.track_window && s.track_window.current_track;
    if(!cur) return null;
    return {
      is_playing: !s.paused,
      progress_ms: Math.max(0, s.position||0),
      item: {
        id: cur.id,
        name: cur.name,
        duration_ms: s.duration || cur.duration_ms || 0,
        artists: (cur.artists||[]).map(a=>({name:a.name, id:a.id})),
        album: { name: cur.album && cur.album.name, images: (cur.album && cur.album.images) || [] }
      },
      device: state.sdkDeviceId ? { id: state.sdkDeviceId, name: 'Web 播放器' } : undefined
    };
  }
  async function initWebPlayback(){
    if(state.sdk) return; // 已初始化
    try{
      const token = await getSDKToken();
      const player = new window.Spotify.Player({
        name: '咖啡廳面板播放器',
        volume: 0.8,
        getOAuthToken: async cb => { try{ const t = await getSDKToken(); cb(t); }catch{ /* keep last */ } }
      });
  // 提供給迷你播放器的 SDK 音量控制入口
  window.SpotifySDK = window.SpotifySDK || {};
  window.SpotifySDK.setVolume = (v)=> player.setVolume(Math.max(0, Math.min(1, v)));
  window.SpotifySDK.getVolume = ()=> player.getVolume();
  // 提供快速 seek（供展開播放器拖曳放開時優先使用）
  window.SpotifySDK.seek = (posMs)=> player.seek(Math.max(0, posMs|0));
  // 暴露當前 SDK 裝置 ID，供其他模組（迷你播放器）在 /player/play 時帶上
  window.SpotifySDK.deviceId = null;
      state.sdk = player;
      // 事件：ready / not_ready
      player.addListener('ready', async ({ device_id }) => {
        state.sdkConnected = true; state.sdkDeviceId = device_id; adjustPolling();
        try{ window.SpotifySDK.deviceId = device_id; }catch(_e){}
        showNotice('已連線至 Web 播放器'); try{ spToast('已連線至 Web 播放器', 'success', 1800); }catch(_e){}
        // 若有保存的音量偏好，初始化 SDK 音量與 UI
        try{
          const pref = await api('/spotify/prefs/volume');
          const v = (pref && pref.ok && typeof pref.data?.volume_percent==='number')? pref.data.volume_percent : null;
          if(typeof v==='number'){
            try{ player.setVolume(Math.max(0, Math.min(1, v/100))); }catch(_e){}
            const slider = document.getElementById('sp-volume');
            if(slider){ slider.value = String(v); const lab=$('#sp-volume-val'); if(lab) lab.textContent=String(v); }
            try{
              const xp = document.getElementById('xp-volume');
              if(xp){ xp.value = String(v); const xpl=$('#xp-volume-val'); if(xpl) xpl.textContent = String(v)+'%'; }
            }catch(_e){}
          }
        }catch(_e){}
        // 自動切換到此裝置（避免無事件）
        doPost('/spotify/player/transfer', { device_id, play: true }).then(()=> setTimeout(loadPlayer, 800));
      });
      player.addListener('not_ready', ({ device_id }) => {
        if(state.sdkDeviceId === device_id){ state.sdkConnected = false; state.sdkDeviceId=null; adjustPolling(); }
        try{ if(window.SpotifySDK.deviceId === device_id){ window.SpotifySDK.deviceId = null; } }catch(_e){}
        showNotice('Web 播放器離線，恢復輪詢模式'); try{ spToast('Web 播放器離線', 'warning'); }catch(_e){}
      });
      // 事件：狀態改變（更即時）
      player.addListener('player_state_changed', sdkState => {
        if(!sdkState) return;
        const mapped = sdkToPlayerState(sdkState);
  if(mapped){ state.lastPlayer = mapped; state.lastProgressTs = Date.now(); updatePlayerLive(); }
      });
      // 錯誤處理（可選）
      player.addListener('initialization_error', ({ message }) => { console.warn('[SpotifySDK] init error', message); });
      player.addListener('authentication_error', ({ message }) => { console.warn('[SpotifySDK] auth error', message); showNotice('Spotify 驗證失效，請重新授權'); const b=$('#sp-reauth-btn'); if(b) b.classList.remove('d-none'); });
      player.addListener('account_error', ({ message }) => { console.warn('[SpotifySDK] account error', message); showNotice('需要 Spotify Premium 帳戶才能播放'); });
      player.addListener('playback_error', ({ message }) => { console.warn('[SpotifySDK] playback error', message); });
      await player.connect();
    }catch(e){ console.warn('[SpotifySDK] setup failed', e); }
  }
  // 在連結狀態就緒時嘗試初始化 SDK
  function maybeStartSDK(){
    if(state.linked && state.isOwner && !state.isViewOnly){ ensureWebPlayback(); }
  }
  function attachEvents(){
    $('#sp-link-btn')?.addEventListener('click', ()=>{ window.location.href='/spotify/oauth/start'; });
    $('#sp-reauth-btn')?.addEventListener('click', ()=>{ window.location.href='/spotify/oauth/start?force=1'; });
  // 解除連結按鈕已移除
    $('#sp-refresh-all')?.addEventListener('click', refreshAll);
    // Reset panel order to default
    $('#sp-reset-order')?.addEventListener('click', ()=>{
      try{
        // Remove saved order keys for both owner/viewer modes for this target
        const who = state.targetUser || 'me';
        ['owner','viewer'].forEach(mode=>{
          const key = `spotify.panel.order.v2:${who}:${mode}`;
          localStorage.removeItem(key);
        });
        // Also clear server-side owner prefs if applicable
        if(state.isOwner && !state.isViewOnly){
          try{ fetch('/spotify/panel/order', {method:'POST', headers:{'Content-Type':'application/json'}, credentials:'same-origin', body: JSON.stringify({ order: [], mode:'owner' })}); }catch(_e){}
        }
        // Full reload to restore template order and re-init drag
        window.location.reload();
      }catch(_e){}
    });
    $('#sp-open-web')?.addEventListener('click', ()=>{ window.open('https://open.spotify.com/', '_blank', 'noopener'); });
    // iOS 裝置：隱藏「使用本機 Web 播放器」按鈕並顯示限制提示
    try{
      if(isIOSDevice()){
        const btn = document.getElementById('sp-use-web-player');
        if(btn){ btn.classList.add('d-none'); }
        const n = $('#sp-notice');
        if(n){ n.style.display='block'; n.textContent='iOS 上無法於此頁直接出聲，本頁可控制 Spotify App 或其他裝置的播放。'; }
      }
    }catch(_e){}
    $('#sp-volume')?.addEventListener('input', (e)=>{ $('#sp-volume-val').textContent=e.target.value; });
    let _volDebounce = null;
    $('#sp-volume')?.addEventListener('change', async (e)=>{
      // 僅擁有者且非唯讀時才送出音量調整，避免 400 噪音
      if(!(state.isOwner && !state.isViewOnly)) return;
      const val = Math.max(0, Math.min(100, parseInt(e.target.value, 10) || 0));
      // 先保存偏好（即使沒有作用中裝置）
      try{ await doPost('/spotify/prefs/volume', { volume_percent: val }); }catch(_e){}
      // 優先嘗試 SDK 音量
      try{ if(window.SpotifySDK && typeof window.SpotifySDK.setVolume==='function'){ window.SpotifySDK.setVolume(val/100); } }catch(_e){}
      if(_volDebounce) clearTimeout(_volDebounce);
      _volDebounce = setTimeout(async ()=>{
        const r = await doPost('/spotify/player/volume', { volume_percent: val });
        if(!r.ok && r.hint){ try{ console.warn('[Spotify] volume change rejected:', r.hint); spToast(r.hint, 'warning', 2200); }catch(_){} }
      }, 150);
      loadPlayer();
    });
    $('#sp-btn-play')?.addEventListener('click', async ()=>{
      // 若目前沒有 player 狀態，嘗試用最近播放第一首啟動
      let body = {};
      if(!state.lastPlayer || !state.lastPlayer.item){
        const first = state.recent?.[0]?.track;
        if(first?.uri){
          body = { uris:[first.uri] };
        }
      }
      const resp = await doPost('/spotify/player/play', body);
      if(resp && resp.error){
        if(resp.error==='NO_ACTIVE_DEVICE'){
          if(await autoTransferIfPossible()){
            setTimeout(()=>loadPlayer(), 1200);
            return; // 等待裝置切換
          }
        }
        const msg = resp.hint || '播放失敗：可能沒有啟用的 Spotify 裝置，或需要先在官方客戶端播放任意歌曲再重試。';
        alert(msg);
      }
      loadPlayer();
    });
    $('#sp-btn-pause')?.addEventListener('click', async ()=>{ await doPost('/spotify/player/pause',{}); loadPlayer(); });
    $('#sp-btn-next')?.addEventListener('click', async ()=>{ await doPost('/spotify/player/next'); loadPlayer(); });
    $('#sp-btn-prev')?.addEventListener('click', async ()=>{ await doPost('/spotify/player/previous'); loadPlayer(); });
    $('#sp-party-refresh')?.addEventListener('click', loadParty);
    $('#sp-lyrics-reload')?.addEventListener('click', ()=>{
      if(state.lastPlayer?.item){
        fetchLyricsFor(state.lastPlayer.item).then(renderLyrics);
      }
    });
    // 回到目前播放一句（即使暫停也捲動一次）
    $('#sp-lyrics-jumpnow')?.addEventListener('click', ()=>{
      state._forceLyricsScrollOnce = true;
      const p = state.lastPlayer?.progress_ms||0; state.lyricsUserScrollUntil = 0; highlightLyrics(p);
    });
    // 顯示/隱藏時間戳
    $('#sp-lyrics-ts')?.addEventListener('click', ()=>{
      const host = document.getElementById('sp-lyrics'); if(!host) return; host.classList.toggle('show-ts');
    });
    // 字體大小調整
    (function(){
      const key='spotify.panel.lyricsFont';
      const host = document.getElementById('sp-lyrics'); if(!host) return;
      const root = host;
      try{
        const saved = parseFloat(localStorage.getItem(key)||'');
        if(!Number.isNaN(saved) && saved>0.7 && saved<2.5){ root.style.setProperty('--lyrics-font', saved+'rem'); }
      }catch(_e){}
      function setFont(f){ root.style.setProperty('--lyrics-font', f.toFixed(2)+'rem'); try{ localStorage.setItem(key, String(f)); }catch(_e){} }
      function getFont(){ const v = parseFloat(getComputedStyle(root).getPropertyValue('--lyrics-font')||'1'); return Number.isFinite(v)? v:1; }
      document.getElementById('sp-lyrics-font-inc')?.addEventListener('click', ()=>{ const f=Math.min(2.2, getFont()+0.1); setFont(f); });
      document.getElementById('sp-lyrics-font-dec')?.addEventListener('click', ()=>{ const f=Math.max(0.8, getFont()-0.1); setFont(f); });
    })();
    // 歌詞自動捲動開關
    try{
      const key = 'spotify.panel.lyricsAutoScroll';
      const saved = localStorage.getItem(key);
      state.lyricsAutoScroll = saved === '1';
      const btn = document.getElementById('sp-lyrics-autoscroll');
      const syncBtn = ()=>{
        if(!btn) return;
        btn.setAttribute('aria-pressed', state.lyricsAutoScroll? 'true':'false');
        btn.classList.toggle('active', !!state.lyricsAutoScroll);
        // 顏色提示（若使用 Bootstrap 樣式）
        btn.classList.toggle('btn-success', !!state.lyricsAutoScroll);
        btn.classList.toggle('btn-outline-secondary', !state.lyricsAutoScroll);
      };
      syncBtn();
      btn?.addEventListener('click', ()=>{
        state.lyricsAutoScroll = !state.lyricsAutoScroll;
        try{ localStorage.setItem(key, state.lyricsAutoScroll? '1':'0'); }catch(_e){}
        syncBtn();
        
        // When enabling auto-scroll, immediately center the current lyric
        if (state.lyricsAutoScroll) {
          const host = $('#sp-lyrics');
          if (host) {
            const activeEl = host.querySelector('.lyric-line.active');
            if (activeEl) {
              // Force scroll once to center current lyric
              state._forceLyricsScrollOnce = true;
              const items = host.querySelectorAll('.lyric-line');
              const currentIdx = Array.from(items).indexOf(activeEl);
              handleLyricAutoScroll(host, items, currentIdx, -1);
            }
          }
        }
      });
    }catch(_e){}
    // 一鍵切換到 Web 播放器（若 SDK 已就緒則 transfer）
    $('#sp-use-web-player')?.addEventListener('click', async ()=>{
      try{
        await ensureWebPlayback();
        // 等待 SDK ready
        let tries=0;
        const waitReady=()=> new Promise(res=>{
          const t = setInterval(()=>{
            if(state.sdkConnected && state.sdkDeviceId){ clearInterval(t); res(true); }
            else if(++tries>25){ clearInterval(t); res(false); }
          }, 200);
        });
        const ok = await waitReady();
        if(ok){ await doPost('/spotify/player/transfer', { device_id: state.sdkDeviceId, play: true }); setTimeout(loadPlayer, 600); }
        else { alert('Web 播放器尚未就緒，請稍後重試'); }
      }catch(e){ alert('切換到 Web 播放器失敗'); }
    });
    $('#sp-queue-add')?.addEventListener('click', async ()=>{
      const input = $('#sp-queue-input');
      if(!input) return;
      const raw = input.value.trim();
      if(!raw){ alert('請輸入 URI 或網址'); return; }
      // 支援網址轉 URI（僅簡單處理 track/album/playlist）
      let uri = raw;
      try{
        if(/^https?:\/\//i.test(raw)){
          const u = new URL(raw);
          const seg = u.pathname.split('/').filter(Boolean);
          const type = seg[0]; const id = seg[1];
          if(type && id){ uri = `spotify:${type}:${id}`; }
        }
      }catch{}
  const resp = await addToQueueWithGuards(uri);
      if(resp && resp.error){ alert(resp.hint || ('加入失敗：'+resp.error)); }
      input.value='';
      loadQueue();
    });
    $$('.reload-btn').forEach(b=> b.addEventListener('click', ()=>{
      const t = b.getAttribute('data-target');
      switch(t){
        case 'profile': loadProfile(); break;
        case 'player-state': loadPlayer(); break;
        case 'devices': loadDevices(); break;
        case 'queue': loadQueue(); break;
        case 'recent': loadRecent(); break;
        case 'playlists': loadPlaylists(); break;
        case 'tracks': loadTracks(); break;
      }
    }));
    // 行動版快速導覽（頂部 tabs）
    try{
      const scrollWithOffset = (el)=>{
        if(!el) return;
        const rootStyle = getComputedStyle(document.documentElement);
        const navH = parseInt(rootStyle.getPropertyValue('--actual-nav-height')) || 66;
        const tabs = document.querySelector('.sp-mobile-tabs');
        const tabsH = tabs ? Math.ceil(tabs.getBoundingClientRect().height) : 0;
        const offset = Math.max(0, navH + tabsH + 8);
        const top = Math.floor(el.getBoundingClientRect().top + window.pageYOffset - offset);
        window.scrollTo({ top, behavior: 'smooth' });
      };
      document.querySelectorAll('.sp-mobile-tabs .sp-nav-btn').forEach(btn=>{
        btn.addEventListener('click', ()=>{
          const sel = btn.getAttribute('data-target');
          const sec = sel ? document.querySelector(sel) : null;
          if(sec){
            document.querySelectorAll('.sp-mobile-tabs .sp-nav-btn').forEach(x=> x.classList.remove('active'));
            btn.classList.add('active');
            scrollWithOffset(sec);
          }
        });
      });

      // Scroll spy: auto-highlight current section in view on mobile/tablet
      const setupScrollSpy = ()=>{
        const tabsNav = document.querySelector('.sp-mobile-tabs');
        if(!tabsNav) return;
        const mq = window.matchMedia('(max-width: 1199.98px)');
        if(!mq.matches) return; // only when mobile tabs are used
        const sections = Array.from(document.querySelectorAll('.sp-layout .sp-panel.sp-section[id]'));
        if(!sections.length) return;
        const rootStyle = getComputedStyle(document.documentElement);
        const navH = parseInt(rootStyle.getPropertyValue('--actual-nav-height')) || 66;
        const tabsH = Math.ceil(tabsNav.getBoundingClientRect().height) || 0;
        const topOffset = Math.max(0, navH + tabsH + 8);
        // Observer biased to mark a section active when its top crosses below sticky bars
        const io = new IntersectionObserver((entries)=>{
          entries.forEach(entry=>{
            if(!entry.isIntersecting) return;
            const id = entry.target.id;
            if(!id) return;
            const btn = document.querySelector(`.sp-mobile-tabs .sp-nav-btn[data-target="#${CSS.escape(id)}"]`);
            if(!btn) return;
            document.querySelectorAll('.sp-mobile-tabs .sp-nav-btn').forEach(x=> x.classList.remove('active'));
            btn.classList.add('active');
          });
        }, {
          // Top margin subtracts the fixed nav + tabs height; bottom margin keeps sensitivity generous
          root: null,
          rootMargin: `-${topOffset}px 0px -60% 0px`,
          threshold: [0, 0.25, 0.5]
        });
        sections.forEach(sec=> io.observe(sec));
        // Keep reference to disconnect on resize changes
        window._spScrollSpy = io;
      };
      setupScrollSpy();
      window.addEventListener('resize', (()=>{
        let t; return ()=>{ clearTimeout(t); t = setTimeout(()=>{
          try{ window._spScrollSpy && window._spScrollSpy.disconnect(); }catch(_){}
          setupScrollSpy();
        }, 200); };
      })());
    }catch(_e){}
    // 權限檢查（僅擁有者模式）
    if(state.isOwner && !state.targetUser){
      setTimeout(checkScopes, 800);
    }

    // 分享連結複製：永遠產生帶有 ?user=<owner> 的完整 URL（避免未帶 user 造成 401）
    $('#sp-copy-share')?.addEventListener('click', async ()=>{
      try{
        const root = document.querySelector('.spotify-root');
        const owner = (root?.getAttribute('data-target-user') || state.targetUser || '').trim();
        if(!owner){
          alert('找不到分享使用者帳號，請先登入後再試');
          return;
        }
        const share = new URL('/spotify/panel', location.origin);
        share.searchParams.set('user', owner);
        const url = share.toString();
        try{
          await navigator.clipboard.writeText(url);
        }catch(_clipErr){
          // 回退：顯示可複製的對話框
          window.prompt('複製此分享連結：', url);
        }
        const btn = $('#sp-copy-share');
        if(btn){ btn.classList.add('btn-success'); btn.classList.remove('btn-outline-secondary'); setTimeout(()=>{ btn.classList.remove('btn-success'); btn.classList.add('btn-outline-secondary'); }, 1200); }
      }catch(e){ alert('無法複製分享連結'); }
    });

    // 搜尋
    const input = $('#sp-search-input');
    if(input){
      let timer=null; const onInput=()=>{
        if(timer) clearTimeout(timer); timer=setTimeout(()=> doSearch(), 300);
      };
      input.addEventListener('input', onInput);
      input.addEventListener('keydown', (e)=>{ if(e.key==='Enter'){ e.preventDefault(); doSearch(); }});
    }
    // 搜尋類型切換（track/artist/album）
    ['#sp-type-track', '#sp-type-artist', '#sp-type-album'].forEach(sel=>{
      const cb = document.querySelector(sel);
      if(cb){
        cb.addEventListener('change', ()=>{
          // 立即觸發搜尋（doSearch 會自動重置 offset 並合併）
          doSearch();
        });
      }
    });
  // 在部分延遲載入情境，確保函式存在再綁定，避免 ReferenceError
  document.addEventListener('visibilitychange', ()=>{ try{ typeof adjustPolling==='function' && adjustPolling(); }catch(_e){} });

    // iOS PWA 背景控制按鈕：僅在 iOS PWA 顯示
    try{
      const btn = document.getElementById('sp-ios-bgctl');
      if(btn){
        const ua = navigator.userAgent || '';
        const isIOS = /iPad|iPhone|iPod/.test(ua) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
        const isStandalone = window.matchMedia('(display-mode: standalone)').matches || window.navigator.standalone === true;
        if(isIOS && isStandalone){
          btn.classList.remove('d-none');
          btn.addEventListener('click', async ()=>{
            registerMediaSessionHandlers();
            await ensureKeepAliveAudio();
            if(state.lastPlayer){ try{ updateMediaSessionFromState(state.lastPlayer); }catch(_e){}};
            btn.classList.add('disabled');
          });
        }
      }
    }catch(_e){}
  }

  // 🔍 Enhanced Search System with Debouncing and Caching
  let searchController = null;
  const searchState = {
    lastQuery: '',
  lastTypes: '',
    isSearching: false,
  // 累積結果（合併多頁）
  results: null,
  offset: 0,
  limit: 10,
  paging: null
  };

  function buildTypes(){
    const types = [];
    if($('#sp-type-track')?.checked) types.push('track');
    if($('#sp-type-artist')?.checked) types.push('artist');
    if($('#sp-type-album')?.checked) types.push('album');
    return types.join(',') || 'track';
  }
  
  async function doSearch(force = false){
    const q = $('#sp-search-input')?.value?.trim();
    const box = $('#sp-search-results');
    if(!box) return;
    
    if(!q){ 
      box.innerHTML = '<div class="text-muted text-center py-3"><i class="fas fa-search me-2"></i>輸入關鍵字開始搜尋</div>'; 
      // 清空狀態
      searchState.lastQuery = '';
      searchState.lastTypes = '';
      searchState.results = null;
      searchState.offset = 0;
      searchState.paging = null;
      return; 
    }
    
    // 目前搜尋類型
    const typesNow = buildTypes();
    // 若查詢字或類型不同，重置分頁/累積結果
    if (q !== searchState.lastQuery || typesNow !== searchState.lastTypes) {
      searchState.offset = 0;
      searchState.results = null;
      searchState.paging = null;
      // 不把 force 設為 true，讓快取優先
    }
    
    // Check if query hasn't changed and we have cached results
    const cacheKey = `search:${q}:${typesNow}:offset=${searchState.offset}:limit=${searchState.limit}`;
    if (!force && q === searchState.lastQuery && searchState.results) {
      renderSearch(searchState.results);
      return;
    }
    
    // Check cache first
    const cached = cache.get(cacheKey);
    if (cached && !force) {
      // 若為第一頁或尚未有累積結果，直接採用
      if (searchState.offset === 0 || !searchState.results) {
        searchState.results = cached;
      } else {
        // 進行合併
        searchState.results = mergeSearchResults(searchState.results, cached);
      }
      searchState.lastQuery = q;
      searchState.lastTypes = typesNow;
      // 使用新的 paging（採最新頁）
      searchState.paging = cached.paging || null;
      renderSearch(searchState.results);
      return;
    }
    
    // Cancel previous search request
    if (searchController) {
      searchController.abort();
    }
    
    searchController = new AbortController();
    searchState.isSearching = true;
    
    // Show enhanced loading state
    box.innerHTML = `
      <div class="loading-skeleton search-loading">
        <div class="d-flex align-items-center justify-content-center py-3">
          <div class="spinner-border spinner-border-sm text-success me-2" role="status"></div>
          <span class="text-muted">搜尋中...</span>
        </div>
      </div>`;
    
    try {
      const uq = buildUserQuery(); 
      const sep = uq? '&' : '?';
      const url = `/spotify/search${uq}${sep}q=${encodeURIComponent(q)}&types=${encodeURIComponent(typesNow)}&limit=${searchState.limit}&offset=${searchState.offset}`;
  const response = await fetch(url, {
        signal: searchController.signal,
        headers: {'Accept': 'application/json'}, 
        credentials: 'same-origin', 
        cache: 'no-store'
      });
      
      const data = await response.json();
      
      if (response.ok && data) {
        // Cache successful results
        cache.set(cacheKey, data);
        // 合併或覆蓋
        if (searchState.offset === 0 || !searchState.results) {
          searchState.results = data;
        } else {
          searchState.results = mergeSearchResults(searchState.results, data);
        }
        searchState.lastQuery = q;
        searchState.lastTypes = typesNow;
        searchState.paging = data.paging || null;
        renderSearch(searchState.results);
      } else {
        box.innerHTML = `<div class="text-danger text-center py-3"><i class="fas fa-exclamation-triangle me-2"></i>搜尋失敗，請重試</div>`;
      }
      
    } catch (error) {
      if (error.name !== 'AbortError') {
        box.innerHTML = `<div class="text-warning text-center py-3"><i class="fas fa-wifi me-2"></i>網路錯誤，請檢查連線</div>`;
      }
    } finally {
      searchState.isSearching = false;
      searchController = null;
    }
  }
  function renderSearch(d){
    const box = $('#sp-search-results'); if(!box) return;
  // 僅在擁有者且非唯讀時顯示可操作按鈕
  const owner = state.isOwner && !state.isViewOnly;
    const parts = [];
    if(d.results?.tracks?.items?.length){
      parts.push('<div class="text-muted small mb-1">曲目</div>');
      parts.push(d.results.tracks.items.map(t=>{
        const img = t.album?.images?.[2]?.url || t.album?.images?.[1]?.url || t.album?.images?.[0]?.url || '';
        const artists = (t.artists||[]).map(a=>a.name).join(', ');
        const btns = owner? `
          <div class="btn-group btn-group-sm">
            <button class="btn btn-success" data-act="addq" data-uri="${t.uri}" title="加入佇列"><i class="fas fa-plus"></i></button>
            <button class="btn btn-primary" data-act="playnow" data-uri="${t.uri}" title="立即在此網頁播放"><i class="fas fa-play"></i></button>
          </div>` : '';
        return `<div class="search-item d-flex align-items-center gap-2">
          <img src="${img}" class="cover" alt="">
          <div class="flex-grow-1">
            <div class="fw-semibold">${t.name}</div>
            <div class="text-muted small">${artists}</div>
          </div>
          ${btns}
        </div>`;
      }).join(''));
    }
    if(d.results?.artists?.items?.length){
      parts.push('<div class="text-muted small mt-2 mb-1">藝人</div>');
      parts.push(d.results.artists.items.map(a=>{
        const img = a.images?.[2]?.url || a.images?.[1]?.url || a.images?.[0]?.url || '';
        return `<div class="search-item d-flex align-items-center gap-2">
          <img src="${img}" class="cover" alt="">
          <div class="flex-grow-1">
            <div class="fw-semibold">${a.name}</div>
            <div class="text-muted small">藝人</div>
          </div>
        </div>`;
      }).join(''));
    }
    if(d.results?.albums?.items?.length){
      parts.push('<div class="text-muted small mt-2 mb-1">專輯</div>');
      parts.push(d.results.albums.items.map(a=>{
        const img = a.images?.[2]?.url || a.images?.[1]?.url || a.images?.[0]?.url || '';
        return `<div class="search-item d-flex align-items-center gap-2">
          <img src="${img}" class="cover" alt="">
          <div class="flex-grow-1">
            <div class="fw-semibold">${a.name}</div>
            <div class="text-muted small">${(a.artists||[]).map(x=>x.name).join(', ')}</div>
          </div>
        </div>`;
      }).join(''));
    }
  // 加入「載入更多」按鈕（若任一分段有 next_offset）
  const hasNext = !!(d.paging && (d.paging.tracks?.next_offset != null || d.paging.artists?.next_offset != null || d.paging.albums?.next_offset != null));
  const html = parts.join('') || '<div class="empty">沒有結果</div>';
  box.innerHTML = html + (hasNext ? '<div class="d-grid mt-2"><button id="sp-search-more" class="btn btn-sm btn-outline-light"><i class="fas fa-ellipsis-h"></i> 載入更多</button></div>' : '');
    if(owner){
      box.querySelectorAll('[data-act="addq"]').forEach(btn=>{
        btn.addEventListener('click', async ()=>{
          const uri = btn.getAttribute('data-uri');
          const j = await addToQueueWithGuards(uri);
          if(j && j.error){ alert(j.hint || '加入佇列失敗'); }
          loadQueue();
        });
      });
      // 立即播放（優先使用 SDK 裝置）
      box.querySelectorAll('[data-act="playnow"]').forEach(btn=>{
        btn.addEventListener('click', async ()=>{
          const uri = btn.getAttribute('data-uri');
          try{
            await ensureWebPlayback();
            // 等 SDK ready
            let tries=0;
            const waitReady=()=> new Promise(res=>{
              const t = setInterval(()=>{
                if(state.sdkConnected && state.sdkDeviceId){ clearInterval(t); res(true); }
                else if(++tries>25){ clearInterval(t); res(false); }
              }, 200);
            });
            const ok = await waitReady();
            const body = { uris:[uri] };
            if(ok && state.sdkDeviceId){
              await doPost(`/spotify/player/play?device_id=${encodeURIComponent(state.sdkDeviceId)}`, body);
            } else {
              // 後備：讓 Spotify 自行選擇作用中裝置
              await doPost('/spotify/player/play', body);
            }
            setTimeout(()=>{ loadPlayer(); loadQueue(); }, 800);
          }catch(e){ alert('播放失敗，請確認已連結 Spotify 並擁有 Premium 帳戶'); }
        });
      });
    }
    // 綁定載入更多
    const more = document.getElementById('sp-search-more');
    if(more){
      more.addEventListener('click', async ()=>{
        // 採用 tracks 的 next_offset 為主（Spotify 各類型可不同 offset，這裡簡化為取最大者）
        const nextOffsets = [d.paging?.tracks?.next_offset, d.paging?.artists?.next_offset, d.paging?.albums?.next_offset]
          .filter(v=> typeof v === 'number');
        const next = nextOffsets.length? Math.max(...nextOffsets) : null;
        if(next==null){ return; }
        searchState.offset = next;
        await doSearch(true);
        // 捲動到按鈕位置以維持連續性
        try{ more.scrollIntoView({behavior:'smooth', block:'center'}); }catch(_e){}
      });
    }
  }

  // 合併多頁搜尋結果並去重
  function mergeSearchResults(prev, next){
    if(!prev || !next) return next || prev;
    const out = JSON.parse(JSON.stringify(prev));
    function mergeSection(sectionKey, idGetter){
      const prevSec = (out.results?.[sectionKey]) || {};
      const nextSec = (next.results?.[sectionKey]) || {};
      const prevItems = Array.isArray(prevSec.items) ? prevSec.items.slice() : [];
      const nextItems = Array.isArray(nextSec.items) ? nextSec.items : [];
      const seen = new Set(prevItems.map(idGetter).filter(Boolean));
      for(const it of nextItems){
        const k = idGetter(it);
        if(k && !seen.has(k)){
          prevItems.push(it);
          seen.add(k);
        }
      }
      // 寫回 items 與 total（若有提供，沿用 next 的 total；否則保留）
      if(!out.results) out.results = {};
      out.results[sectionKey] = Object.assign({}, prevSec, {
        items: prevItems,
        total: (typeof nextSec.total === 'number') ? nextSec.total : prevSec.total,
        limit: (typeof nextSec.limit === 'number') ? nextSec.limit : prevSec.limit,
        next: nextSec.next || null
      });
    }
    // 依 Spotify 結構合併三段
    mergeSection('tracks', (t)=> (t && (t.id || t.uri || t.album?.id || t.name)) || '');
    mergeSection('artists', (a)=> (a && a.id) || '');
    mergeSection('albums', (a)=> (a && a.id) || '');
    // 更新 paging 為最新（使用 next 的，因為 next_offset 指向後續頁）
    out.paging = next.paging || out.paging || null;
    return out;
  }

  // 初始化：若腳本於頁面底部載入，DOMContentLoaded 可能已觸發，需要立即執行
  function init(){
    // 從模板 data 屬性讀取目標使用者與擁有者
    const container = document.querySelector('.spotify-root');
  if(container){
      state.targetUser = container.getAttribute('data-target-user')||'';
      state.isOwner = container.getAttribute('data-is-owner')==='1';
      // 擁有者才顯示分享按鈕
      if(state.isOwner){
    const shareBtn = $('#sp-copy-share'); if(shareBtn) shareBtn.classList.remove('d-none');
    const resetBtn = $('#sp-reset-order'); if(resetBtn) resetBtn.classList.remove('d-none');
      }
    }
    
    // 🚀 Initialize all enhancement systems
    try {
      imageOptimizer.init();
      queueManager.init();
      keyboardManager.init();
      
      // Show keyboard shortcuts help on first visit
      if (!localStorage.getItem('spotify-shortcuts-shown')) {
        showKeyboardShortcutsHelp();
        localStorage.setItem('spotify-shortcuts-shown', '1');
      }
      
    } catch (e) {
      console.warn('Some enhancements failed to initialize:', e);
    }
    
  attachEvents();
  // 啟用桌面卡片拖拽排序
  try{ panelDragManager.init(); }catch(_e){}
    // Pre-show skeletons to reduce FCP while fetching
    try{
      loadingStates.show(document.getElementById('sp-player'), 'player');
      loadingStates.show(document.getElementById('sp-recent'), 'track');
      loadingStates.show(document.getElementById('sp-playlists'), 'playlist');
      loadingStates.show(document.getElementById('sp-tracks'), 'track');
    }catch(_e){}
    loadStatus();
    // 可見性切換時管理 SSE 與輪詢
    document.addEventListener('visibilitychange', ()=>{
      try{
        if(document.visibilityState === 'visible'){
          maybeStartSSE();
          adjustPolling();
        }else{
          stopSSE();
          adjustPolling();
        }
      }catch(_e){}
    });
    // 若 base.status 較慢，延遲再嘗試一次（用於已登入&Premium的快速進入）
    setTimeout(()=>{ if(state.linked) maybeStartSDK(); }, 1500);

    // Consolidated simple responsive helpers (migrated from template)
    try{
      const addDeviceClasses = ()=>{
        const rootEl = document.querySelector('.spotify-root');
        if(!rootEl) return;
        const vw = window.innerWidth;
        rootEl.classList.remove('vw-xs','vw-sm','vw-md','vw-lg','vw-xl');
        if(vw < 768) rootEl.classList.add('vw-sm');
        else if(vw < 1024) rootEl.classList.add('vw-md');
        else if(vw < 1440) rootEl.classList.add('vw-lg');
        else rootEl.classList.add('vw-xl');
        if(vw < 768){ const tabs = document.querySelector('.sp-mobile-tabs'); if(tabs) tabs.style.display='block'; }
      };
      addDeviceClasses();
      let resizeTimer; window.addEventListener('resize', ()=>{ clearTimeout(resizeTimer); resizeTimer = setTimeout(addDeviceClasses, 250); });
    }catch(_e){}
    // Push state to mini-player shortly after init
  try{ setTimeout(()=>{ if(window.SpPushToMini) window.SpPushToMini(); }, 80); }catch(_e){}
  // 延遲啟用 SSE，避免與首次載入競爭
  setTimeout(()=>{ try{ maybeStartSSE(); }catch(_e){} }, 600);
  }
  
  // 🎯 Show keyboard shortcuts help
  function showKeyboardShortcutsHelp() {
    const helpModal = document.createElement('div');
    helpModal.className = 'modal fade';
    helpModal.innerHTML = `
      <div class="modal-dialog">
        <div class="modal-content bg-dark text-light">
          <div class="modal-header border-secondary">
            <h5 class="modal-title"><i class="fas fa-keyboard me-2"></i>鍵盤快捷鍵</h5>
            <button type="button" class="btn-close btn-close-white" data-bs-dismiss="modal"></button>
          </div>
          <div class="modal-body">
            <div class="row g-3">
              <div class="col-6">
                <kbd>Ctrl</kbd> + <kbd>Space</kbd> 播放/暫停<br>
                <kbd>Ctrl</kbd> + <kbd>←</kbd> 上一首<br>
                <kbd>Ctrl</kbd> + <kbd>→</kbd> 下一首<br>
                <kbd>Ctrl</kbd> + <kbd>↑</kbd> 音量加<br>
              </div>
              <div class="col-6">
                <kbd>Ctrl</kbd> + <kbd>↓</kbd> 音量減<br>
                <kbd>Ctrl</kbd> + <kbd>M</kbd> 靜音<br>
                <kbd>Ctrl</kbd> + <kbd>S</kbd> 搜尋<br>
                <kbd>Ctrl</kbd> + <kbd>R</kbd> 重新整理<br>
              </div>
            </div>
          </div>
        </div>
      </div>`;
    
    document.body.appendChild(helpModal);
    const bsModal = new bootstrap.Modal(helpModal);
    bsModal.show();
    
    helpModal.addEventListener('hidden.bs.modal', () => {
      document.body.removeChild(helpModal);
    });
  }
  // ---------------- Tabs (mobile) ----------------
  function initTabs(){
  // 移除 tab 機制：直接顯示全部 section
  $$('.sp-section').forEach(sec=> sec.classList.add('active'));
  }
  const _oldInit = init;
  function initWrapper(){ _oldInit(); initTabs(); }
  if(document.readyState === 'loading'){
    document.addEventListener('DOMContentLoaded', initWrapper);
  } else {
    initWrapper();
  }

  // ======== 動態歌詞、favicon、標題 ========
  function updateFaviconAndTitle(imgUrl, track){
    try{
      // favicon
      let link = document.querySelector("link[rel='icon']") || document.querySelector("link[rel='shortcut icon']");
      if(!link){
        link = document.createElement('link');
        link.rel='icon';
        document.head.appendChild(link);
      }
      if(imgUrl){ link.href = imgUrl; }
      // title
      const baseTitle = 'Spotify 控制台';
      const name = track?.name; const artists = (track?.artists||[]).map(a=>a.name).join(', ');
      if(name){ document.title = `${name} - ${artists} | ${baseTitle}`; }
    }catch(_e){}
  }

  // 歌詞狀態
  state.lyrics = { lines:[], fetchedFor:'' };
  // 目前歌詞請求的中止控制器（用於切歌時取消舊請求）
  state._lyricsAbort = null;
  function trackKey(track){
    if(!track) return '';
    const id = track.id || '';
    const name = track.name || '';
    const artist = (track.artists||[])[0]?.name || '';
    return id || (name + '|' + artist);
  }
  function renderLyricsLoading(){
    const host = $('#sp-lyrics'); if(!host) return;
  try{ host.setAttribute('aria-busy','true'); }catch(_e){}
  host.innerHTML = '<div class="text-muted">歌詞載入中...</div>';
  }
  // 簡易的本地持久化快取（localStorage），避免重複查詢；容量與 TTL 受限
  const P_LYRICS_NS = 'sp.lyrics.cache.v1';
  const P_LYRICS_TTL_MS = 2 * 24 * 60 * 60 * 1000; // 2 days
  const P_LYRICS_CAP = 20;
  function persistentLyricsLoad(){
    try{ const raw = localStorage.getItem(P_LYRICS_NS); if(!raw) return {m:{}, order:[]}; return JSON.parse(raw); }catch(_e){ return {m:{}, order:[]}; }
  }
  function persistentLyricsSave(db){
    try{ localStorage.setItem(P_LYRICS_NS, JSON.stringify(db)); }catch(_e){}
  }
  function persistentLyricsGet(key){
    try{
      const db = persistentLyricsLoad();
      const rec = db.m[key];
      if(!rec) return null;
      if(!rec.t || (Date.now() - rec.t) > P_LYRICS_TTL_MS){
        // expired, delete lazily
        delete db.m[key];
        db.order = db.order.filter(k=>k!==key);
        persistentLyricsSave(db);
        return null;
      }
      const lines = Array.isArray(rec.l) ? rec.l : [];
      return lines.length ? lines : null;
    }catch(_e){ return null; }
  }
  function persistentLyricsSet(key, lines){
    try{
      if(!Array.isArray(lines) || !lines.length) return;
      const db = persistentLyricsLoad();
      db.m[key] = { t: Date.now(), l: lines };
      // maintain recency order
      db.order = db.order.filter(k=>k!==key);
      db.order.unshift(key);
      while(db.order.length > P_LYRICS_CAP){
        const old = db.order.pop();
        if(old){ delete db.m[old]; }
      }
      persistentLyricsSave(db);
    }catch(_e){}
  }
  function scheduleLyricsLoad(track, progressMs, isPlaying){
    if(!track) return;
    const key = trackKey(track);
    
    // Clear any existing lyrics loading timeout
    if (state._lyricsTimeout) {
      clearTimeout(state._lyricsTimeout);
      state._lyricsTimeout = null;
    }
    
    // Track change detection with better key comparison
    if(state.lyrics.fetchedFor !== key){
      // Mark a new target and bump token for concurrency guard
      state._lyricsTargetKey = key;
      state._lyricsToken = (state._lyricsToken||0) + 1;
      const myToken = state._lyricsToken;
      // Cancel any inflight lyrics request for previous track
      try{ if(state._lyricsAbort){ state._lyricsAbort.abort(); } }catch(_e){}
      state._lyricsAbort = null;
      // Clear old lyrics immediately to prevent confusion (do not commit fetchedFor yet)
      state.lyrics = { lines:[], fetchedFor: '', _lastIdx: -1 };
      
      // 若快取已存在，立即套用，達成「即時切換」體感
      let appliedFromCache = false;
      try{
        if(state._lyricsCache && state._lyricsCache.has(key)){
          const cached = state._lyricsCache.get(key) || [];
          state.lyrics = { lines: cached, fetchedFor: key, _lastIdx: -1 };
          renderLyrics();
          const curP = typeof progressMs==='number'? progressMs : (state.lastPlayer?.progress_ms||0);
          highlightLyrics(curP);
          appliedFromCache = (cached && cached.length>0);
        }
        // second-level cache from localStorage if memory cache missed
        if(!appliedFromCache){
          const persisted = persistentLyricsGet(key);
          if(persisted && persisted.length){
            if(state._lyricsCache){ state._lyricsCache.set(key, persisted); }
            state.lyrics = { lines: persisted, fetchedFor: key, _lastIdx: -1 };
            renderLyrics();
            const curP = typeof progressMs==='number'? progressMs : (state.lastPlayer?.progress_ms||0);
            highlightLyrics(curP);
            appliedFromCache = true;
          }
        }
      }catch(_e){}

      // 僅在沒有快取可用時顯示載入占位，避免閃爍
      const host = $('#sp-lyrics');
      if (host && !appliedFromCache) {
        try{ host.setAttribute('aria-busy','true'); }catch(_e){}
        host.innerHTML = '<div class="text-muted lyrics-loading"><i class="fas fa-spinner fa-spin"></i> 正在載入歌詞...</div>';
      }

      // Push empty state to mini player（若沒有立即快取時）
      try {
        if (window.SpMiniPlayer && (!state.lyrics || !state.lyrics.lines || state.lyrics.fetchedFor!==key)) {
          window.SpMiniPlayer.updateLyrics({ lines: [], idx: -1, key: (state.lyrics?.fetchedFor||'') });
        }
      } catch(_e) {}
      
      // Fetch lyrics with slight delay to avoid rapid requests on track changes
      state._lyricsTimeout = setTimeout(() => {
        fetchLyricsFor(track, key, myToken).then((applied)=>{
          // If successfully applied for current track, render and highlight
          if(applied===true){ renderLyrics(); }
        }).catch(()=>{});
      }, 0);
      
      return; // Don't highlight until new lyrics are loaded
    }
    
    // Same track: update highlight with current progress
    const curProgress = typeof progressMs === 'number' ? progressMs : (state.lastPlayer?.progress_ms || 0);
    
    // Only highlight if we have lyrics for this track
    if (state.lyrics?.lines?.length > 0) {
      highlightLyrics(curProgress);
    }
  }
  async function fetchLyricsFor(track, expectedKey, expectedToken){
    try{
      const title = encodeURIComponent(track.name||'');
      const artist = encodeURIComponent((track.artists||[])[0]?.name||'');
      const album = encodeURIComponent(track.album?.name||'');
      
      // Show loading state only if we don't already have lyrics for this track to avoid flicker
      const host = $('#sp-lyrics');
      const shouldShowLoading = !(state.lyrics && state.lyrics.fetchedFor === expectedKey && (state.lyrics.lines||[]).length>0);
      if (host && shouldShowLoading) {
        try{ host.setAttribute('aria-busy','true'); }catch(_e){}
        host.innerHTML = '<div class="text-muted lyrics-loading"><i class="fas fa-spinner fa-spin"></i> 正在載入歌詞...</div>';
      }
      // Create an AbortController and keep reference to allow cancellation on next track
      const ac = new AbortController();
      state._lyricsAbort = ac;
      
      // Query strategy: run album-constrained and album-free in parallel, pick best synced > plain
      async function queryLrc(url){
        try{
          const r = await fetch(url, { headers:{'Accept':'application/json'}, signal: ac.signal });
          if(!r.ok) return null;
          const arr = await r.json();
          if(!Array.isArray(arr) || !arr.length) return null;
          // Prefer first match
          const it = arr[0]||{};
          return it.syncedLyrics || it.plainLyrics || '';
        }catch(e){ return null; }
      }
      const url1 = `https://lrclib.net/api/search?track_name=${title}&artist_name=${artist}&album_name=${album}`;
      const url2 = `https://lrclib.net/api/search?track_name=${title}&artist_name=${artist}`;
      const [l1, l2] = await Promise.all([ queryLrc(url1), queryLrc(url2) ]);
      let lrc = '';
      const pick = (cand)=> (cand && /\[(\d{1,2}:\d{2}\.\d{1,3})\]/.test(cand)) ? 2 : (cand ? 1 : 0);
      const s1 = pick(l1), s2 = pick(l2);
      if(s1>=s2){ lrc = l1 || l2 || ''; } else { lrc = l2 || l1 || ''; }
      
      const parsed = parseLRC(lrc);
      const trackKey_val = trackKey(track);
      // Concurrency guard: only apply if still the latest request for the same track
      if(expectedKey && expectedToken){
        if(state._lyricsTargetKey !== expectedKey || state._lyricsToken !== expectedToken){
          return false; // stale result, ignore
        }
      }
      state.lyrics = {
        lines: parsed,
        fetchedFor: trackKey_val,
        source: lrc ? 'lrclib' : 'none',
        timestamp: Date.now()
      };
      // 快取歌詞以利之後快速切換
      try{
        if(state._lyricsCache){
          state._lyricsCache.set(trackKey_val, parsed);
          // LRU 粗略清理：超過 30 首時移除最早的 10 首
          if(state._lyricsCache.size > 30){
            const keys = Array.from(state._lyricsCache.keys());
            for(let i=0;i<10 && i<keys.length;i++){ state._lyricsCache.delete(keys[i]); }
          }
        }
        // 持久化一份到 localStorage（受容量限制）
        persistentLyricsSet(trackKey_val, parsed);
      }catch(_e){}
      
      // Show appropriate message based on result
      if (!parsed.length && host) {
        if (lrc) {
          host.innerHTML = '<div class="text-muted">歌詞格式無法解析</div>';
        } else {
          host.innerHTML = '<div class="text-muted lyrics-not-found">查無歌詞或未提供同步歌詞<br><small>您可以嘗試搜尋其他版本或稍後重試</small></div>';
        }
        try{ host.removeAttribute('aria-busy'); }catch(_e){}
      }
      return true;
    } catch(_e) {
      console.error('[Lyrics] Fetch error:', _e);
      const trackKey_val = trackKey(track);
      // Respect concurrency guard
      if(expectedKey && expectedToken){
        if(state._lyricsTargetKey !== expectedKey || state._lyricsToken !== expectedToken){
          return false;
        }
      }
      state.lyrics = {
        lines: [],
        fetchedFor: trackKey_val,
        source: 'error',
        error: _e.message,
        timestamp: Date.now()
      };
      
      // Show error state
      const host = $('#sp-lyrics');
      if (host) {
        host.innerHTML = '<div class="text-muted lyrics-error">載入歌詞時發生錯誤<br><button class="btn btn-sm btn-outline-light mt-2" onclick="retryLyrics()">重試</button></div>';
        try{ host.removeAttribute('aria-busy'); }catch(_e){}
      }
      
  return false;
    }
  }

  // Prefetch lyrics for a given track without touching current UI state
  window.SpPrefetchLyricsFor = async function(track){
    try{
      if(!track) return;
      const key = trackKey(track);
      if(state._lyricsCache && state._lyricsCache.has(key)) return; // already cached
      const persisted = persistentLyricsGet(key);
      if(persisted && persisted.length){ if(state._lyricsCache){ state._lyricsCache.set(key, persisted); } return; }
      // Lightweight fetch without album constraint first
      const title = encodeURIComponent(track.name||'');
      const artist = encodeURIComponent((track.artists||[])[0]?.name||'');
      const url = `https://lrclib.net/api/search?track_name=${title}&artist_name=${artist}`;
      const r = await fetch(url, { headers:{'Accept':'application/json'} });
      if(!r.ok) return;
      const arr = await r.json();
      const lrc = Array.isArray(arr)&&arr.length? (arr[0].syncedLyrics||arr[0].plainLyrics||'') : '';
      const lines = parseLRC(lrc);
      if(lines && lines.length){
        try{ if(state._lyricsCache){ state._lyricsCache.set(key, lines); } persistentLyricsSet(key, lines); }catch(_e){}
      }
    }catch(_e){}
  };

  // Add retry function for failed lyrics
  window.retryLyrics = function() {
    if (state.lastPlayer?.item) {
      // Use the guarded scheduler so we respect target key/token and use cache-first
      try{
        const d = state.lastPlayer;
        const track = d.item;
        const progress = d.progress_ms||0;
        const isPlaying = !!d.is_playing;
        scheduleLyricsLoad(track, progress, isPlaying);
      }catch(_e){
        // Fallback to direct fetch if scheduler not available
        fetchLyricsFor(state.lastPlayer.item).then(renderLyrics);
      }
    }
  };
  function parseLRC(lrc){
    if(!lrc) return [];
    const lines = [];
    for(const raw of lrc.split(/\r?\n/)){
      const m = raw.match(/\[(\d{1,2}):(\d{2})(?:\.(\d{1,3}))?\](.*)/);
      if(!m) continue;
      const min = parseInt(m[1],10)||0; const sec = parseInt(m[2],10)||0; const ms = parseInt((m[3]||'0').padEnd(3,'0'),10)||0;
      const ts = min*60*1000 + sec*1000 + ms;
      const text = (m[4]||'').trim();
      if(text) lines.push({ts, text});
    }
    return lines.sort((a,b)=>a.ts-b.ts);
  }
  function escHtml(s){
    return String(s||'').replace(/[&<>"']/g, c=>({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#39;"}[c]));
  }
  function msToClock(ms){ const s=Math.floor(ms/1000); const m=Math.floor(s/60); const r=s%60; return `${m}:${String(r).padStart(2,'0')}`; }
  function renderLyrics(){
    const host = $('#sp-lyrics');
    const lines = state.lyrics.lines || [];
    // 若主頁舊容器存在則渲染；否則略過 DOM 更新
    if(host){
      if(!lines.length){ host.innerHTML = '<div class="text-muted">查無歌詞或未提供同步歌詞</div>'; }
      else {
        const clickable = state.isOwner && !state.isViewOnly;
        host.classList.toggle('lyrics-clickable', clickable);
        host.innerHTML = lines.map(l=>`<div class="lyric-line" data-ts="${l.ts}"><span class="ts">${escHtml(msToClock(l.ts))}</span><span class="tx">${escHtml(l.text)}</span></div>`).join('');
  try{ host.removeAttribute('aria-busy'); }catch(_e){}
        // Enhanced user interaction detection for better auto-scroll behavior
        if(!host.dataset.bound){
          host.dataset.bound = '1';
          
          // More sophisticated scroll suppression with different timeouts
          const setSuppressScroll = (duration = 4000) => { 
            state.lyricsUserScrollUntil = Date.now() + duration; 
          };
          
          // Detect wheel scrolling (desktop)
          host.addEventListener('wheel', (e) => {
            // Longer suppression for intentional wheel scrolling
            setSuppressScroll(5000);
          }, {passive: true});
          
          // Touch interaction detection (mobile)
          let touchStartY = null;
          let touchStartTime = null;
          
          host.addEventListener('touchstart', (e) => {
            touchStartY = e.touches[0].clientY;
            touchStartTime = Date.now();
          }, {passive: true});
          
          host.addEventListener('touchmove', (e) => {
            if (touchStartY !== null) {
              const touchY = e.touches[0].clientY;
              const deltaY = Math.abs(touchY - touchStartY);
              const deltaTime = Date.now() - touchStartTime;
              
              // Only suppress if it's a significant scroll gesture
              if (deltaY > 20 && deltaTime > 100) {
                setSuppressScroll(6000); // Longer for touch
              }
            }
          }, {passive: true});
          
          host.addEventListener('touchend', () => {
            touchStartY = null;
            touchStartTime = null;
          }, {passive: true});
          
          // Enhanced scroll event handling
          let scrollTimeout = null;
          let lastScrollTop = host.scrollTop;
          
          host.addEventListener('scroll', () => {
            if (state._isAutoScrolling) return; // Ignore auto-scroll
            
            const currentScrollTop = host.scrollTop;
            const scrollDelta = Math.abs(currentScrollTop - lastScrollTop);
            
            // Only suppress if it's a significant manual scroll
            if (scrollDelta > 5) {
              // Clear any existing timeout
              if (scrollTimeout) {
                clearTimeout(scrollTimeout);
              }
              
              // Set initial suppression
              setSuppressScroll(3000);
              
              // Extend suppression if user keeps scrolling
              scrollTimeout = setTimeout(() => {
                // Gradually reduce suppression time
                setSuppressScroll(1500);
              }, 1000);
            }
            
            lastScrollTop = currentScrollTop;
          }, {passive: true});
          
          // Click on lyrics line should temporarily disable auto-scroll
          host.addEventListener('click', (e) => {
            if (e.target.closest('.lyric-line')) {
              setSuppressScroll(2000); // Shorter for clicks
            }
          }, {passive: true});
        }
        // 點擊跳轉（僅擁有者）
        if(state.isOwner && !state.isViewOnly){
          host.querySelectorAll('.lyric-line').forEach(el=>{
            el.addEventListener('click', async ()=>{
              const ts = parseInt(el.getAttribute('data-ts')||'0',10)||0;
              try{
                const res = await doPost('/spotify/player/seek', { position_ms: ts });
                if(res && res.ok){ state.lyricsUserScrollUntil = Date.now() + 1000; setTimeout(loadPlayer, 350); }
                else { showNotice('跳轉失敗，請確認您擁有控制權'); }
              }catch(_e){ showNotice('跳轉失敗'); }
            });
          });
        }
      }
    }
    // 重置最後高亮索引並嘗試高亮/推送
    if(!state.lyrics) state.lyrics = {};
    state.lyrics._lastIdx = -1;
    try{
      const curKey = trackKey(state.lastPlayer?.item);
      if(curKey && state.lyrics.fetchedFor === curKey){
        highlightLyrics(state.lastPlayer?.progress_ms||0);
      } else {
  if(window.SpMiniPlayer){ window.SpMiniPlayer.updateLyrics({ lines, idx: -1, key: (state.lyrics?.fetchedFor||'') }); }
      }
    }catch(_e){}
  }
  // Persistent lyrics offset (ms) for fine sync; stored in localStorage
  state.lyricsOffsetMs = (function(){ try{ return parseInt(localStorage.getItem('sp.lyrics.offset.ms')||'0',10)||0; }catch(_e){ return 0; } })();
  window.SpAdjustLyricsOffset = function(deltaMs){
    try{
      const nv = Math.max(-5000, Math.min(5000, (state.lyricsOffsetMs||0) + (deltaMs|0)));
      state.lyricsOffsetMs = nv;
      try{ localStorage.setItem('sp.lyrics.offset.ms', String(nv)); }catch(_e){}
      // Re-highlight immediately with new offset
      try{ if(state.lastPlayer){ highlightLyrics(state.lastPlayer.progress_ms||0); } }catch(_e){}
      // Optional toast
      try{ spToast(`歌詞偏移：${nv>0?'+':''}${nv}ms`, 'info', 1200); }catch(_e){}
    }catch(_e){}
  };

  function highlightLyrics(progressMs){
    const host = $('#sp-lyrics');
    const lines = state.lyrics.lines || [];
    if(!lines.length){ 
  try{ if(window.SpMiniPlayer){ window.SpMiniPlayer.updateLyrics({lines:[], idx:-1, key: (state.lyrics?.fetchedFor||'') }); } }catch(_e){} 
      return; 
    }
    // Ensure lyrics is for the current track
    try{
      const curKey = trackKey(state.lastPlayer?.item);
      if(curKey && state.lyrics.fetchedFor && curKey !== state.lyrics.fetchedFor){ return; }
    }catch(_e){}
    
    // Enhanced progress clamping with better bounds checking
  const dur = state.lastPlayer?.item?.duration_ms || (lines[lines.length-1]?.ts || 0);
  // Apply user offset (can be negative/positive) to progress for lyric alignment
  const adj = Math.max(-10000, Math.min(10000, Number(state.lyricsOffsetMs||0)));
  const p = Math.max(0, Math.min(Number.isFinite(progressMs)? (progressMs + adj) : 0, dur));
    
    // Improved binary search for current lyric index with look-ahead buffer
    let idx = findCurrentLyricIndex(lines, p);
    
    if(host){
      const items = host.querySelectorAll('.lyric-line');
      const last = typeof state.lyrics._lastIdx === 'number' ? state.lyrics._lastIdx : -1;
      
      // Only update DOM if index actually changed
      if(last !== idx){
        // Batch DOM updates for better performance
        requestAnimationFrame(() => {
          updateLyricHighlights(items, idx);
          handleLyricAutoScroll(host, items, idx, last);
        });
      }
    }
    
    // Update state and push to mini player
    state.lyrics._lastIdx = idx;
  try{ if(window.SpMiniPlayer){ window.SpMiniPlayer.updateLyrics({ lines, idx, key: (state.lyrics?.fetchedFor||'') }); } }catch(_e){}
  }

  function findCurrentLyricIndex(lines, progressMs) {
    if (!lines.length) return -1;
    
    // Add small buffer to prevent flickering between lines
    const TIMING_BUFFER = 150; // 150ms buffer
    const adjustedProgress = progressMs + TIMING_BUFFER;
    
    let idx = 0;
    let lo = 0, hi = lines.length - 1;
    
    // Binary search with improved timing accuracy
    while (lo <= hi) {
      const mid = Math.floor((lo + hi) / 2);
      if (lines[mid].ts <= adjustedProgress) {
        idx = mid;
        lo = mid + 1;
      } else {
        hi = mid - 1;
      }
    }
    
    // Look ahead to next line to see if we should transition early
    if (idx < lines.length - 1) {
      const currentLine = lines[idx];
      const nextLine = lines[idx + 1];
      const timeToNext = nextLine.ts - progressMs;
      
      // If we're very close to next line and current line has been showing for a while
      if (timeToNext < 300 && (progressMs - currentLine.ts) > 1000) {
        // Check if next line transition would be smooth
        if (timeToNext < 100) {
          idx = idx + 1;
        }
      }
    }
    
    return Math.max(0, Math.min(idx, lines.length - 1));
  }

  function updateLyricHighlights(items, currentIdx) {
    items.forEach((el, i) => {
      if (i === currentIdx) {
        if (!el.classList.contains('active')) {
          el.classList.add('active');
          // Add transition effect for new active line
          el.style.transform = 'scale(1.02)';
          setTimeout(() => { el.style.transform = ''; }, 200);
        }
      } else {
        el.classList.remove('active');
      }
    });
  }

  function handleLyricAutoScroll(host, items, currentIdx, lastIdx) {
    if (lastIdx === currentIdx) return;
    
    const activeEl = items[currentIdx];
    if (!activeEl) return;
    
    // Enhanced auto-scroll conditions
    const isPlaying = !!(state.lastPlayer?.is_playing);
    const autoScrollEnabled = !!state.lyricsAutoScroll;
    const userScrollCooldown = Date.now() > (state.lyricsUserScrollUntil || 0);
    const forceScroll = !!state._forceLyricsScrollOnce;
    
    const canAutoScroll = (isPlaying && autoScrollEnabled && userScrollCooldown) || forceScroll;
    
    if (!canAutoScroll) return;
    
    // Improved scroll calculation with better viewport detection
    const viewTop = host.scrollTop;
    const viewHeight = host.clientHeight;
    const viewBottom = viewTop + viewHeight;
    const elTop = activeEl.offsetTop;
    const elHeight = activeEl.offsetHeight;
    const elBottom = elTop + elHeight;
    
    // Dynamic margin based on viewport size and element height
    const marginRatio = Math.min(0.15, Math.max(0.08, 60 / viewHeight));
    const margin = Math.floor(viewHeight * marginRatio);
    
    // More sophisticated out-of-view detection
    const isAboveView = elTop < (viewTop + margin);
    const isBelowView = elBottom > (viewBottom - margin);
    const isOutOfView = isAboveView || isBelowView;
    
    if (isOutOfView) {
      // True centering: always place the current lyric line at the center of the viewport
      let targetTop;
      
      // Calculate position to center the active lyric line
      // Center of element should align with center of viewport
      const elCenter = elTop + (elHeight / 2);
      const viewCenter = viewHeight / 2;
      targetTop = Math.max(0, elCenter - viewCenter);
      
      // Add small offset to account for visual balance (optional)
      // Slightly above center feels more natural for reading
      const visualOffset = Math.floor(viewHeight * 0.05); // 5% offset above center
      targetTop = Math.max(0, targetTop - visualOffset);
      
      // Smooth scroll with better easing
      const currentTop = host.scrollTop;
      const distance = Math.abs(targetTop - currentTop);
      
      // Adjust animation duration based on distance
      const maxDistance = viewHeight * 2;
      const duration = Math.max(300, Math.min(800, (distance / maxDistance) * 600));
      
      state._isAutoScrolling = true;
      
      // Use custom smooth scroll with better control
      smoothScrollTo(host, targetTop, duration, () => {
        state._isAutoScrolling = false;
        state._forceLyricsScrollOnce = false;
      });
    } else {
      state._forceLyricsScrollOnce = false;
    }
  }

  function smoothScrollTo(element, targetTop, duration, callback) {
    const start = element.scrollTop;
    const change = targetTop - start;
    let startTime = null;
    
    function animateScroll(currentTime) {
      if (startTime === null) startTime = currentTime;
      const timeElapsed = currentTime - startTime;
      const progress = Math.min(timeElapsed / duration, 1);
      
      // Easing function for smoother animation
      const easeProgress = easeOutCubic(progress);
      
      element.scrollTop = start + (change * easeProgress);
      
      if (progress < 1) {
        requestAnimationFrame(animateScroll);
      } else if (callback) {
        callback();
      }
    }
    
    requestAnimationFrame(animateScroll);
  }
  
  function easeOutCubic(t) {
    return 1 - Math.pow(1 - t, 3);
  }

  // ======== 輔助：提示與回退 ========
  function showNotice(msg){
    const n = $('#sp-notice'); if(!n) return;
    n.textContent = msg||''; n.style.display = msg? 'block':'none';
  }
  function showNoticeFromError(data){
    if(!data) return;
    if(data.error==='TOKEN_EXPIRED'){
      showNotice('Spotify 登入已過期，請重新連結。');
      const btn = $('#sp-reauth-btn'); if(btn) btn.classList.remove('d-none');
    }
    else if(data.error==='MISSING_SCOPE' || /scope/i.test(data.message||'')){
      showNotice('缺少 Spotify 播放狀態權限，請在設定頁解除並重新授權。');
      const btn = $('#sp-reauth-btn'); if(btn) btn.classList.remove('d-none');
    }
    else if(data.error==='NOT_LOGGED_IN'){
      showNotice('請先登入本站以使用 Spotify 面板');
    }
    else if(data.error==='NOT_LINKED'){
      showNotice('尚未連結 Spotify，請先進行授權');
    }
  }
  async function checkScopes(){
    const r = await api('/spotify/debug/scopes');
    if(!r.ok) return;
    const scopes = r.data?.scopes||[];
    state.scopes = scopes;
    const need = ['user-read-playback-state','user-read-currently-playing'];
    const miss = need.filter(s=> !scopes.includes(s));
    if(miss.length){
      showNotice('偵測到缺少播放狀態權限，請重新授權以顯示歌詞與播放狀態。');
      const btn = $('#sp-reauth-btn'); if(btn) btn.classList.remove('d-none');
    }
  }
  function tryFallbackLyrics(){
    // 若沒有正在播放，試著用最近播放第一首的歌詞
    const t = state.recent?.[0]?.track;
    if(t){ fetchLyricsFor(t).then(renderLyrics); }
  }

  // ====== RESPONSIVE ENHANCEMENTS ======
  
  // Enhanced touch and gesture support
  function initResponsiveEnhancements() {
    // Detect device capabilities
    const isTouch = 'ontouchstart' in window || navigator.maxTouchPoints > 0;
    const isHighDPI = window.devicePixelRatio > 1;
    const isPWA = window.navigator.standalone || window.matchMedia('(display-mode: standalone)').matches;
    
    // Add device classes to root element
    const root = $('.spotify-root');
    if (root) {
      root.classList.toggle('touch-device', isTouch);
      root.classList.toggle('high-dpi', isHighDPI);
      root.classList.toggle('pwa-mode', isPWA);
    }
    
    // Enhanced tab navigation for touch devices
    setupTouchNavigation();
    
    // Responsive viewport handling
    setupViewportHandling();
    
    // Improved keyboard navigation
    setupKeyboardNavigation();
    
    // Performance optimizations for mobile
    if (isTouch) {
      setupMobileOptimizations();
    }
    
    console.log(`[Spotify] Responsive mode: touch=${isTouch}, highDPI=${isHighDPI}, PWA=${isPWA}`);
  }
  
  function setupTouchNavigation() {
    const tabsContainer = $('.sp-mobile-tabs .tabs-scroll');
    if (!tabsContainer) return;
    
    let isScrolling = false;
    let scrollStart = 0;
    
    // Enhanced touch scrolling with momentum
    tabsContainer.addEventListener('touchstart', (e) => {
      isScrolling = true;
      scrollStart = e.touches[0].clientX;
    }, { passive: true });
    
    tabsContainer.addEventListener('touchmove', (e) => {
      if (!isScrolling) return;
      
      const currentX = e.touches[0].clientX;
      const diff = scrollStart - currentX;
      
      // Smooth horizontal scrolling
      tabsContainer.scrollLeft += diff * 0.8;
      scrollStart = currentX;
    }, { passive: true });
    
    tabsContainer.addEventListener('touchend', () => {
      isScrolling = false;
    }, { passive: true });
    
    // Enhanced tab button interactions
    $$('.sp-nav-btn').forEach(btn => {
      // Better touch feedback
      btn.addEventListener('touchstart', () => {
        btn.style.transform = 'scale(0.95)';
      }, { passive: true });
      
      btn.addEventListener('touchend', () => {
        btn.style.transform = '';
      }, { passive: true });
      
      btn.addEventListener('touchcancel', () => {
        btn.style.transform = '';
      }, { passive: true });
    });
  }
  
  function setupViewportHandling() {
    let resizeTimer;
    
    function handleViewportChange() {
      const width = window.innerWidth;
      const height = window.innerHeight;
      const orientation = width > height ? 'landscape' : 'portrait';
      
      // Update CSS custom properties for JavaScript access
      document.documentElement.style.setProperty('--viewport-width', `${width}px`);
      document.documentElement.style.setProperty('--viewport-height', `${height}px`);
      document.documentElement.style.setProperty('--orientation', orientation);
      
      // Adjust polling frequency based on viewport size (performance optimization)
      if (width < 768) {
        // Mobile: less frequent polling to save battery
        state.pollInterval = 3000;
      } else if (width < 1200) {
        // Tablet: moderate polling
        state.pollInterval = 2500;
      } else {
        // Desktop: more frequent polling
        state.pollInterval = 2000;
      }
      
      // Trigger layout recalculation for grid items
      const layout = $('.sp-layout');
      if (layout) {
        layout.style.display = 'none';
        requestAnimationFrame(() => {
          layout.style.display = '';
        });
      }
      
      console.log(`[Spotify] Viewport: ${width}x${height} (${orientation}), poll: ${state.pollInterval}ms`);
    }
    
    window.addEventListener('resize', () => {
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(handleViewportChange, 150);
    });
    
    window.addEventListener('orientationchange', () => {
      // iOS Safari fix: delay orientation change handling
      setTimeout(handleViewportChange, 500);
    });
    
    // Initial setup
    handleViewportChange();
  }
  
  function setupKeyboardNavigation() {
    // Enhanced keyboard navigation for accessibility
    document.addEventListener('keydown', (e) => {
      // Arrow key navigation in tabs
      if (e.target.classList.contains('sp-nav-btn')) {
        const tabs = $$('.sp-nav-btn');
        const currentIndex = tabs.indexOf(e.target);
        let nextIndex = currentIndex;
        
        if (e.key === 'ArrowLeft' && currentIndex > 0) {
          nextIndex = currentIndex - 1;
          e.preventDefault();
        } else if (e.key === 'ArrowRight' && currentIndex < tabs.length - 1) {
          nextIndex = currentIndex + 1;
          e.preventDefault();
        }
        
        if (nextIndex !== currentIndex) {
          tabs[nextIndex].focus();
          // Ensure tab is visible in scroll container
          const container = $('.sp-mobile-tabs .tabs-scroll');
          if (container) {
            const tab = tabs[nextIndex];
            const containerRect = container.getBoundingClientRect();
            const tabRect = tab.getBoundingClientRect();
            
            if (tabRect.right > containerRect.right) {
              container.scrollLeft += tabRect.right - containerRect.right + 20;
            } else if (tabRect.left < containerRect.left) {
              container.scrollLeft -= containerRect.left - tabRect.left + 20;
            }
          }
        }
      }
    });
  }
  
  function setupMobileOptimizations() {
    // Reduce animations for better performance on mobile
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      const style = document.createElement('style');
      style.textContent = `
        .spotify-root * {
          animation-duration: 0.01ms !important;
          animation-iteration-count: 1 !important;
          transition-duration: 0.01ms !important;
        }
      `;
      document.head.appendChild(style);
    }
    
    // Optimize scroll performance
    const panels = $$('.sp-panel-body');
    panels.forEach(panel => {
      panel.style.willChange = 'scroll-position';
    });
    
    // Lazy loading for non-visible panels
    const observer = new IntersectionObserver((entries) => {
      entries.forEach(entry => {
        if (entry.isIntersecting) {
          entry.target.classList.add('visible');
        }
      });
    }, { rootMargin: '50px' });
    
    $$('.sp-panel').forEach(panel => {
      observer.observe(panel);
    });
  }
  
  // PWA-specific enhancements
  function setupPWAEnhancements() {
    // Install prompt handling
    let deferredPrompt;
    
    window.addEventListener('beforeinstallprompt', (e) => {
      e.preventDefault();
      deferredPrompt = e;
      
      // Show custom install button
      const installBtn = document.createElement('button');
      installBtn.className = 'btn btn-sm btn-success';
      installBtn.innerHTML = '<i class="fas fa-download"></i> 安裝應用程式';
      installBtn.onclick = async () => {
        if (deferredPrompt) {
          deferredPrompt.prompt();
          const { outcome } = await deferredPrompt.userChoice;
          console.log(`[PWA] Install prompt result: ${outcome}`);
          deferredPrompt = null;
          installBtn.remove();
        }
      };
      
      const actions = $('.sp-head-actions');
      if (actions && !$('.pwa-install-btn', actions)) {
        installBtn.classList.add('pwa-install-btn');
        actions.appendChild(installBtn);
      }
    });
    
    // Handle app installation
    window.addEventListener('appinstalled', () => {
      console.log('[PWA] App installed successfully');
      const installBtn = $('.pwa-install-btn');
      if (installBtn) installBtn.remove();
    });
    
    // Service worker registration (if available)
    if ('serviceWorker' in navigator) {
      navigator.serviceWorker.register('/sw.js').catch(err => {
        console.log('[PWA] Service Worker registration failed:', err);
      });
    }
  }
  
  // Enhanced error handling for mobile networks
  function setupMobileErrorHandling() {
    // Network status monitoring
    function updateNetworkStatus() {
      const isOnline = navigator.onLine;
      const connection = navigator.connection || navigator.mozConnection || navigator.webkitConnection;
      
      if (!isOnline) {
        showNotice('網路連線中斷，部分功能可能無法使用', 'warning');
      } else if (connection && connection.effectiveType === 'slow-2g') {
        showNotice('網路連線較慢，載入可能需要更多時間', 'info');
      }
      
      document.documentElement.classList.toggle('offline', !isOnline);
    }
    
    window.addEventListener('online', updateNetworkStatus);
    window.addEventListener('offline', updateNetworkStatus);
    updateNetworkStatus();
  }
  
  // Initialize all responsive enhancements
  document.addEventListener('DOMContentLoaded', () => {
    initResponsiveEnhancements();
    setupPWAEnhancements();
    setupMobileErrorHandling();
  });
  
  // Export some functions for external use
  window.SpotifyResponsive = {
    isTouch: 'ontouchstart' in window || navigator.maxTouchPoints > 0,
    isPWA: window.navigator.standalone || window.matchMedia('(display-mode: standalone)').matches,
    getCurrentBreakpoint() {
      const width = window.innerWidth;
      if (width < 480) return 'mobile-portrait';
      if (width < 768) return 'mobile-landscape';
      if (width < 992) return 'tablet';
      if (width < 1200) return 'desktop-small';
      if (width < 1400) return 'desktop-large';
      return 'desktop-xl';
    },
    optimizeForViewport() {
      // Manual optimization trigger
      initResponsiveEnhancements();
    }
  };

})();
