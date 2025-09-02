// paypal.html 專用 JS
function setAmount(v){document.getElementById('amount').value=v;}
function validateAmount(){
  const v=parseInt(document.getElementById('amount').value||'0',10);
  if(!v||v<=0){alert('請輸入有效的金額');return false;}
  return true;
}
async function handleSubmit(e){
  e.preventDefault();
  if(!validateAmount()) return false;
  const form = document.getElementById('paypalForm');
  const btn = document.getElementById('submitBtn');
  const msg = document.getElementById('msg');
  msg.style.display='none'; msg.innerHTML='';
  btn.disabled = true;
  const originalText = btn.textContent;
  btn.textContent = '正在建立 PayPal 訂單...';
  try{
    const formData = new FormData(form);
    const res = await fetch(form.action || window.location.href, {
      method: 'POST',
      body: formData,
      headers: { 
        'Accept': 'application/json',
        'X-Requested-With': 'XMLHttpRequest'
      }
    });
    if (!res.ok) {
      const errorText = await res.text().catch(() => `HTTP ${res.status}`);
      throw new Error(`伺服器錯誤 (${res.status}): ${errorText}`);
    }
    let data;
    const contentType = res.headers.get('content-type') || '';
    if (contentType.includes('application/json')) {
      data = await res.json();
      // 檢查是否建立成功並有授權連結
      if (data.ok && data.approval_url) {
        btn.textContent = '正在前往 PayPal...';
        if (data.approval_url.includes('paypal.com')) {
          window.location.href = data.approval_url;
          return false;
        } else {
          throw new Error('安全錯誤：重導向 URL 不是 PayPal 官方域名');
        }
      } else if (data.ok) {
        msg.innerHTML = `<div style=\"color:#ff9500;font-weight:bold;\">⚠️ PayPal 訂單已建立但缺少授權連結</div>`+
          `<div style=\"margin-top:8px;\">訂單 ID: <code style=\"background:#0f0f0f;padding:2px 4px;border-radius:3px;\">${data.id || '未知'}</code></div>`+
          `<div style=\"margin-top:8px;font-size:13px;color:#999;\">請檢查 PayPal API 回應是否包含授權連結</div>`+
          `<details style=\"margin-top:12px;\"><summary style=\"cursor:pointer;color:#ffcc00;\">查看完整回應</summary><pre style=\"background:#0f0f0f;padding:8px;border-radius:4px;overflow:auto;font-size:12px;margin-top:4px;\">${JSON.stringify(data, null, 2)}</pre></details>`;
        msg.style.display='block';
      } else {
        const errorMsg = data.message || data.error || data.error_description || '建立 PayPal 付款失敗';
        msg.innerHTML = `<div style=\"color:#ff6b6b;\">❌ ${errorMsg}</div>`;
        msg.style.display='block';
      }
    } else {
      btn.disabled = false;
      btn.textContent = originalText;
      form.onsubmit = null;
      form.removeAttribute('onsubmit');
      form.submit();
      return false;
    }
  }catch(err){
    msg.innerHTML = `<div style=\"color:#ff6b6b;\">❌ 付款處理失敗</div>`+
      `<div style=\"margin-top:8px;font-size:13px;color:#ccc;\">${err.message}</div>`+
      `<div style=\"margin-top:8px;font-size:12px;color:#999;\">請檢查網路連線或稍後再試。如問題持續，請聯絡管理員。</div>`;
    msg.style.display='block';
  }finally{
    btn.disabled = false;
    btn.textContent = originalText;
  }
  return false;
}
