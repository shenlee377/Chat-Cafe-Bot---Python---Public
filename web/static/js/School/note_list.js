/**
 * 筆記列表頁面功能
 */

document.addEventListener('DOMContentLoaded', function() {
    // 確保初始化時清除可能的篩選器選擇
    resetFilterSelections();
    
    // 學院選單變更時更新系所選單
    initCollegeDepartmentSelectors();
    
    // 表單提交處理
    setupFilterFormHandler();
    
    // 設定內容預覽樣式
    setupContentPreview();
    
    // 設定刪除筆記確認對話框 (用於個人筆記頁面)
    setupDeleteNoteModal();
    
    // 添加專門的重置按鈕函數
    setupResetFilters();
});

/**
 * 初始化學院和系所選單
 */
function initCollegeDepartmentSelectors() {
    const collegeSelect = document.getElementById('college-select');
    const departmentSelect = document.getElementById('department-select');
    
    if (collegeSelect && departmentSelect) {
        collegeSelect.addEventListener('change', function() {
            // 清空系所選單
            departmentSelect.innerHTML = '<option value="">全部系所</option>';
            
            // 如果選擇了學院，則載入對應的系所
            const selectedCollege = this.value;
            if (selectedCollege) {
                // 從後端獲取系所資料
                const url = `${window.location.pathname}?get_departments=${encodeURIComponent(selectedCollege)}`;
                console.log("發送請求: ", url);
                
                fetch(url)
                    .then(response => {
                        if (!response.ok) {
                            throw new Error(`HTTP 錯誤! 狀態碼: ${response.status}`);
                        }
                        return response.json();
                    })
                    .then(data => {
                        console.log("收到系所資料: ", data);
                        // 新增系所選項
                        if (data.departments && Array.isArray(data.departments)) {
                            data.departments.forEach(dept => {
                                const option = document.createElement('option');
                                option.value = dept;
                                option.textContent = dept;
                                departmentSelect.appendChild(option);
                            });
                            
                            // 啟用系所選單
                            departmentSelect.disabled = false;
                        } else {
                            console.warn("系所資料格式不正確: ", data);
                        }
                    })
                    .catch(error => {
                        console.error('獲取系所資料時出錯:', error);
                        // 顯示錯誤提示
                        const errorOption = document.createElement('option');
                        errorOption.value = "";
                        errorOption.textContent = "載入系所失敗，請重試";
                        errorOption.style.color = "red";
                        departmentSelect.appendChild(errorOption);
                    });
            } else {
                // 未選擇學院時禁用系所選單
                departmentSelect.disabled = true;
            }
        });
    } else {
        console.warn('找不到學院或系所選單元素');
    }
}

/**
 * 設定篩選表單處理
 */
function setupFilterFormHandler() {
    const filterForm = document.getElementById('filter-form');
    const collegeSelect = document.getElementById('college-select');
    const departmentSelect = document.getElementById('department-select');
    
    if (filterForm) {
        filterForm.addEventListener('submit', function(event) {
            // 獲取當前選擇的值
            const collegeValue = collegeSelect ? collegeSelect.value : '';
            const departmentValue = departmentSelect ? departmentSelect.value : '';
            
            // 檢查是否都選擇了「全部」
            if (collegeValue === '' && departmentValue === '') {
                // 記錄到控制台
                console.log('提交表單：選擇了所有學院和系所');
                
                // 防止記憶值可能被自動填充錯誤
                localStorage.removeItem('last_college_selection');
                localStorage.removeItem('last_department_selection');
                
                // 清除可能的 session 或 cookie 存儲
                document.cookie = "college_selection=; expires=Thu, 01 Jan 1970 00:00:00 UTC; path=/;";
                document.cookie = "department_selection=; expires=Thu, 01 Jan 1970 00:00:00 UTC; path=/;";
            } else {
                // 記錄有效的選擇，以便能正確加載頁面
                console.log(`提交表單：學院=${collegeValue}，系所=${departmentValue}`);
            }
        });
    }
}

/**
 * 重置篩選器選擇，確保沒有預設選項
 */
function resetFilterSelections() {
    // 檢查頁面網址是否包含查詢參數
    const urlParams = new URLSearchParams(window.location.search);
    
    // 檢查 college 和 department 參數
    const hasCollegeParam = urlParams.has('college');
    const hasDepartmentParam = urlParams.has('department');
    const collegeValue = urlParams.get('college');
    const departmentValue = urlParams.get('department');
    
    const collegeSelect = document.getElementById('college-select');
    const departmentSelect = document.getElementById('department-select');
    
    // 如果沒有任何參數，或者明確指定了空的篩選條件，強制清除可能的預設選擇
    if (urlParams.toString() === '' || 
        (hasCollegeParam && collegeValue === '') || 
        (!hasCollegeParam && !hasDepartmentParam)) {
        
        if (collegeSelect) {
            collegeSelect.value = '';
            // 觸發 change 事件，確保系所下拉選單也被正確更新
            collegeSelect.dispatchEvent(new Event('change'));
        }
        
        if (departmentSelect) {
            departmentSelect.value = '';
            departmentSelect.disabled = !collegeSelect || !collegeSelect.value;
        }
        
        console.log('已重置篩選器選擇');
    } else {
        // 如果有明確的學院參數但沒有系所參數，確保系所選單相應更新
        if (hasCollegeParam && collegeValue && !departmentValue) {
            // 這種情況下會在 change 事件中自動處理系所選單的更新
            console.log('使用指定的學院篩選，系所使用預設值');
        }
    }
    
    // 防止瀏覽器自動填充功能覆蓋選擇
    if (collegeSelect) {
        // 確保選擇值符合表單參數的實際值
        if (hasCollegeParam) {
            collegeSelect.value = collegeValue || '';
            // 如果有學院但沒有選中系所，觸發change事件以加載系所
            if (collegeValue && !departmentValue) {
                collegeSelect.dispatchEvent(new Event('change'));
            }
        }
    }
    
    if (departmentSelect) {
        // 確保選擇值符合表單參數的實際值
        if (hasDepartmentParam) {
            departmentSelect.value = departmentValue || '';
            departmentSelect.disabled = !collegeValue;
        }
    }
}

/**
 * 設定內容預覽的樣式
 */
function setupContentPreview() {
    const previewElements = document.querySelectorAll('.note-content-preview');
    previewElements.forEach(element => {
        // 設定最大高度和溢出處理
        element.style.maxHeight = '80px';
        element.style.overflow = 'hidden';
        element.style.textOverflow = 'ellipsis';
        element.style.whiteSpace = 'normal';
        
        // 允許顯示多行，最多顯示3行
        element.style.display = '-webkit-box';
        element.style.webkitLineClamp = '3';
        element.style.webkitBoxOrient = 'vertical';
        
        // 修復可能的HTML標籤顯示問題
        const htmlContent = element.innerHTML;
        const hasEmptyParagraphs = htmlContent.match(/^(<p>&nbsp;<\/p>|<p><br><\/p>|<p>\s*<\/p>)+$/);
        
        if (hasEmptyParagraphs) {
            // 包含只有空格或換行的段落，顯示「無內容預覽」
            element.innerHTML = '<em class="text-muted">無內容預覽</em>';
        } else if (htmlContent.trim() === '') {
            // 完全空白
            element.innerHTML = '<em class="text-muted">無內容預覽</em>';
        }
    });
}

/**
 * 設定刪除筆記確認對話框
 */
function setupDeleteNoteModal() {
    const deleteButtons = document.querySelectorAll('.delete-note-btn');
    const deleteForm = document.getElementById('delete-note-form');
    const deleteTitleSpan = document.getElementById('delete-note-title');
    
    if (!deleteButtons.length || !deleteForm || !deleteTitleSpan) return;
    
    deleteButtons.forEach(button => {
        button.addEventListener('click', function() {
            const noteId = this.getAttribute('data-note-id');
            const noteTitle = this.getAttribute('data-note-title');
            
            // 根據當前頁面路徑生成刪除路徑
            const baseUrl = window.location.pathname.includes('my_notes') 
                ? '/notes/delete/' 
                : '/notes/delete/';
            
            deleteForm.action = baseUrl + noteId;
            deleteTitleSpan.textContent = noteTitle;
            
            // 使用 Bootstrap 的 Modal 顯示確認框
            const deleteModal = new bootstrap.Modal(document.getElementById('deleteNoteModal'));
            deleteModal.show();
        });
    });
}

/**
 * 設定重置篩選器按鈕功能
 */
function setupResetFilters() {
    const resetButton = document.querySelector('.btn-outline-secondary[href]');
    
    if (resetButton) {
        resetButton.addEventListener('click', function(event) {
            // 防止預設行為，手動處理重置
            event.preventDefault();
            
            const collegeSelect = document.getElementById('college-select');
            const departmentSelect = document.getElementById('department-select');
            const keywordInput = document.querySelector('input[name="keyword"]');
            const publicOnlyCheckbox = document.getElementById('public-only');
            
            // 重置所有篩選條件
            if (collegeSelect) collegeSelect.value = '';
            if (departmentSelect) {
                departmentSelect.innerHTML = '<option value="">全部系所</option>';
                departmentSelect.disabled = true;
            }
            if (keywordInput) keywordInput.value = '';
            if (publicOnlyCheckbox) publicOnlyCheckbox.checked = false;
            
            // 重定向到無篩選條件的URL
            window.location.href = this.getAttribute('href');
        });
    }
}

// 即時更新筆記卡片
function refreshNoteCards() {
    // 獲取所有筆記卡片
    const noteCards = document.querySelectorAll('.card.h-100');
    
    if (noteCards.length === 0) {
        console.log('找不到筆記卡片，無需重新整理');
        return;
    }
    
    noteCards.forEach(card => {
        // 檢查卡片內容區塊
        const contentPreview = card.querySelector('.note-content-preview');
        if (!contentPreview) return;
        
        // 檢查內容是否為空
        const htmlContent = contentPreview.innerHTML;
        const hasEmptyParagraphs = htmlContent.match(/^(<p>&nbsp;<\/p>|<p><br><\/p>|<p>\s*<\/p>)+$/);
        const contentText = htmlContent.replace(/<[^>]*>/g, '').trim();
        
        if (hasEmptyParagraphs || !contentText) {
            contentPreview.innerHTML = '<em class="text-muted">無內容預覽</em>';
        }
        
        // 確保卡片高度一致
        card.style.minHeight = '250px';
    });
}

// 頁面載入完成後執行一次筆記卡片更新
window.addEventListener('load', function() {
    // 等待DOM完全渲染後執行
    setTimeout(refreshNoteCards, 500);
});