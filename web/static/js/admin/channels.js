// channels.html 專用 JS
// 原本 <script> 內容已搬移至此

document.addEventListener('DOMContentLoaded', function() {
    loadChannels();
    loadRoles();
});

// ...以下為原本 <script> 內容...
// 自動重試變數
let retryInterval = null;
let retryCount = 0;
let retryCountdown = 0;

// 全局變數以存儲頻道和角色數據
let allChannels = [];
let allRoles = [];
let currentChannelId = null;
let categoriesCache = [];
let currentPermChannel = null;
let currentPermTarget = null; // {id,name,type,allow,deny}

const PERMISSION_DEFS = [
    {name:'VIEW_CHANNEL', bit: 1024, label:'查看頻道'},
    {name:'SEND_MESSAGES', bit: 2048, label:'發送訊息'},
    {name:'MANAGE_MESSAGES', bit: 8192, label:'管理訊息'},
    {name:'EMBED_LINKS', bit: 16384, label:'嵌入連結'},
    {name:'ATTACH_FILES', bit: 32768, label:'附加檔案'},
    {name:'READ_MESSAGE_HISTORY', bit: 65536, label:'查看歷史'},
    {name:'MENTION_EVERYONE', bit: 131072, label:'提及 everyone'},
    {name:'CONNECT', bit: 1048576, label:'連接語音'},
    {name:'SPEAK', bit: 2097152, label:'語音發言'},
    {name:'MUTE_MEMBERS', bit: 4194304, label:'靜音成員'},
    {name:'MOVE_MEMBERS', bit: 16777216, label:'移動成員'}
];

async function loadRoles() {
    try {
    const resp = await fetch('/api/discord/roles', {credentials:'include'});
        if (!resp.ok) return;
        const data = await resp.json();
        const roles = Array.isArray(data.roles) ? data.roles : (Array.isArray(data) ? data : []);
        allRoles = roles;
        updateRoleSelect();
    } catch (e) { console.warn('loadRoles failed', e); }
}

function updateRoleSelect() {
    const sel = document.getElementById('newChannelCategory');
    if (!sel) return;
    // Categories will be appended by loadChannels -> updateCategorySelect
}

async function loadChannels() {
    const container = document.getElementById('channelsContainer');
    if (!container) return;
    container.innerHTML = '<div class="loading-indicator"><i class="fas fa-spinner loading-spinner"></i> 載入頻道中...</div>';
    try {
        const resp = await fetch('/api/discord/channels', {credentials:'include'});
        if (resp.status===401||resp.status===403){
            container.innerHTML = `<div class='service-unavailable'>需要管理員登入 <a href="/auth/login" style="color:#58a6ff;">登入</a></div>`; return;
        }
        if (!resp.ok) throw new Error('取得頻道失敗');
        const channels = await resp.json();
        if (!Array.isArray(channels)) throw new Error('資料格式錯誤');
        allChannels = channels;
        renderChannels(channels, container);
        updateCategorySelect(channels);
    } catch (e) {
        console.error(e);
        container.innerHTML = `<div class="service-unavailable"><i class="fas fa-exclamation-triangle"></i><p>${escapeHtml(e.message)}</p><button class="refresh-btn" onclick="loadChannels()"><i class='fas fa-sync-alt'></i> 重試</button></div>`;
    }
}

function renderChannels(channels, container) {
    const categories = channels.filter(c=>c.type===4); // 4 = category
    const nonCategorized = channels.filter(c=>c.type!==4 && !c.parent_id);
    const byParent = {};
    channels.forEach(ch=>{ if (ch.parent_id) { (byParent[ch.parent_id] ||= []).push(ch); }});
    container.innerHTML='';
    categories.sort((a,b)=>a.position-b.position).forEach(cat=>{
        const wrap = document.createElement('div');
        wrap.className='category-wrapper';
        wrap.innerHTML = `<div class='category-header'><span class='channel-toggle' data-cat='${cat.id}'><i class='fas fa-folder-open'></i> ${escapeHtml(cat.name)}</span><div class='channel-actions'><button class='action-btn' onclick="createChannelInCategory('${cat.id}')" title='在此分類新增'><i class='fas fa-plus'></i></button></div></div><div class='channel-children' id='cat-${cat.id}'></div>`;
        container.appendChild(wrap);
        const children = (byParent[cat.id]||[]).sort((a,b)=>a.position-b.position);
        const childWrap = wrap.querySelector('#cat-'+cat.id);
        children.forEach(ch=> childWrap.appendChild(channelRow(ch)) );
    });
    if (nonCategorized.length) {
        const wrap = document.createElement('div');
        wrap.className='category-wrapper';
        wrap.innerHTML = `<div class='category-header'><span><i class='fas fa-folder'></i> 無分類</span></div><div class='channel-children'></div>`;
        container.appendChild(wrap);
        const childWrap = wrap.querySelector('.channel-children');
        nonCategorized.sort((a,b)=>a.position-b.position).forEach(ch=> childWrap.appendChild(channelRow(ch)) );
    }
}

function channelRow(ch) {
        const div = document.createElement('div');
        div.className='channel-item';
        const icon = ch.type===2 ? 'fa-volume-up' : 'fa-hashtag';
        div.innerHTML = `<span class='channel-icon'><i class='fas ${icon}'></i></span><span class='channel-name'>${escapeHtml(ch.name)}</span><div class='channel-actions'>
                <button class='action-btn' title='權限' onclick="managePermissions('${ch.id}')"><i class='fas fa-shield-alt'></i></button>
                <button class='action-btn' title='編輯名稱' onclick="editChannel('${ch.id}')"><i class='fas fa-edit'></i></button>
                <button class='action-btn' title='刪除' onclick="deleteChannel('${ch.id}','${escapeHtml(ch.name)}')"><i class='fas fa-trash'></i></button>
            </div>`;
        return div;
}

function escapeHtml(str){
    if(str==null) return '';
    return String(str).replace(/[&<>"]/g,s=>({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;"}[s]));
}

function updateCategorySelect(channels){
    const sel = document.getElementById('newChannelCategory');
    if(!sel) return;
    const categories = channels.filter(c=>c.type===4).sort((a,b)=>a.position-b.position);
    // keep first option
    sel.querySelectorAll('option:not(:first-child)').forEach(o=>o.remove());
    categories.forEach(c=>{
        const opt = document.createElement('option');
        opt.value = c.id; opt.textContent = c.name; sel.appendChild(opt);
    });
    categoriesCache = categories;
}

function showCreateChannelModal(){
    document.getElementById('createChannelModal').style.display='block';
}
function closeCreateModal(){
    document.getElementById('createChannelModal').style.display='none';
    document.getElementById('newChannelName').value='';
}
function createChannelInCategory(catId){
    showCreateChannelModal();
    const sel = document.getElementById('newChannelCategory');
    if (sel) sel.value = catId;
}

async function createChannel(){
    const nameInput = document.getElementById('newChannelName');
    const typeSel = document.getElementById('newChannelType');
    const catSel = document.getElementById('newChannelCategory');
    const name = nameInput.value.trim();
    if(!name) { alert('頻道名稱不得為空'); return; }
    try {
        const payload = { name, type: parseInt(typeSel.value) };
        if (catSel.value) payload.parent_id = catSel.value;
        const resp = await fetch('/api/channels', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(payload)});
        if(!resp.ok) throw new Error('建立頻道失敗');
        closeCreateModal();
        loadChannels();
    } catch(e) { alert(e.message); }
}

async function editChannel(channelId){
    const ch = allChannels.find(c=>c.id===channelId);
    if(!ch) return alert('找不到頻道');
    const newName = prompt('輸入新的頻道名稱', ch.name);
    if(newName==null) return; // cancel
    if(!newName.trim()) return alert('名稱不得為空');
    try {
        const resp = await fetch(`/api/channels/${channelId}`, {method:'PUT', headers:{'Content-Type':'application/json'}, body: JSON.stringify({name: newName.trim()})});
        if(!resp.ok) throw new Error('更新失敗');
        loadChannels();
    } catch(e){ alert(e.message); }
}

async function deleteChannel(channelId, channelName){
    if(!confirm(`確定刪除頻道 "${channelName}" ?`)) return;
    try {
        const resp = await fetch(`/api/channels/${channelId}`, {method:'DELETE'});
        if(!resp.ok) throw new Error('刪除失敗');
        loadChannels();
    } catch(e){ alert(e.message); }
}

// 暴露到全域
Object.assign(window, { loadChannels, showCreateChannelModal, closeCreateModal, createChannel, editChannel, deleteChannel });
// ===== 權限覆寫管理 =====
function closePermsModal(){
    const m = document.getElementById('channelPermsModal');
    if(m) m.style.display='none';
    currentPermChannel=null; currentPermTarget=null;
    const body = document.getElementById('permTableBody'); if(body) body.innerHTML='';
    const editor = document.getElementById('permissionEditor'); if(editor) editor.style.display='none';
}
async function managePermissions(channelId){
    currentPermChannel = channelId;
    const modal = document.getElementById('channelPermsModal');
    if(modal) modal.style.display='block';
    const ch = allChannels.find(c=>c.id===channelId);
    const titleSpan = document.getElementById('permChannelName'); if(titleSpan) titleSpan.textContent = ch? ch.name : channelId;
    const sel = document.getElementById('permRoleSelect');
    if(sel){
        sel.innerHTML='';
        allRoles.forEach(r=>{ const o=document.createElement('option'); o.value=r.id; o.textContent=r.name; sel.appendChild(o); });
    }
    await loadExistingTargets();
}
async function loadExistingTargets(){
    const loading = document.getElementById('permsLoading'); if(loading) loading.style.display='flex';
    try {
        const resp = await fetch(`/api/channels/${currentPermChannel}`);
        if(!resp.ok) throw new Error('載入頻道詳情失敗');
        const data = await resp.json();
        const listDiv = document.getElementById('currentTargets');
        if(listDiv){
            listDiv.innerHTML='<h4 style="margin-top:0;">現有覆寫</h4>';
            const overwrites = data.permission_overwrites || data.permission_overwrites_info || [];
            if(!overwrites.length) listDiv.innerHTML += '<div class="small-note">目前無覆寫</div>';
            overwrites.forEach(ow=>{
                const targetId = ow.id || (ow.target && ow.target.id);
                const allow = parseInt(ow.allow || (ow.target && ow.target.allow) || 0);
                const deny = parseInt(ow.deny || (ow.target && ow.target.deny) || 0);
                const type = (ow.type!=null ? ow.type : (ow.target && ow.target.type==='role'?0:1));
                const name = (ow.name || (ow.target && ow.target.name)) || targetId;
                const div = document.createElement('div');
                div.className='permission-item';
                div.innerHTML = `<div class='permission-name'><strong>${escapeHtml(name)}</strong><div style='font-size:12px;color:#888;'>ID: ${targetId}</div></div><button class='permission-btn btn-neutral' onclick="selectPermissionTarget('${targetId}','${escapeHtml(name)}',${type},${allow},${deny})">編輯</button>`;
                listDiv.appendChild(div);
            });
        }
    } catch(e){
        console.error(e);
        const listDiv = document.getElementById('currentTargets'); if(listDiv) listDiv.innerHTML='<div class="permission-item">載入覆寫失敗</div>';
    } finally {
        if(loading) loading.style.display='none';
    }
}
function selectPermissionTarget(id,name,type,allow,deny){
    currentPermTarget = {id,name,type,allow,deny};
    const nm = document.getElementById('permTargetName'); if(nm) nm.textContent=name;
    buildPermissionTable(allow,deny);
    const editor = document.getElementById('permissionEditor'); if(editor) editor.style.display='block';
}
function buildPermissionTable(allow,deny){
    const tbody = document.getElementById('permTableBody'); if(!tbody) return;
    tbody.innerHTML='';
    PERMISSION_DEFS.forEach(p=>{
        const allowed = (allow & p.bit) === p.bit;
        const denied = (deny & p.bit) === p.bit;
        const tr = document.createElement('tr');
        tr.innerHTML = `<td style='padding:4px 4px;'>${p.label}</td>`+
            `<td style='padding:4px 4px;'><button class='permission-btn btn-allow ${allowed?'btn-active':''}' onclick="setPermission('${p.bit}','allow')">允許</button></td>`+
            `<td style='padding:4px 4px;'><button class='permission-btn btn-deny ${denied?'btn-active':''}' onclick="setPermission('${p.bit}','deny')">拒絕</button></td>`+
            `<td style='padding:4px 4px;'><button class='permission-btn btn-neutral ${(!allowed&&!denied)?'btn-active':''}' onclick="setPermission('${p.bit}','neutral')">清除</button></td>`;
        tbody.appendChild(tr);
    });
}
async function setPermission(bitStr, action){
    if(!currentPermTarget) return;
    const bit = parseInt(bitStr);
    try {
        const resp = await fetch(`/api/channels/${currentPermChannel}/permissions`, {method:'PUT', headers:{'Content-Type':'application/json'}, body: JSON.stringify({ id: currentPermTarget.id, type: currentPermTarget.type, permission: bit, action })});
        const data = await resp.json();
        if(!resp.ok || data.error) throw new Error(data.error||'更新失敗');
        await loadExistingTargets();
        const detailsResp = await fetch(`/api/channels/${currentPermChannel}`);
        if(detailsResp.ok){
            const det = await detailsResp.json();
            const overwrites = det.permission_overwrites || det.permission_overwrites_info || [];
            const found = overwrites.find(ow=> (ow.id || (ow.target&&ow.target.id)) == currentPermTarget.id);
            if(found){
                const allow = parseInt(found.allow || (found.target && found.target.allow) || 0);
                const deny = parseInt(found.deny || (found.target && found.target.deny) || 0);
                currentPermTarget.allow=allow; currentPermTarget.deny=deny;
                buildPermissionTable(allow,deny);
            }
        }
    } catch(e){ alert('設定失敗: '+e.message); }
}
function loadTargetPermissions(){
    const sel = document.getElementById('permRoleSelect');
    if(!sel || !sel.value) return alert('請選擇角色');
    selectPermissionTarget(sel.value, sel.options[sel.selectedIndex].textContent, 0, 0, 0);
}
async function removePermissionTarget(){
    if(!currentPermTarget) return;
    if(!confirm(`確定移除 ${currentPermTarget.name} 的覆寫?`)) return;
    const bits = PERMISSION_DEFS.map(p=>p.bit);
    for(const b of bits){
        if( (currentPermTarget.allow & b) || (currentPermTarget.deny & b)){
            await setPermission(String(b),'neutral');
        }
    }
    const editor = document.getElementById('permissionEditor'); if(editor) editor.style.display='none';
    await loadExistingTargets();
}
Object.assign(window, { managePermissions, closePermsModal, loadTargetPermissions, selectPermissionTarget, setPermission, removePermissionTarget });
