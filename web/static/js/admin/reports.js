// reports.html 專用 JS - 舉報管理互動邏輯

let currentReportId = null;
let currentReportData = null;
let evidencesCache = [];

document.addEventListener('DOMContentLoaded', () => {
    setupFilterHandlers();
});

function setupFilterHandlers() {
    const applyFiltersBtn = document.getElementById('apply-filters');
    const resetFiltersBtn = document.getElementById('reset-filters');
    if (applyFiltersBtn) applyFiltersBtn.addEventListener('click', applyFilters);
    if (resetFiltersBtn) resetFiltersBtn.addEventListener('click', resetFilters);
}

function applyFilters() {
    const status = document.getElementById('status-filter').value.trim();
    const type = document.getElementById('type-filter').value.trim();
    const from = document.getElementById('date-from').value.trim();
    const to = document.getElementById('date-to').value.trim();
    const search = document.getElementById('search-filter').value.trim();
    const params = new URLSearchParams();
    if (status) params.append('status', status);
    if (type) params.append('type', type);
    if (from) params.append('from', from);
    if (to) params.append('to', to);
    if (search) params.append('search', search);
    const qs = params.toString();
    window.location.href = '/admin/reports' + (qs ? ('?' + qs) : '');
}

function resetFilters() {
    window.location.href = '/admin/reports';
}

async function openReportModal(reportId) {
    currentReportId = reportId;
    const modal = document.getElementById('reportDetailModal');
    if (!modal) return;
    modal.style.display = 'block';
    // 初始清空
    document.getElementById('reportIdDisplay').textContent = reportId;
    document.getElementById('reportedUserName').textContent = '載入中...';
    document.getElementById('reporterName').textContent = '載入中...';
    document.getElementById('reportContent').textContent = '';
    document.getElementById('reportType').textContent = '';
    document.getElementById('reportStatus').textContent = '';
    document.getElementById('reportTime').textContent = '';
    renderEvidences([]);

    try {
        const resp = await fetch(`/admin/reports/${reportId}`);
        if (!resp.ok) throw new Error('取得報告失敗');
        const data = await resp.json();
        if (data.error) throw new Error(data.error);
        currentReportData = data;
        // 填資料
        document.getElementById('reportedUserName').textContent = data.reported_user || '(未知)';
        document.getElementById('reportedUserId').textContent = data.reported_id ? `ID: ${data.reported_id}` : '';
        document.getElementById('reporterName').textContent = data.reporter || '(未知)';
        document.getElementById('reporterId').textContent = data.reporter_id ? `ID: ${data.reporter_id}` : '';
        document.getElementById('reportContent').textContent = data.content || '';
        document.getElementById('reportType').textContent = getReportTypeText(data.type);
        document.getElementById('reportStatus').innerHTML = badgeHTML(data.status);
        document.getElementById('reportTime').textContent = data.created_at || '';

        // 若有 evidences 直接使用，否則再 fetch evidences API
        if (Array.isArray(data.evidences) && data.evidences.length) {
            evidencesCache = data.evidences;
            renderEvidences(evidencesCache);
        } else {
            await fetchEvidences(reportId);
        }

        // 根據狀態顯示/隱藏操作按鈕
        const pendingActions = document.getElementById('pendingActions');
        if (data.status === 'pending') {
            pendingActions.style.display = 'flex';
            document.getElementById('actionReason').style.display = 'block';
        } else {
            pendingActions.style.display = 'none';
            document.getElementById('actionReason').style.display = 'none';
        }
    } catch (e) {
        console.error(e);
        toast('載入報告失敗: ' + e.message, 'error');
    }
}

async function fetchEvidences(reportId) {
    try {
        const r = await fetch(`/admin/reports/${reportId}/evidences`);
        if (!r.ok) throw new Error('取得證據列表失敗');
        const data = await r.json();
        evidencesCache = data.evidences || [];
        renderEvidences(evidencesCache);
    } catch (e) {
        console.error(e);
        renderEvidences([]);
    }
}

function closeReportModal() {
    const modal = document.getElementById('reportDetailModal');
    if (modal) modal.style.display = 'none';
    currentReportId = null;
    currentReportData = null;
}

function renderEvidences(evidences) {
    const list = document.getElementById('evidencesList');
    if (!list) return;
    list.innerHTML = '';
    if (!evidences || !evidences.length) {
        list.innerHTML = '<li class="empty">無上傳證據</li>';
        return;
    }
    evidences.forEach((ev, idx) => {
        const li = document.createElement('li');
        li.className = 'evidence-item';
        const name = ev.original_name || ev.key || `檔案 ${idx+1}`;
        const size = ev.size ? '(' + formatBytes(ev.size) + ')' : '';
        li.innerHTML = `
            <span class="ev-name">${name} ${size}</span>
            <div class="ev-actions">
                <button class="ev-btn" title="下載" onclick="downloadEvidence(${idx})"><i class="fas fa-download"></i></button>
                <button class="ev-btn ev-del" title="刪除" onclick="deleteEvidence(${idx})"><i class="fas fa-trash"></i></button>
            </div>`;
        list.appendChild(li);
    });
}

function formatBytes(bytes) {
    if (!bytes && bytes !== 0) return '';
    const sizes = ['B','KB','MB','GB','TB'];
    if (bytes === 0) return '0 B';
    const i = Math.floor(Math.log(bytes)/Math.log(1024));
    return (bytes/Math.pow(1024,i)).toFixed(2)+' '+sizes[i];
}

async function uploadEvidence() {
    if (!currentReportId) return toast('尚未選擇報告','warn');
    const fileInput = document.getElementById('evidenceFile');
    if (!fileInput || !fileInput.files.length) return toast('請先選擇檔案','warn');
    const file = fileInput.files[0];
    if (file.size > 50 * 1024 * 1024) return toast('檔案超過 50MB 上限','error');
    try {
        // 1. 取得直傳資訊
        const initResp = await fetch('/admin/reports/upload-init', {
            method: 'POST',
            headers: {'Content-Type':'application/json'},
            body: JSON.stringify({
                filename: file.name,
                content_type: file.type,
                max_size: file.size
            })
        });
        if (!initResp.ok) throw new Error('取得上傳授權失敗');
        const presigned = await initResp.json();
        if (presigned.error) throw new Error(presigned.error);
        // 2. 建立 FormData 直傳 R2
        const fd = new FormData();
        Object.entries(presigned.fields || {}).forEach(([k,v])=>fd.append(k,v));
        fd.append('file', file);
        const uploadResp = await fetch(presigned.url, {method:'POST', body: fd});
        if (!uploadResp.ok && uploadResp.status !== 204) throw new Error('上傳失敗');
        // 3. 通知後端附加檔案
        const attachResp = await fetch(`/admin/reports/${currentReportId}/attach`, {
            method: 'POST',
            headers: {'Content-Type':'application/json'},
            body: JSON.stringify({
                key: presigned.key,
                original_name: file.name,
                content_type: file.type,
                size: file.size,
                public_url: presigned.public_url
            })
        });
        if (!attachResp.ok) throw new Error('附加檔案失敗');
        const attachData = await attachResp.json();
        if (!attachData.success) throw new Error('附加檔案回應異常');
        evidencesCache = attachData.report.evidences || evidencesCache.concat([attachData.evidence]);
        renderEvidences(evidencesCache);
        fileInput.value = '';
        toast('上傳完成','success');
    } catch (e) {
        console.error(e);
        toast('上傳失敗: ' + e.message, 'error');
    }
}

async function deleteEvidence(index) {
    if (index == null || index < 0) return;
    if (!confirm('確定刪除此證據?')) return;
    try {
        const resp = await fetch(`/admin/reports/${currentReportId}/evidences/${index}`, {method:'DELETE'});
        if (!resp.ok) throw new Error('刪除失敗');
        const data = await resp.json();
        if (!data.success) throw new Error(data.error || '刪除失敗');
        evidencesCache = data.remaining || [];
        renderEvidences(evidencesCache);
        toast('已刪除','success');
    } catch (e) {
        console.error(e);
        toast('刪除失敗: ' + e.message,'error');
    }
}

async function downloadEvidence(index) {
    try {
        const r = await fetch(`/admin/reports/${currentReportId}/evidences/${index}/download`);
        const data = await r.json();
        if (!r.ok || data.error) throw new Error(data.error || '取得下載連結失敗');
        window.open(data.url, '_blank');
    } catch (e) {
        toast('下載失敗: ' + e.message, 'error');
    }
}

function getReportTypeText(type) {
    const map = {
        harassment: '騷擾',
        spam: '垃圾訊息',
        inappropriate: '不當內容',
        abuse: '濫用',
        other: '其他'
    };
    return map[type] || type || '';
}

function getStatusText(status) {
    const map = {
        pending: '待處理',
        in_progress: '處理中',
        resolved: '已解決',
        dismissed: '已駁回'
    };
    return map[status] || status || '';
}

function badgeHTML(status) {
    const cls = {
        pending: 'status-badge status-pending',
        in_progress: 'status-badge status-progress',
        resolved: 'status-badge status-resolved',
        dismissed: 'status-badge status-dismissed'
    }[status] || 'status-badge';
    return `<span class="${cls}">${getStatusText(status)}</span>`;
}

function resolveReport(reportId) {
    currentReportId = reportId;
    const modalOpen = document.getElementById('reportDetailModal').style.display === 'block';
    if (!modalOpen) openReportModal(reportId);
    document.getElementById('reasonInput').focus();
}

function dismissReport(reportId) {
    currentReportId = reportId;
    const modalOpen = document.getElementById('reportDetailModal').style.display === 'block';
    if (!modalOpen) openReportModal(reportId);
    document.getElementById('reasonInput').focus();
}

function resolveReportWithReason() {
    const reason = document.getElementById('reasonInput').value.trim();
    updateReportStatus(currentReportId, 'resolved', reason);
}

function dismissReportWithReason() {
    const reason = document.getElementById('reasonInput').value.trim();
    updateReportStatus(currentReportId, 'dismissed', reason);
}

async function updateReportStatus(reportId, status, reason = '') {
    if (!reportId) return;
    try {
        const r = await fetch(`/admin/reports/${reportId}/status`, {
            method: 'PATCH',
            headers: {'Content-Type':'application/json'},
            body: JSON.stringify({status, notes: reason})
        });
        const data = await r.json();
        if (!r.ok || data.error) throw new Error(data.error || '狀態更新失敗');
        toast('狀態已更新','success');
        // 更新表格列
        const row = document.querySelector(`tr[data-report-id="${reportId}"]`);
        if (row) {
            const statusCell = row.children[5];
            statusCell.innerHTML = badgeHTML(status);
            // 移除操作按鈕中的 resolve/dismiss
            const actions = row.querySelector('.report-actions');
            if (actions) {
                actions.querySelectorAll('.resolve-btn,.dismiss-btn').forEach(btn=>btn.remove());
            }
        }
        // 更新 modal
        if (document.getElementById('reportDetailModal').style.display === 'block') {
            document.getElementById('reportStatus').innerHTML = badgeHTML(status);
            document.getElementById('pendingActions').style.display = 'none';
            document.getElementById('actionReason').style.display = 'none';
        }
    } catch (e) {
        toast('更新失敗: ' + e.message,'error');
    }
}

function confirmDeleteReport(reportId) {
    if (confirm(`確定刪除舉報 #${reportId}?`)) {
        deleteReport(reportId);
    }
}

function deleteReportFromModal() {
    if (!currentReportId) return;
    confirmDeleteReport(currentReportId);
}

async function deleteReport(reportId) {
    try {
        const r = await fetch(`/admin/reports/${reportId}`, {method:'DELETE'});
        const data = await r.json();
        if (!r.ok || data.error) throw new Error(data.error || '刪除失敗');
        // 移除表格列
        const row = document.querySelector(`tr[data-report-id="${reportId}"]`);
        if (row) row.remove();
        toast('已刪除舉報','success');
        if (currentReportId === String(reportId)) closeReportModal();
    } catch (e) {
        toast('刪除失敗: ' + e.message,'error');
    }
}

// 簡易 toast
function toast(msg, type='info') {
    console.log('[toast]', type, msg);
    let box = document.getElementById('toastBox');
    if (!box) {
        box = document.createElement('div');
        box.id = 'toastBox';
        box.style.position='fixed';
        box.style.top='20px';
        box.style.right='20px';
        box.style.zIndex='9999';
        document.body.appendChild(box);
    }
    const item = document.createElement('div');
    item.textContent = msg;
    item.style.background = type==='error' ? '#e74c3c' : (type==='success' ? '#2ecc71' : (type==='warn' ? '#f39c12' : '#444'));
    item.style.color='#fff';
    item.style.padding='8px 12px';
    item.style.marginTop='8px';
    item.style.borderRadius='4px';
    item.style.fontSize='14px';
    item.style.boxShadow='0 2px 6px rgba(0,0,0,0.25)';
    box.appendChild(item);
    setTimeout(()=>{item.style.opacity='0'; item.style.transition='opacity .4s';}, 3200);
    setTimeout(()=>{item.remove();}, 3800);
}

// ESC 關閉、背景點擊關閉
document.addEventListener('keydown', e => { if (e.key === 'Escape') closeReportModal(); });
const modalEl = document.getElementById('reportDetailModal');
if (modalEl) {
    modalEl.addEventListener('click', e => { if (e.target === modalEl) closeReportModal(); });
}

// 將函數暴露到全域以供 inline onclick 使用
Object.assign(window, {
    openReportModal,
    closeReportModal,
    uploadEvidence,
    deleteEvidence,
    downloadEvidence,
    resolveReport,
    dismissReport,
    resolveReportWithReason,
    dismissReportWithReason,
    confirmDeleteReport,
    deleteReportFromModal
});
