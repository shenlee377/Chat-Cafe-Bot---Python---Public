let polling=true; let timer=null;
function updateStatus(st){
  const box=document.getElementById('statusBox');
  if(st==='paid'){
    box.className='status success';
    box.textContent='付款成功';
    setTimeout(()=>{window.location="{{ url_for('icashpay.payment_status', order_no=order_no) }}";},800);
    polling=false; clearInterval(timer);
  }
  else if(st==='failed'){
    box.className='status fail';
    box.textContent='付款失敗';
    polling=false; clearInterval(timer);
  }
  else {
    box.className='status waiting';
    box.textContent='等待付款中...';
  }
}
async function poll(){
  if(!polling) return;
  try{
    const r=await fetch("{{ url_for('icashpay.status_json', order_no=order_no) }}?_=" + Date.now());
    if(r.ok){
      const j=await r.json();
      if(j.ok){ updateStatus(j.status); }
    }
  }catch(e){/* ignore */}
}
function start(){poll(); timer=setInterval(poll, 4000);}
function manualRefresh(){poll();}
function copyPayUrl(){
  const url="{{ pay_url }}";
  navigator.clipboard.writeText(url).then(()=>{
    const m=document.getElementById('copyMsg'); m.style.display='block';
    setTimeout(()=>{m.style.display='none';},2500);
  }).catch(()=>{alert('複製失敗，請手動選取連結。');});
}
(function detectMobile(){
  const ua=navigator.userAgent.toLowerCase();
  if(/iphone|android|ipad|ipod|windows phone/.test(ua)){
    document.getElementById('mobileHint').style.display='block';
  }
})();
start();
