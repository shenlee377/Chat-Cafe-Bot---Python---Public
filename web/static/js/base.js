/**
 * base.js (原 main.js 重新命名)
 * Main JavaScript file for the Discord Bot Admin Dashboard
 * Contains utility functions that are shared across multiple pages
 */

// Show notification toast
function showNotification(message, type = 'success') {
    // Check if notification container exists, create if not
    let container = document.getElementById('notification-container');
    if (!container) {
        container = document.createElement('div');
        container.id = 'notification-container';
        container.style.position = 'fixed';
        container.style.top = '20px';
        container.style.right = '20px';
        container.style.zIndex = '9999';
        document.body.appendChild(container);
    }

    // Create notification element
    const notification = document.createElement('div');
    notification.className = `notification ${type}`;
    notification.innerHTML = `
        <div class="notification-content">
            <i class="fas ${type === 'success' ? 'fa-check-circle' : 'fa-exclamation-circle'}"></i>
            <span>${message}</span>
        </div>
    `;

    // Style the notification
    notification.style.backgroundColor = type === 'success' ? '#43b581' : '#f04747';
    notification.style.color = 'white';
    notification.style.padding = '10px 15px';
    notification.style.borderRadius = '5px';
    notification.style.marginBottom = '10px';
    notification.style.boxShadow = '0 2px 10px rgba(0,0,0,0.2)';
    notification.style.display = 'flex';
    notification.style.alignItems = 'center';
    notification.style.transition = 'all 0.3s ease';

    // Add to container
    container.appendChild(notification);

    // Remove after 3 seconds
    setTimeout(() => {
        notification.style.opacity = '0';
        notification.style.transform = 'translateX(50px)';
        setTimeout(() => {
            container.removeChild(notification);
        }, 300);
    }, 3000);
}

// Format date to readable string
function formatDate(dateString) {
    const date = new Date(dateString);
    return date.toLocaleString('zh-TW', {
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit'
    });
}

// Common fetch error handler
async function fetchWithErrorHandling(url, options = {}) {
    try {
        const response = await fetch(url, options);
        if (!response.ok) {
            // Try to get error message from response
            let errorMessage;
            try {
                const errorData = await response.json();
                errorMessage = errorData.error || `HTTP Error: ${response.status}`;
            } catch (e) {
                errorMessage = `HTTP Error: ${response.status}`;
            }
            throw new Error(errorMessage);
        }
        return await response.json();
    } catch (error) {
        console.error('Fetch error:', error);
        showNotification(error.message, 'error');
        throw error;
    }
}

// Function to handle bot not ready state
function handleBotNotReady() {
    return `
        <div class="service-unavailable">
            <i class="fas fa-exclamation-triangle"></i>
            <h2>Discord Bot 尚未準備好</h2>
            <p>機器人正在啟動或連接中，請稍後再試。</p>
            <button onclick=\"window.location.reload()\" class=\"refresh-btn\">
                <i class=\"fas fa-sync-alt\"></i> 重新整理
            </button>
        </div>
    `;
}

// Initialize all Bootstrap dropdowns after DOM is ready (migrated from base.html)
document.addEventListener('DOMContentLoaded', function() {
    // 僅初始化真正需要 Bootstrap Dropdown 的元素（有 data-bs-toggle="dropdown"）
    if (typeof bootstrap !== 'undefined') {
        var dropdownElementList = [].slice.call(document.querySelectorAll('[data-bs-toggle="dropdown"]'));
        dropdownElementList.forEach(function (el) { try { new bootstrap.Dropdown(el); } catch(_){} });
    }
    autoDismissFlashes();
});

// Debounce utility
function debounce(fn, delay=300){
    let t; return function(...args){ clearTimeout(t); t=setTimeout(()=>fn.apply(this,args), delay); };
}

// Auto dismiss flash alerts migrated from inline script
function autoDismissFlashes(){
    const container = document.getElementById('flash-container');
    if(!container) return;
    const delayAttr = container.getAttribute('data-auto-dismiss');
    const delay = parseInt(delayAttr,10) || 4500;
    setTimeout(()=>{
        try {
            container.querySelectorAll('.alert').forEach(el => {
                if(!el.classList.contains('show')) return;
                el.classList.add('fade-out');
                setTimeout(()=>{
                    try { bootstrap.Alert.getOrCreateInstance(el).close(); } catch(_){}
                }, 380);
            });
        } catch(e){ console.warn(e); }
    }, delay);
}

// Focus helper for accessibility
function focusAndScrollIntoView(selector){
    const el = document.querySelector(selector);
    if(!el) return false;
    el.setAttribute('tabindex','-1');
    el.focus({preventScroll:true});
    el.scrollIntoView({behavior:'smooth', block:'center'});
    return true;
}

// Expose utilities if needed globally
window.AppUtils = { showNotification, formatDate, fetchWithErrorHandling, handleBotNotReady, debounce, focusAndScrollIntoView };

// Dynamic nav height updater (prevents content being overlapped on desktop)
(function(){
        function setNavHeight(){
                var nav = document.querySelector('.site-nav');
                if(!nav) return;
                var h = nav.getBoundingClientRect().height;
                if(h < 40) return;
                document.documentElement.style.setProperty('--actual-nav-height', (Math.round(h) + 4) + 'px');
        }
        window.recalcNavHeight = setNavHeight; // expose for other modules
        function init(){ setNavHeight(); }
        if(document.readyState !== 'loading') init();
        else document.addEventListener('DOMContentLoaded', init);
        window.addEventListener('resize', debounce(setNavHeight, 160));
        window.addEventListener('orientationchange', function(){ setTimeout(setNavHeight, 280); });
})();

// Mobile nav auto behaviors: compact + full hide (brand & links slide away, hamburger stays)
(function(){
    const MQ = '(max-width: 991.98px)';
    let lastY = 0; let ticking = false; let applied = false; let lastDirection = 0; // 1 down, -1 up
    let enterThreshold = 90; // compact enter
    let exitThreshold = 50;  // compact exit
    let fullHideApplied = false;
    let fullHideEnter = 160; // full hide enter
    let fullHideExit = 90;   // full hide exit
    function isMobile(){ return window.matchMedia(MQ).matches; }
    function computeThresholds(){
        const vh = window.innerHeight || 800;
        const safeTop = parseInt(getComputedStyle(document.documentElement).getPropertyValue('--safe-top')) || 0;
        enterThreshold = Math.min( Math.max( Math.round(vh * 0.16), 68 + Math.min(safeTop,24)), 150 + Math.min(safeTop,24) );
        exitThreshold  = Math.round(enterThreshold * 0.55);
        fullHideEnter  = Math.min( Math.max( Math.round(vh * 0.30), 140 + Math.min(safeTop,32)), 260 );
        fullHideExit   = Math.round(fullHideEnter * 0.55);
        window.navCompactThresholds = { enter: enterThreshold, exit: exitThreshold, fullHideEnter, fullHideExit, safeTop };
    }
    computeThresholds();
    function applyCompact(nav, compact){
        if(!nav) return; if(compact){ if(!applied){ nav.classList.add('nav-compact'); applied=true; window.recalcNavHeight && window.recalcNavHeight(); } }
        else { if(applied){ nav.classList.remove('nav-compact'); applied=false; window.recalcNavHeight && window.recalcNavHeight(); } }
    }
    function applyFullHide(nav, hide){ if(!nav) return; if(hide){ if(!fullHideApplied){ nav.classList.add('nav-hidden-full'); fullHideApplied=true; } } else { if(fullHideApplied){ nav.classList.remove('nav-hidden-full'); fullHideApplied=false; } } }
    function onScroll(){
        if(!isMobile()) return; if(ticking) return; ticking=true;
        requestAnimationFrame(()=>{
            const nav = document.querySelector('.site-nav');
            if(!nav){ ticking=false; return; }
            if(document.body.classList.contains('nav-drawer-open')){ applyCompact(nav,false); applyFullHide(nav,false); lastY=window.scrollY; ticking=false; return; }
            const y = window.scrollY || 0; const dy = y - lastY; const direction = dy>3?1:(dy<-3?-1:0);
            if(direction!==0) lastDirection = direction;
            // Compact stage
            if(y > enterThreshold && lastDirection === 1){ applyCompact(nav,true); }
            if(y < exitThreshold || (applied && lastDirection === -1 && dy < -12)){ applyCompact(nav,false); }
            // Full hide stage (only after compact active or scrolled further)
            if(y > fullHideEnter && lastDirection === 1){ applyFullHide(nav,true); }
            if(y < fullHideExit || (fullHideApplied && lastDirection === -1 && dy < -14)){ applyFullHide(nav,false); }
            lastY = y; ticking=false;
        });
    }
    function onResize(){ computeThresholds(); if(!isMobile()){ const nav=document.querySelector('.site-nav'); applyCompact(nav,false); applyFullHide(nav,false); } }
    window.addEventListener('scroll', onScroll, { passive:true });
    window.addEventListener('resize', onResize);
    window.addEventListener('orientationchange', ()=>{ setTimeout(()=>{ computeThresholds(); onScroll(); }, 260); });
    document.addEventListener('DOMContentLoaded', ()=>{ lastY=window.scrollY||0; onResize(); onScroll(); });
})();

// Desktop dropdown overflow auto-fix
(function(){
    function fixDropdownOverflow(){
        if(!window.matchMedia('(min-width: 992px)').matches) return; // only desktop
        document.querySelectorAll('.nav-has-children > .nav-dropdown').forEach(dd=>{
            dd.removeAttribute('data-align-fix');
            const rect = dd.getBoundingClientRect();
            const overflowRight = rect.right > (window.innerWidth - 8);
            if(overflowRight){
                dd.setAttribute('data-align-fix','right');
            }
        });
    }
    window.addEventListener('resize', debounce(fixDropdownOverflow, 120));
    document.addEventListener('DOMContentLoaded', fixDropdownOverflow);
})();

// PWA display-mode change listener & safe-area CSS variable sync
(function(){
    function setDisplayModeVars(){
        try {
            const dmStandalone = window.matchMedia('(display-mode: standalone)').matches || window.navigator.standalone;
            document.documentElement.classList.toggle('pwa-standalone', !!dmStandalone);
            // 若為獨立模式且螢幕寬度 < 992，自動啟用僅漢堡模式
            if(dmStandalone && window.innerWidth < 992){
                document.body.classList.add('pwa-force-hamburger-only');
            } else {
                document.body.classList.remove('pwa-force-hamburger-only');
            }
            // Re-sync safe area (some Android devices update after orientation)
            const root = document.documentElement;
            ['top','right','bottom','left'].forEach(side=>{
                const v = getComputedStyle(root).getPropertyValue(`env(safe-area-inset-${side})`);
                // No direct programmatic read of env() in all browsers; we rely on CSS defining variables already
            });
        } catch(e){ /* swallow */ }
    }
    ['resize','orientationchange'].forEach(ev=>window.addEventListener(ev, debounce(setDisplayModeVars, 180)) );
    document.addEventListener('visibilitychange', ()=>{ if(!document.hidden) setTimeout(setDisplayModeVars,120); });
    document.addEventListener('DOMContentLoaded', ()=> setDisplayModeVars());
})();

// (Legacy glass-nav navigation logic removed — now using UnifiedNav only)

// ================== PWA Service Worker Registration & iOS external link fix (migrated) ==================
(function(){
    if('serviceWorker' in navigator){
        window.addEventListener('load', function(){
            navigator.serviceWorker.register('/sw.js').then(function(reg){
                console.log('[PWA] SW registered', reg.scope);
                // Auto update & activate new SW
                if(reg.waiting){ reg.waiting.postMessage('SKIP_WAITING'); }
                reg.addEventListener('updatefound', function(){
                    const sw = reg.installing;
                    if(!sw) return;
                    sw.addEventListener('statechange', function(){
                        if(sw.state === 'installed'){
                            if(navigator.serviceWorker.controller){
                                // New content available, trigger activation then reload
                                sw.postMessage('SKIP_WAITING');
                            }
                        }
                    });
                });
            }).catch(function(err){ console.warn('[PWA] SW registration failed', err); });

            // Reload page when controller changes (new SW took control)
            navigator.serviceWorker.addEventListener('controllerchange', function(){
                console.log('[PWA] New service worker controlling this page, reloading...');
                // Debounce to avoid multiple reloads
                if(window.__swReloadScheduled) return; window.__swReloadScheduled = true;
                setTimeout(function(){ location.reload(); }, 300);
            });
        });
    }
    try {
        if(window.navigator.standalone){
            document.addEventListener('click', function(e){
                const a = e.target.closest('a[href^="http"]');
                if(!a) return; const url = new URL(a.href); const same = url.host === location.host;
                if(!same){ e.preventDefault(); window.open(a.href, '_blank'); }
            });
        }
    } catch(_){}
})();

// ================== Enhanced PWA Installation Prompt Handler ==================
(function(){
    let deferredPrompt;
    let isInstallPromptShown = false;
    
    // Handle install prompt for Chrome/Android
    window.addEventListener('beforeinstallprompt', (e) => {
        console.log('[PWA] Install prompt available');
        e.preventDefault();
        deferredPrompt = e;
        showInstallBanner();
    });
    
    // Handle successful installation
    window.addEventListener('appinstalled', (e) => {
        console.log('[PWA] App installed successfully');
        hideInstallBanner();
        deferredPrompt = null;
        showToast('應用程式已成功安裝！', 'success');
    });
    
    // Show install banner for supported devices
    function showInstallBanner() {
        // Don't show if already installed or already shown
        if (isAppInstalled() || isInstallPromptShown) return;
        
        isInstallPromptShown = true;
        
        // Create install banner
        const banner = document.createElement('div');
        banner.id = 'pwa-install-banner';
        banner.className = 'pwa-install-banner';
        banner.innerHTML = `
            <div class="pwa-install-content">
                <img src="/static/img/main_visual.png" alt="App Icon" class="pwa-install-icon">
                <div class="pwa-install-text">
                    <h6>安裝應用程式</h6>
                    <p>在您的裝置上安裝咖啡廳服務生網站，享受更好的使用體驗</p>
                </div>
                <div class="pwa-install-actions">
                    <button id="pwa-install-btn" class="btn btn-primary btn-sm">安裝</button>
                    <button id="pwa-install-dismiss" class="btn btn-secondary btn-sm">稍後</button>
                </div>
            </div>
        `;
        
        // Add styles
        if (!document.getElementById('pwa-install-styles')) {
            const styles = document.createElement('style');
            styles.id = 'pwa-install-styles';
            styles.textContent = `
                .pwa-install-banner {
                    position: fixed;
                    bottom: calc(20px + env(safe-area-inset-bottom, 0px));
                    left: 20px;
                    right: 20px;
                    background: #fff;
                    border-radius: 12px;
                    box-shadow: 0 8px 32px rgba(0,0,0,0.15);
                    z-index: 9999;
                    animation: slideUp 0.3s ease-out;
                    max-width: 400px;
                    margin: 0 auto;
                }
                .pwa-install-content {
                    display: flex;
                    align-items: center;
                    padding: 16px;
                    gap: 12px;
                }
                .pwa-install-icon {
                    width: 48px;
                    height: 48px;
                    border-radius: 10px;
                    flex-shrink: 0;
                }
                .pwa-install-text {
                    flex: 1;
                    min-width: 0;
                }
                .pwa-install-text h6 {
                    margin: 0 0 4px 0;
                    font-size: 0.95rem;
                    font-weight: 600;
                    color: #2f3136;
                }
                .pwa-install-text p {
                    margin: 0;
                    font-size: 0.8rem;
                    color: #666;
                    line-height: 1.3;
                }
                .pwa-install-actions {
                    display: flex;
                    flex-direction: column;
                    gap: 6px;
                    flex-shrink: 0;
                }
                .pwa-install-actions .btn {
                    font-size: 0.8rem;
                    padding: 6px 12px;
                    border-radius: 6px;
                    min-width: 60px;
                }
                @keyframes slideUp {
                    from { transform: translateY(100%); opacity: 0; }
                    to { transform: translateY(0); opacity: 1; }
                }
                @media (max-width: 480px) {
                    .pwa-install-banner { left: 10px; right: 10px; }
                    .pwa-install-content { padding: 12px; gap: 10px; }
                    .pwa-install-text h6 { font-size: 0.9rem; }
                    .pwa-install-text p { font-size: 0.75rem; }
                }
            `;
            document.head.appendChild(styles);
        }
        
        document.body.appendChild(banner);
        
        // Handle install button click
        document.getElementById('pwa-install-btn').addEventListener('click', async () => {
            if (deferredPrompt) {
                deferredPrompt.prompt();
                const { outcome } = await deferredPrompt.userChoice;
                console.log('[PWA] Install prompt outcome:', outcome);
                deferredPrompt = null;
            } else {
                // Show iOS install instructions or other fallback
                showIOSInstallInstructions();
            }
            hideInstallBanner();
        });
        
        // Handle dismiss button
        document.getElementById('pwa-install-dismiss').addEventListener('click', () => {
            hideInstallBanner();
            // Remember user dismissed (don't show again this session)
            sessionStorage.setItem('pwaInstallDismissed', 'true');
        });
    }
    
    // Hide install banner
    function hideInstallBanner() {
        const banner = document.getElementById('pwa-install-banner');
        if (banner) {
            banner.style.animation = 'slideUp 0.3s ease-out reverse';
            setTimeout(() => banner.remove(), 300);
        }
    }
    
    // Check if app is already installed
    function isAppInstalled() {
        // PWA standalone mode
        if (window.matchMedia('(display-mode: standalone)').matches) return true;
        // iOS standalone
        if (window.navigator.standalone) return true;
        // Android/Chrome installed
        if (document.referrer.includes('android-app://')) return true;
        return false;
    }
    
    // Show iOS install instructions
    function showIOSInstallInstructions() {
        // Only show on iOS Safari
        const isIOS = /iPad|iPhone|iPod/.test(navigator.userAgent);
        const isInStandaloneMode = window.navigator.standalone;
        
        if (isIOS && !isInStandaloneMode) {
            showToast('在 Safari 中開啟此網站，然後點選分享按鈕 → 加入主畫面來安裝應用程式', 'info', 8000);
        }
    }
    
    // Utility: Show toast message
    function showToast(message, type = 'info', duration = 3000) {
        const toast = document.createElement('div');
        toast.className = `alert alert-${type} position-fixed`;
        toast.style.cssText = `
            top: 20px; right: 20px; z-index: 10000; 
            max-width: 300px; animation: fadeIn 0.3s ease-out;
            box-shadow: 0 4px 12px rgba(0,0,0,0.15);
        `;
        toast.textContent = message;
        
        document.body.appendChild(toast);
        setTimeout(() => {
            toast.style.animation = 'fadeOut 0.3s ease-out';
            setTimeout(() => toast.remove(), 300);
        }, duration);
    }
    
    // Auto-show install prompt after some time (if not dismissed)
    setTimeout(() => {
        if (deferredPrompt && !isAppInstalled() && !sessionStorage.getItem('pwaInstallDismissed')) {
            showInstallBanner();
        }
    }, 5000);
})();
// ======================================================================================

// ================== New Unified Navigation Controller (2025-08 Refactor) ==================
// NOTE: Transitional phase: new system targets .site-nav markup; old glass-nav logic kept above until full removal after verification.
(function(){
    if(typeof window === 'undefined') return;
    const SEL = {
        root: '.site-nav',
        hamburger: '#navHamburger',
        drawer: '#mobileNavDrawer',
        backdrop: '.nav-backdrop',
        desktopGroups: '.nav-item.nav-has-children',
        desktopToggleBtn: '.nav-item.nav-has-children > .nav-toggle-btn, .nav-item.nav-has-children > .nav-link.nav-toggle-btn',
        drawerGroup: '.drawer-group',
    drawerToggle: '.drawer-group > .drawer-toggle'
    };
    function ready(fn){ if(document.readyState!=='loading') fn(); else document.addEventListener('DOMContentLoaded', fn); }
    function isDesktop(){ return window.matchMedia('(min-width: 992px)').matches; }
    function q(sel, ctx=document){ return ctx.querySelector(sel); }
    function qa(sel, ctx=document){ return Array.from(ctx.querySelectorAll(sel)); }

    class UnifiedNav {
        constructor(){
            this.nav = q(SEL.root);
            if(!this.nav) return;
            this.hamburger = q(SEL.hamburger);
            this.drawer = q(SEL.drawer);
            this.backdrop = q(SEL.backdrop);
            this.overflowContainer = this.nav.querySelector('.nav-overflow');
            this.overflowMenu = this.overflowContainer ? this.overflowContainer.querySelector('.nav-dropdown') : null;
            this.navRootList = this.nav.querySelector('[data-nav-root]');
            this.focusTrapBound = false;
            this.lastFocus = null;
            this.init();
        }
        init(){
            this.bindDesktopMenus();
            this.bindDrawer();
            this.bindDrawerGroups();
            this.handleResize();
            window.addEventListener('resize', ()=>{ this.handleResize(); this.realignOpenDropdowns(); });
            document.addEventListener('keydown', e=>{ if(e.key==='Escape'){ if(this.drawerOpen()) this.closeDrawer(); else this.closeAllDesktop(); }});
            window.newNavDebug = ()=>this.debug();
            // Overflow 處理
            this.computeOverflow = debounce(()=> this.handleOverflow(), 120);
            window.addEventListener('resize', this.computeOverflow);
            document.addEventListener('DOMContentLoaded', ()=> this.computeOverflow());
            // 延遲再跑一次避免字型/圖示載入改變寬度
            window.addEventListener('load', ()=> setTimeout(()=> this.computeOverflow(), 250));
        }
        bindDesktopMenus(){
            qa(SEL.desktopGroups, this.nav).forEach(li=>{
                const toggle = li.querySelector('button.nav-toggle-btn, .nav-toggle-btn');
                if(!toggle) return;
                toggle.addEventListener('click', e=>{ e.preventDefault(); e.stopPropagation(); const open = li.classList.contains('open'); this.closeAllDesktop(); if(!open){ li.classList.add('open'); toggle.setAttribute('aria-expanded','true'); this.alignDropdownToToggle(li); } });
                li.addEventListener('mouseenter', ()=>{ if(!isDesktop()) return; this.openDesktopHover(li); });
                li.addEventListener('mouseleave', ()=>{ if(!isDesktop()) return; this.closeDesktopHoverDelayed(li); });
            });
            document.addEventListener('click', e=>{ if(!isDesktop()) return; if(!e.target.closest(SEL.desktopGroups)) this.closeAllDesktop(); }, { capture:true });
        }
        openDesktopHover(li){
            clearTimeout(li._hoverTimer);
            li._hoverTimer = setTimeout(()=>{
                this.closeAllDesktop();
                li.classList.add('open');
                const t=li.querySelector('.nav-toggle-btn'); t&&t.setAttribute('aria-expanded','true');
                // 強制重新計算 dropdown 溢位對齊
                const dd = li.querySelector('.nav-dropdown');
                if(dd){
                    dd.removeAttribute('data-align-fix');
                    // 先水平對齊到切換按鈕下方
                    this.alignDropdownToToggle(li);
                    // 再檢查右緣溢出，必要時改為靠右
                    const rect = dd.getBoundingClientRect();
                    if(rect.right > (window.innerWidth - 8)){
                        dd.setAttribute('data-align-fix','right');
                        dd.style.left = '';
                        dd.style.right = '0px';
                    }
                }
            }, 80);
        }
        closeDesktopHoverDelayed(li){
            clearTimeout(li._hoverTimer);
            li._hoverTimer = setTimeout(()=>{
                // 若游標仍在 dropdown 內，不關閉
                const dd = li.querySelector('.nav-dropdown');
                if(dd){ const over = dd.matches(':hover') || (li.querySelector('.nav-toggle-btn')?.matches(':hover')); if(over){ return; } }
                li.classList.remove('open');
                const t=li.querySelector('.nav-toggle-btn'); t&&t.setAttribute('aria-expanded','false');
            }, 220);
        }
        closeAllDesktop(){ qa(SEL.desktopGroups, this.nav).forEach(li=>{ li.classList.remove('open'); const t=li.querySelector('.nav-toggle-btn'); t&&t.setAttribute('aria-expanded','false'); const dd=li.querySelector('.nav-dropdown'); if(dd){ dd.style.left=''; dd.style.right=''; dd.removeAttribute('data-align-fix'); } }); }
        alignDropdownToToggle(li){
            if(!isDesktop()) return;
            const toggle = li.querySelector('button.nav-toggle-btn, .nav-toggle-btn');
            const dd = li.querySelector('.nav-dropdown');
            if(!toggle || !dd) return;
            // 基於 li 的定位，將 dropdown 的左邊界對齊 toggle 左邊界
            try {
                const liRect = li.getBoundingClientRect();
                const tRect = toggle.getBoundingClientRect();
                const offsetLeft = Math.max(0, Math.round(tRect.left - liRect.left));
                dd.style.right = '';
                dd.style.left = offsetLeft + 'px';
                // 若父項是最後一個或帶有 nav-dropdown-end，JS 也遵循 CSS 的靠右策略
                if(dd.classList.contains('nav-dropdown-end') || li.matches('.nav-has-children:last-child')){
                    dd.style.left = '';
                    dd.style.right = '0px';
                }
            } catch(_){ /* noop */ }
        }
        realignOpenDropdowns(){ if(!isDesktop()) return; qa(SEL.desktopGroups, this.nav).forEach(li=>{ if(li.classList.contains('open')){ this.alignDropdownToToggle(li); const dd=li.querySelector('.nav-dropdown'); if(dd){ dd.removeAttribute('data-align-fix'); const rect = dd.getBoundingClientRect(); if(rect.right > (window.innerWidth - 8)){ dd.setAttribute('data-align-fix','right'); dd.style.left=''; dd.style.right='0px'; } } } }); }
        bindDrawer(){ if(!this.hamburger || !this.drawer) return; this.hamburger.addEventListener('click', ()=>{ this.drawerOpen()? this.closeDrawer(): this.openDrawer(); }); if(this.backdrop){ this.backdrop.addEventListener('click', ()=>this.closeDrawer()); }
            // Trap focus
            this.drawer.addEventListener('keydown', e=>{ if(e.key!=='Tab') return; const focusables = qa('a[href],button:not([disabled]),[tabindex]:not([tabindex="-1"])', this.drawer); if(!focusables.length) return; const first=focusables[0], last=focusables[focusables.length-1]; if(e.shiftKey && document.activeElement===first){ e.preventDefault(); last.focus(); } else if(!e.shiftKey && document.activeElement===last){ e.preventDefault(); first.focus(); } });
        }
        bindDrawerGroups(){ qa(SEL.drawerGroup, this.drawer||document).forEach(group=>{ const btn = group.querySelector('.drawer-toggle'); const panel = group.querySelector('.drawer-sub'); if(!btn||!panel) return; btn.addEventListener('click', ()=>{ const expanded = btn.getAttribute('aria-expanded')==='true'; this.closeSiblingDrawerGroups(group.parentElement, group); btn.setAttribute('aria-expanded', expanded? 'false':'true'); if(expanded){ panel.hidden=true; } else { panel.hidden=false; } }); }); }
        closeSiblingDrawerGroups(container, current){ if(!container) return; qa(SEL.drawerGroup, container).forEach(g=>{ if(g===current) return; const btn=g.querySelector('.drawer-toggle'); const panel=g.querySelector('.drawer-sub'); if(btn){ btn.setAttribute('aria-expanded','false'); } if(panel){ panel.hidden=true; } }); }
        drawerOpen(){ return this.drawer && this.drawer.classList.contains('open'); }
        openDrawer(){
            if(!this.drawer) return;
            this.lastFocus = document.activeElement;
            this.drawer.classList.add('open');
            this.drawer.setAttribute('aria-hidden','false');
            document.body.classList.add('nav-drawer-open');
            this.hamburger && this.hamburger.classList.add('open');
            this.hamburger && this.hamburger.setAttribute('aria-expanded','true');
            this.backdrop && this.backdrop.classList.add('show');
            setTimeout(()=>{ const f = this.drawer.querySelector('a,button,.drawer-toggle'); f && f.focus(); }, 60);
        }
        closeDrawer(){
            if(!this.drawer) return;
            this.drawer.classList.remove('open');
            this.drawer.setAttribute('aria-hidden','true');
            document.body.classList.remove('nav-drawer-open');
            this.hamburger && this.hamburger.classList.remove('open');
            this.hamburger && this.hamburger.setAttribute('aria-expanded','false');
            this.backdrop && this.backdrop.classList.remove('show');
            if(this.lastFocus) setTimeout(()=>{ try { this.lastFocus.focus(); } catch(_){} }, 120);
        }
        handleResize(){ if(isDesktop() && this.drawerOpen()) this.closeDrawer(); }
        handleOverflow(){
            if(!isDesktop()){
                // 還原所有被移入 overflow 的項目
                if(this.overflowMenu){
                    const restoreItems = Array.from(this.overflowMenu.querySelectorAll('[data-overflow-clone]'));
                    restoreItems.forEach(clone=> clone.remove());
                }
                if(this.overflowContainer){ this.overflowContainer.classList.add('d-none'); }
                return;
            }
            if(!this.navRootList || !this.overflowContainer || !this.overflowMenu) return;
            // 先還原之前的 overflow 項目
            const clones = Array.from(this.overflowMenu.querySelectorAll('[data-overflow-clone]'));
            clones.forEach(c=> c.remove());
            this.overflowContainer.classList.add('d-none');
            this.overflowContainer.classList.remove('open');
            const toggleBtn = this.overflowContainer.querySelector('.nav-toggle-btn');
            if(toggleBtn) toggleBtn.setAttribute('aria-expanded','false');
            // 計算可用空間：只量 nav-primary 可用列寬，避免品牌/使用者區域干擾
            const primary = this.nav.querySelector('.nav-primary');
            const primaryRect = primary ? primary.getBoundingClientRect() : null;
            let available = primaryRect ? Math.floor(primaryRect.width) - 8 : (this.nav.querySelector('.nav-inner')?.getBoundingClientRect().width || window.innerWidth) - 260;
            if(available < 320) available = 320; // 最低閾值
            // 收集直屬主列項目（排除 overflow 自己）
            const items = Array.from(this.navRootList.children).filter(li=> !li.classList.contains('nav-overflow'));
            // 逐一測量，若超出 available 則移入 overflow
            let used = 0;
            const overflowed = [];
            items.forEach((li, idx)=>{
                li.classList.remove('d-none');
                const w = li.getBoundingClientRect().width;
                // 規則：第一個主要項（通常為首頁）保留
                if(idx === 0){ used += w; return; }
                if(used + w > available){
                    overflowed.push(li);
                } else {
                    used += w;
                }
            });
            if(!overflowed.length){
                // 沒有溢出
                return;
            }
            // helper：建立 dropdown-item 並嘗試複製圖示
            const createOverflowItem = (srcAnchor)=>{
                const a = document.createElement('a');
                a.setAttribute('role','menuitem');
                a.className = 'dropdown-item';
                a.href = srcAnchor.getAttribute('href') || '#';
                // 複製第一個非 angle 的 icon（若有）
                const icon = srcAnchor.querySelector('i.fas, i.fab, i.fa-solid, i.fa-regular, i.fa-brands');
                if(icon && !icon.classList.contains('angle')){
                    a.appendChild(icon.cloneNode(true));
                }
                const label = document.createElement('span');
                label.textContent = (srcAnchor.textContent || '').replace(/\s*更多\s*$/,'').trim();
                a.appendChild(label);
                a.dataset.overflowClone = '1';
                if(srcAnchor.classList.contains('active')) a.classList.add('active');
                return a;
            };
            // 將 overflowed 生成 clone 放入 overflowMenu；群組展平
            overflowed.forEach((li, index)=>{
                const isGroup = li.classList.contains('nav-has-children');
                if(isGroup){
                    const toggle = li.querySelector('button.nav-toggle-btn, .nav-toggle-btn');
                    const panel = li.querySelector('.nav-dropdown');
                    if(toggle && panel){
                        // 區段標題
                        const sec = document.createElement('div');
                        sec.className = 'dropdown-section small text-muted fw-semibold mb-2';
                        // 嘗試複製主 icon
                        const tIcon = toggle.querySelector('i.fas, i.fab, i.fa-solid, i.fa-regular, i.fa-brands');
                        if(tIcon && !tIcon.classList.contains('angle')){
                            sec.appendChild(tIcon.cloneNode(true));
                            sec.appendChild(document.createTextNode(' '));
                        }
                        const title = (toggle.textContent || '').replace(/\s*\u89D2\s*$/,'').replace(/\s*\u4E0B\s*$/,'').trim();
                        sec.appendChild(document.createTextNode(title || '群組'));
                        sec.dataset.overflowClone = '1';
                        this.overflowMenu.appendChild(sec);
                        // 子項目
                        const subLinks = Array.from(panel.querySelectorAll('a.dropdown-item[href]'));
                        subLinks.forEach((sub)=>{
                            const a = document.createElement('a');
                            a.setAttribute('role','menuitem');
                            a.className = 'dropdown-item';
                            a.href = sub.getAttribute('href');
                            a.innerHTML = sub.innerHTML; // 保留圖示與樣式
                            a.dataset.overflowClone = '1';
                            if(sub.classList.contains('active')) a.classList.add('active');
                            this.overflowMenu.appendChild(a);
                        });
                        // 區隔線（若後續還有內容）
                        if(index !== overflowed.length - 1){
                            const hr = document.createElement('hr');
                            hr.className = 'dropdown-sep';
                            hr.dataset.overflowClone = '1';
                            this.overflowMenu.appendChild(hr);
                        }
                    } else {
                        // 後備：若無 panel 則退化為主連結（若有）
                        const mainLink = li.querySelector('a.nav-link[href]');
                        if(mainLink){ this.overflowMenu.appendChild(createOverflowItem(mainLink)); }
                    }
                } else {
                    const mainLink = li.querySelector('a.nav-link[href]') || li.querySelector('a[href]');
                    if(mainLink){ this.overflowMenu.appendChild(createOverflowItem(mainLink)); }
                }
                // 隱藏原本 li
                li.classList.add('d-none');
            });
            // 顯示 overflow 容器並更新 badge (可選：顯示數量）
            this.overflowContainer.classList.remove('d-none');
            // Badge (僅在超過 2 個時顯示)
            let badge = this.overflowContainer.querySelector('.nav-overflow-badge');
            if(overflowed.length > 2){
                if(!badge){
                    badge = document.createElement('span');
                    badge.className = 'nav-overflow-badge';
                    this.overflowContainer.appendChild(badge);
                }
                badge.textContent = overflowed.length;
            } else if(badge){ badge.remove(); }
        }
        debug(){ return { desktop:isDesktop(), drawer:this.drawerOpen(), openDesktop: qa('.nav-item.nav-has-children.open', this.nav).map(li=>li.dataset.navGroup), openDrawerGroups: qa('.drawer-group .drawer-toggle[aria-expanded="true"]', this.drawer||document).map(btn=>btn.textContent.trim()) }; }
    }
    ready(()=> new UnifiedNav());
})();
// ======================================================================================
