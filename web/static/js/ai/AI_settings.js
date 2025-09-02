function _isJson(r){ const ct = (r.headers.get('content-type')||'').toLowerCase(); return ct.includes('application/json'); }
async function jsonGet(url){
  const r = await fetch(url, {
    credentials:'include',
    headers:{ 'Accept':'application/json', 'X-Requested-With':'XMLHttpRequest' }
  });
  if(!r.ok) throw new Error(`HTTP ${r.status}`);
  if(!_isJson(r)) throw new Error('non-json');
  return r.json();
}
async function jsonPost(url, body){
  const r = await fetch(url,{
    method:'POST',
    headers:{'Content-Type':'application/json','Accept':'application/json','X-Requested-With':'XMLHttpRequest'},
    credentials:'include',
    body:JSON.stringify(body||{})
  });
  if(!r.ok) throw new Error(`HTTP ${r.status}`);
  if(!_isJson(r)) throw new Error('non-json');
  return r.json();
}

function setVal(id, v){ const el=document.getElementById(id); if(!el) return; if(el.type==='checkbox') el.checked=!!v; else el.value = (v??''); }
function getVal(id){ const el=document.getElementById(id); if(!el) return null; return (el.type==='checkbox')? el.checked : (el.value||''); }

async function loadAll(){
  // 先載入使用者偏好（所有登入者皆可）
  try{
    const prefs = await jsonGet('/ai/api/prefs');
    setVal('system_prompt', prefs.system_prompt);
    setVal('style', prefs.style);
    setVal('auto_thread', prefs.auto_thread);
    setVal('reply_mode', prefs.reply_mode);
  }catch(e){ console.error(e); alert('載入偏好失敗'); }

  // 其次載入全域設定（僅管理員可見），失敗則隱藏區塊
  try{
    const settings = await jsonGet('/ai/api/settings');
    setVal('enabled', settings.enabled);
    setVal('cf_model', settings.cf_model);
    setVal('fallback_models', (settings.fallback_models||[]).join(','));
    setVal('max_tokens', settings.max_tokens);
    setVal('temperature', settings.temperature);
    setVal('mongo_history', settings.mongo_history);
    setVal('r2_archive', settings.r2_archive);
  }catch(e){
    console.warn('無法取得全域設定（可能不是管理員或未登入）', e);
    const adminCard = document.getElementById('ai-admin');
    if(adminCard){ adminCard.style.display = 'none'; }
  }
}

async function saveSettings(){
  try{
    const payload = {
      enabled: getVal('enabled'),
      cf_model: getVal('cf_model')||null,
      fallback_models: (getVal('fallback_models')||'').split(',').map(s=>s.trim()).filter(Boolean),
      max_tokens: Number(getVal('max_tokens')||800),
      temperature: Number(getVal('temperature')||0.6),
      mongo_history: getVal('mongo_history'),
      r2_archive: getVal('r2_archive'),
    };
    const res = await jsonPost('/ai/api/settings', payload);
    document.getElementById('save-settings-msg').textContent = '已儲存';
    setTimeout(()=>document.getElementById('save-settings-msg').textContent='', 1800);
  }catch(e){ console.error(e); alert('儲存失敗'); }
}

async function savePrefs(){
  try{
    const payload = {
      system_prompt: getVal('system_prompt'),
      style: getVal('style'),
      auto_thread: getVal('auto_thread'),
      reply_mode: getVal('reply_mode'),
    };
    const res = await jsonPost('/ai/api/prefs', payload);
    document.getElementById('save-prefs-msg').textContent = '已儲存';
    setTimeout(()=>document.getElementById('save-prefs-msg').textContent='', 1800);
  }catch(e){ console.error(e); alert('儲存失敗'); }
}

window.addEventListener('DOMContentLoaded', ()=>{
  loadAll();
  document.getElementById('save-settings')?.addEventListener('click', saveSettings);
  document.getElementById('save-prefs')?.addEventListener('click', savePrefs);
});
