/**
 * 筆記詳情頁面功能
 */

document.addEventListener('DOMContentLoaded', function() {
    // 格式化筆記內容
    formatNoteContent();
});

/**
 * 格式化筆記內容
 */
function formatNoteContent() {
    const noteContent = document.querySelector('.note-content');
    if (!noteContent) return;
    
    // 為所有圖片添加樣式
    const images = noteContent.querySelectorAll('img');
    images.forEach(img => {
        img.classList.add('img-fluid');
        img.style.maxWidth = '100%';
        img.style.margin = '10px 0';
        
        // 為圖片添加點擊放大功能
        img.style.cursor = 'pointer';
        img.addEventListener('click', function() {
            showImageModal(this.src, this.alt);
        });
    });
    
    // 為所有連結添加樣式
    const links = noteContent.querySelectorAll('a');
    links.forEach(link => {
        link.classList.add('text-info');
        link.setAttribute('target', '_blank');
    });
    
    // 為代碼塊添加樣式
    const codeBlocks = noteContent.querySelectorAll('pre code');
    codeBlocks.forEach(block => {
        block.classList.add('p-3', 'bg-dark', 'rounded');
        block.style.display = 'block';
        block.style.overflow = 'auto';
    });
    
    // 為表格添加樣式
    const tables = noteContent.querySelectorAll('table');
    tables.forEach(table => {
        table.classList.add('table', 'table-dark', 'table-bordered', 'table-hover', 'mt-3', 'mb-4');
    });
}

/**
 * 顯示圖片放大模態框
 * @param {string} src 圖片路徑
 * @param {string} alt 圖片描述
 */
function showImageModal(src, alt) {
    // 檢查是否已有模態框，沒有則創建
    let imageModal = document.getElementById('imageViewerModal');
    
    if (!imageModal) {
        // 創建模態框HTML
        const modalHTML = `
        <div class="modal fade" id="imageViewerModal" tabindex="-1" aria-labelledby="imageViewerModalLabel" aria-hidden="true">
            <div class="modal-dialog modal-lg modal-dialog-centered">
                <div class="modal-content bg-dark">
                    <div class="modal-header">
                        <h5 class="modal-title" id="imageViewerModalLabel">圖片檢視</h5>
                        <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button>
                    </div>
                    <div class="modal-body text-center p-0">
                        <img id="modal-image" src="" alt="" class="img-fluid">
                    </div>
                    <div class="modal-footer">
                        <a id="download-image" href="" download class="btn btn-info">
                            <i class="fas fa-download me-1"></i> 下載圖片
                        </a>
                        <button type="button" class="btn btn-secondary" data-bs-dismiss="modal">關閉</button>
                    </div>
                </div>
            </div>
        </div>
        `;
        
        // 將模態框添加到頁面
        document.body.insertAdjacentHTML('beforeend', modalHTML);
        imageModal = document.getElementById('imageViewerModal');
    }
    
    // 設置圖片和下載鏈接
    const modalImage = document.getElementById('modal-image');
    const downloadLink = document.getElementById('download-image');
    
    modalImage.src = src;
    modalImage.alt = alt || '圖片';
    downloadLink.href = src;
    
    // 更新模態框標題
    document.getElementById('imageViewerModalLabel').textContent = alt || '圖片檢視';
    
    // 顯示模態框
    const modal = new bootstrap.Modal(imageModal);
    modal.show();
}

/**
 * 與模板中使用的函式名稱對齊的封裝 (附件預覽用)
 * @param {string} src 圖片下載/檢視 URL
 * @param {string} alt 圖片名稱
 */
function openImagePreview(src, alt) {
    // 若未載入 bootstrap 或模態框結構，showImageModal 會自動建立
    showImageModal(src, alt);
}