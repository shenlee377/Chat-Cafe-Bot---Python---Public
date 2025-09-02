
// 全新上傳區域 JS，消除所有重複觸發問題
document.addEventListener('DOMContentLoaded', () => {
    // 防止瀏覽器在拖入檔案時開啟檔案
    ['dragenter','dragover','dragleave','drop'].forEach(ev => {
        window.addEventListener(ev, e => { e.preventDefault(); e.stopPropagation(); });
    });

    const dropZone = document.getElementById('drop-zone');
    const fileInput = dropZone ? dropZone.querySelector('#file') : document.getElementById('file');
    const queueContainer = document.getElementById('upload-queue');
    const queueItems = document.getElementById('queue-items');
    const queueCount = document.getElementById('queue-count');
    const readyCount = document.getElementById('ready-count');
    const clearBtn = document.getElementById('clear-queue-btn');
    const uploadForm = document.getElementById('upload-form');
    const progressWrapper = document.getElementById('upload-progress-wrapper');
    const progressBar = document.getElementById('upload-progress-bar');
    const statusText = document.getElementById('upload-status-text');
    const etaText = document.getElementById('upload-eta-text');
    const descInput = document.getElementById('description');
    const filePreview = document.getElementById('file-preview');
    if (filePreview) filePreview.innerHTML = '<p class="text-muted">可選擇或拖入多個檔案</p>';

    if (!fileInput || !dropZone || !uploadForm) return;

    const allowedExtensions = [ 'pdf','doc','docx','ppt','pptx','xls','xlsx','jpg','jpeg','png','gif','txt','zip','rar','mp3','wav','m4a','flac','aac','ogg','oga','mp4','mov','mkv','avi','webm' ];
    const MAX_SIZE = 25 * 1024 * 1024;
    let uploadQueue = [];
    let uploading = false;
    let totalBytes = 0;
    let uploadedBytes = 0;
    let queueStartTime = 0;

    // 只用 input 的 change 事件，不用任何 click 事件
    fileInput.addEventListener('change', e => {
        addFiles(e.target.files);
        fileInput.value = '';
    });

    // 拖放檔案
    let dragCounter = 0;
    ['dragenter','dragover'].forEach(ev => dropZone.addEventListener(ev, e => {
        e.preventDefault(); dragCounter++;
        dropZone.classList.add('border-info','drag-active');
    }));
    ['dragleave'].forEach(ev => dropZone.addEventListener(ev, e => {
        e.preventDefault(); dragCounter = Math.max(0, dragCounter-1);
        if (dragCounter === 0) dropZone.classList.remove('border-info','drag-active');
    }));
    dropZone.addEventListener('drop', e => {
        e.preventDefault(); dragCounter = 0; dropZone.classList.remove('border-info','drag-active');
        let files = e.dataTransfer.files;
        // 支援拖資料夾
        if (e.dataTransfer.items && e.dataTransfer.items.length) {
            const gathered = [];
            for (const item of e.dataTransfer.items) {
                if (item.kind === 'file') {
                    const f = item.getAsFile();
                    if (f) gathered.push(f);
                }
            }
            if (gathered.length) files = gathered;
        }
        addFiles(files);
    });

    // 檔案加入佇列
    function addFiles(fileList) {
        let added = 0;
        if (!fileList || !fileList.length) return;
        [...fileList].forEach(f => {
            if (!f || !f.name) return;
            const ext = (f.name.split('.').pop()||'').toLowerCase();
            if (!allowedExtensions.includes(ext)) return;
            if (f.size > MAX_SIZE) return;
            if (uploadQueue.some(x => x.file.name === f.name && x.file.size === f.size)) return;
            const id = (window.crypto?.randomUUID?.() || (Date.now().toString(36)+'-'+Math.random().toString(36).slice(2)));
            uploadQueue.push({id,file:f,status:'pending',uploaded:0});
            renderQueueItem(id, f);
            added++;
        });
        if (added > 0) {
            queueContainer.classList.remove('d-none');
            updateCounts();
            updateSelectionSummary();
        }
    }

    // 渲染佇列項目
    function renderQueueItem(id, f) {
        const ext = f.name.split('.').pop().toLowerCase();
        const el = document.createElement('div');
        el.className = 'queue-item card bg-dark border-secondary p-2 position-relative';
        el.dataset.id = id;
        el.innerHTML = `<div class="d-flex align-items-center">
            <div class="me-2">${getFileIcon(ext)}</div>
            <div class="flex-grow-1">
                <div class="small text-truncate" title="${f.name}">${f.name}</div>
                <div class="text-muted small">${formatFileSize(f.size)}</div>
                <div class="progress mt-1" style="height:6px;"><div class="progress-bar" role="progressbar" style="width:0%" aria-valuenow="0" aria-valuemin="0" aria-valuemax="100"></div></div>
            </div>
            <button type="button" class="btn btn-sm btn-outline-danger ms-2 remove-item-btn" title="移除"><i class="fas fa-times"></i></button>
        </div>`;
        queueItems.appendChild(el);
    }

    // 佇列管理
    clearBtn?.addEventListener('click', () => {
        if (uploading) return;
        uploadQueue = [];
        queueItems.innerHTML = '';
        updateCounts();
        queueContainer.classList.add('d-none');
    });
    queueItems.addEventListener('click', e => {
        const btn = e.target.closest('.remove-item-btn');
        if (!btn) return;
        const el = btn.closest('.queue-item');
        const id = el.dataset.id;
        const idx = uploadQueue.findIndex(i => i.id === id && i.status === 'pending');
        if (idx > -1) {
            uploadQueue.splice(idx, 1);
            el.remove();
            updateCounts();
        }
    });

    // 更新佇列數量
    function updateCounts() {
        const pendingCount = uploadQueue.filter(i => i.status === 'pending').length;
        queueCount.textContent = uploadQueue.length;
        readyCount.textContent = pendingCount;
        clearBtn.classList.toggle('d-none', uploadQueue.length === 0 || uploading);
        document.getElementById('upload-btn').disabled = pendingCount === 0 || uploading;
    }

    // 上傳表單
    uploadForm.addEventListener('submit', e => {
        e.preventDefault();
        if (uploading) return;
        const pending = uploadQueue.filter(i => i.status === 'pending');
        if (!pending.length) { alert('沒有可上傳的檔案'); return; }
        totalBytes = pending.reduce((a, b) => a + b.file.size, 0);
        uploadedBytes = 0;
        queueStartTime = performance.now();
        progressWrapper.classList.remove('d-none');
        progressBar.classList.remove('bg-danger');
        progressBar.style.width = '0%';
        progressBar.textContent = '0%';
        progressBar.setAttribute('aria-valuenow', '0');
        statusText.textContent = '開始上傳...';
        etaText.textContent = '';
        uploading = true;
        updateCounts();
        processNext();
    });

    // 處理下一個檔案
    function processNext() {
        const next = uploadQueue.find(i => i.status === 'pending');
        if (!next) {
            statusText.textContent = '全部完成';
            progressBar.classList.remove('progress-bar-animated');
            setTimeout(() => { window.location.href = window.location.href; }, 800);
            return;
        }
        uploadSingle(next);
    }

    // 單檔案上傳
    function uploadSingle(item) {
        item.status = 'uploading';
        const el = queueItems.querySelector(`.queue-item[data-id="${item.id}"]`);
        const bar = el.querySelector('.progress-bar');
        const xhr = new XMLHttpRequest();
        const fd = new FormData();
        fd.append('file', item.file);
        fd.append('description', descInput?.value || '');
        xhr.open('POST', uploadForm.action, true);
        xhr.setRequestHeader('X-Requested-With', 'XMLHttpRequest');
        xhr.upload.addEventListener('progress', ev => {
            if (ev.lengthComputable) {
                item.uploaded = ev.loaded;
                const pct = Math.round((ev.loaded / ev.total) * 100);
                bar.style.width = pct + '%';
                bar.setAttribute('aria-valuenow', pct);
                overallProgress();
                const elapsed = (performance.now() - queueStartTime) / 1000;
                const speed = (uploadedBytes + item.uploaded) / Math.max(elapsed, 0.001);
                const remainBytes = totalBytes - (uploadedBytes + item.uploaded);
                if (speed > 0) { etaText.textContent = '剩餘約 ' + formatEta(remainBytes / speed); }
            }
        });
        xhr.onreadystatechange = () => {
            if (xhr.readyState === 4) {
                if (xhr.status === 200) {
                    let data = {};
                    try { data = JSON.parse(xhr.responseText); } catch (_) { }
                    if (data.ok) {
                        uploadedBytes += item.file.size;
                        item.uploaded = item.file.size;
                        item.status = 'done';
                        bar.classList.add('bg-success');
                        overallProgress();
                        processNext();
                    } else {
                        item.status = 'error';
                        bar.classList.add('bg-danger');
                        statusText.textContent = '部分檔案失敗';
                        uploading = false;
                        updateCounts();
                    }
                } else {
                    item.status = 'error';
                    bar.classList.add('bg-danger');
                    uploading = false;
                    updateCounts();
                    statusText.textContent = '上傳失敗 (HTTP ' + xhr.status + ')';
                }
            }
        };
        xhr.send(fd);
    }

    // 整體進度
    function overallProgress() {
        const doneBytes = uploadedBytes + uploadQueue.filter(i => i.status === 'uploading').reduce((a, b) => a + b.uploaded, 0);
        const pct = Math.round((doneBytes / Math.max(totalBytes, 1)) * 100);
        progressBar.style.width = pct + '%';
        progressBar.textContent = pct + '%';
        progressBar.setAttribute('aria-valuenow', pct);
        statusText.textContent = `總進度 ${pct}% (${formatFileSize(doneBytes)} / ${formatFileSize(totalBytes)})`;
    }

    // 選擇摘要
    function updateSelectionSummary() {
        const summaryEl = document.getElementById('selected-summary');
        if (!summaryEl) return;
        const pending = uploadQueue.filter(i => i.status === 'pending');
        if (!pending.length) { summaryEl.classList.add('d-none'); return; }
        const totalSize = pending.reduce((a, b) => a + b.file.size, 0);
        summaryEl.textContent = `已加入 ${pending.length} 個檔案，共 ${formatFileSize(totalSize)}`;
        summaryEl.classList.remove('d-none');
    }

    // 工具函式
    function formatFileSize(bytes) {
        if (bytes === 0) return '0 Bytes';
        const k = 1024;
        const sizes = ['Bytes', 'KB', 'MB', 'GB', 'TB'];
        const i = Math.floor(Math.log(bytes) / Math.log(k));
        return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + ' ' + sizes[i];
    }
    function getFileIcon(extension) {
        const iconMap = {
            pdf: '<i class="fas fa-file-pdf fa-3x text-danger"></i>',
            doc: '<i class="fas fa-file-word fa-3x text-primary"></i>',
            docx: '<i class="fas fa-file-word fa-3x text-primary"></i>',
            ppt: '<i class="fas fa-file-powerpoint fa-3x text-warning"></i>',
            pptx: '<i class="fas fa-file-powerpoint fa-3x text-warning"></i>',
            xls: '<i class="fas fa-file-excel fa-3x text-success"></i>',
            xlsx: '<i class="fas fa-file-excel fa-3x text-success"></i>',
            jpg: '<i class="fas fa-file-image fa-3x text-info"></i>',
            jpeg: '<i class="fas fa-file-image fa-3x text-info"></i>',
            png: '<i class="fas fa-file-image fa-3x text-info"></i>',
            gif: '<i class="fas fa-file-image fa-3x text-info"></i>',
            txt: '<i class="fas fa-file-alt fa-3x text-light"></i>',
            zip: '<i class="fas fa-file-archive fa-3x text-secondary"></i>',
            rar: '<i class="fas fa-file-archive fa-3x text-secondary"></i>'
        };
        return iconMap[extension] || '<i class="fas fa-file fa-2x text-muted"></i>';
    }
    function formatEta(sec) {
        if (!isFinite(sec) || sec < 0) return '計算中';
        if (sec < 60) return Math.round(sec) + ' 秒';
        const m = Math.floor(sec / 60); const s = Math.round(sec % 60);
        return m + ' 分' + (s ? ' ' + s + ' 秒' : '');
    }
});