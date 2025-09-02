// forgot_password.html 專用 JS
async function requestDiscordReset(){
    const resultEl=document.getElementById('discordResult');
    const discordIdInput=document.getElementById('discordIdInput');
    const discord_id=(discordIdInput.value||'').trim();
    resultEl.textContent='處理中...';
    try{
        const payload = discord_id? {discord_id}: {};
        const resp=await fetch('/api/account/discord-reset', {
            method:'POST',
            headers:{'Content-Type':'application/json'},
            body: JSON.stringify(payload)
        });
        const data=await resp.json();
        if(data.success){
            const mode = data.mode==='discord_id'? '（未登入 Discord ID 模式）' : '';
            resultEl.innerHTML='✅ 臨時密碼已產生並嘗試私訊給您 '+mode+'。<br>若 1 分鐘內未收到，請確認：<br>• 可接受來自伺服器成員的私訊<br>• 未封鎖機器人<br>• 機器人在線';
        }else{
            resultEl.innerHTML='❌ '+(data.message||'操作失敗');
        }
    }catch(e){
        resultEl.textContent='❌ 發送請求時發生錯誤';
    }
}
