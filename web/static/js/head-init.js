/* head-init.js
 * Consolidated early head inline scripts migrated from base.html
 * - Font Awesome fallback loader
 * - Backdrop-filter capability detection
 * - PWA (standalone) display-mode detection
 */
(function(){
  // Backdrop-filter support detection (adds .no-backdrop if unsupported)
  try {
    var supports = (typeof CSS!== 'undefined' && (CSS.supports('backdrop-filter','blur(8px)') || CSS.supports('-webkit-backdrop-filter','blur(8px)')));
    if(!supports){ document.documentElement.classList.add('no-backdrop'); }
  } catch(e){ document.documentElement.classList.add('no-backdrop'); }

  // PWA standalone detection (add class early for CSS safe-area adjustments)
  try {
    if(window.matchMedia && window.matchMedia('(display-mode: standalone)').matches){
      document.documentElement.classList.add('pwa-standalone');
      
      // Enhanced iPad PWA detection for iPadOS 26+ compatibility
      var userAgent = navigator.userAgent || navigator.vendor || window.opera;
      var isIPad = /iPad|Macintosh/i.test(userAgent) && 'ontouchend' in document;
      var screenWidth = screen.width;
      var screenHeight = screen.height;
      var isTabletSize = (screenWidth >= 768 && screenWidth <= 1024) || (screenHeight >= 768 && screenHeight <= 1024);
      
      if (isIPad || isTabletSize) {
        document.documentElement.classList.add('pwa-ipad');
        
        // Dynamic safe area detection for iPadOS 26+
        var checkSafeArea = function() {
          var safeTop = getComputedStyle(document.documentElement).getPropertyValue('--safe-top') || '0px';
          var safeTopValue = parseInt(safeTop) || 0;
          
          // If safe area is detected as 0 or very small, apply fallback
          if (safeTopValue < 20) {
            document.documentElement.style.setProperty('--safe-top-fallback', '28px');
            document.documentElement.classList.add('safe-area-fallback');
          }
        };
        
        // Check after DOM is ready
        if (document.readyState === 'loading') {
          document.addEventListener('DOMContentLoaded', checkSafeArea);
        } else {
          checkSafeArea();
        }
      }
    }
  } catch(_){}

  // Font Awesome fallback loader (migrated)
  function faLoaded(){
    try {
      var probe=document.createElement('i');
      probe.className='fas fa-home';
      probe.style.cssText='position:absolute;left:-9999px;top:-9999px;';
      document.body.appendChild(probe);
      var fam = getComputedStyle(probe).fontFamily || '';
      var w = probe.getBoundingClientRect().width;
      document.body.removeChild(probe);
      return /Font Awesome/i.test(fam) && w > 0;
    } catch(e){ return false; }
  }
  function loadFallback(){
    if(document.getElementById('fa-fallback')) return;
    var link=document.createElement('link');
    link.id='fa-fallback';
    link.rel='stylesheet';
    link.href='https://cdn.jsdelivr.net/npm/@fortawesome/fontawesome-free@6.5.2/css/all.min.css';
    document.head.appendChild(link);
  }
  window.addEventListener('load', function(){ setTimeout(function(){ if(!faLoaded()) loadFallback(); }, 900); });
})();
