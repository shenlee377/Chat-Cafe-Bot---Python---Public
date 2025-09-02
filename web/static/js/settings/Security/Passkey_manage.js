// Passkey management (rename & delete & dynamic refresh)
(function(){
  const table = document.getElementById('passkey-table');
  const msgEl = document.getElementById('pk-msg');
  function setMsg(t, ok){ if(!msgEl) return; msgEl.textContent=t; msgEl.style.color = ok==null?'' : (ok?'lime':'#dc3545'); }

  async function api(path, data){
    const r = await fetch('/passkey/'+path,{method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(data||{})});
    return await r.json();
  }
  async function refresh(){
    try {
      const r = await fetch('/passkey/list');
      const j = await r.json();
      if(!j.passkeys) return;
      const tbody = table.querySelector('tbody');
      tbody.innerHTML = '';
      for(const pk of j.passkeys){
        const tr = document.createElement('tr');
        tr.innerHTML = `
          <td class="small"><span class="pk-label" data-id="${pk.credential_id}">${pk.label||'（未命名）'}</span></td>
          <td class="small text-monospace" style="max-width:200px;overflow:hidden;text-overflow:ellipsis;" title="${pk.credential_id}">${pk.credential_id}</td>
          <td class="small">${(pk.registered_at||'').substring(0,19).replace('T',' ')}</td>
          <td class="small">${(pk.last_auth_at||'-').substring(0,19).replace('T',' ')}</td>
          <td class="small">${pk.sign_count||0}</td>
          <td class="small text-nowrap">
            <button class="btn btn-xs btn-outline-secondary pk-rename" data-id="${pk.credential_id}">重新命名</button>
            <button class="btn btn-xs btn-outline-danger pk-delete" data-id="${pk.credential_id}">刪除</button>
          </td>`;
        tbody.appendChild(tr);
      }
    } catch(e){ setMsg('刷新失敗: '+e,false); }
  }
  function onClick(e){
    const btn = e.target.closest('button'); if(!btn) return;
    if(btn.classList.contains('pk-rename')){
      const id = btn.dataset.id; const label = prompt('輸入新的名稱 (可留空還原)：'); if(label===null) return;
      api('rename',{credential_id:id,label}).then(j=>{ if(j.renamed){ setMsg('已更新名稱',true); refresh(); } else setMsg(j.error||'更新失敗',false); });
    } else if(btn.classList.contains('pk-delete')){
      const id = btn.dataset.id; if(!confirm('確定刪除此 Passkey?')) return;
      api('delete',{credential_id:id}).then(j=>{ if(j.deleted){ setMsg('已刪除',true); refresh(); } else setMsg(j.error||'刪除失敗',false); });
    }
  }
  if(table){ table.addEventListener('click', onClick); }
})();
