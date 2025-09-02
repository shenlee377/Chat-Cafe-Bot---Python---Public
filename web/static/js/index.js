// index.js - Discord Bot 管理系統首頁專用腳本

document.addEventListener('DOMContentLoaded', function() {
    // 獲取伺服器統計資料
    fetchServerStats();
    // 獲取機器人狀態
    fetchBotStatus();
    // 獲取最近活動
    fetchRecentActivities();
    // 設定每60秒自動刷新一次數據
    setInterval(fetchBotStatus, 60000);
});

// 獲取伺服器統計資料
async function fetchServerStats() {
    try {
        const response = await fetch('/api/server/stats');
        if (!response.ok) throw new Error('Failed to fetch server stats');
        const data = await response.json();
        // 更新UI
        document.getElementById('members-count').textContent = data.members_count || 0;
        document.getElementById('voice-rooms').textContent = data.voice_channels || 0;
        document.getElementById('text-channels').textContent = data.text_channels || 0;
        document.getElementById('roles-count').textContent = data.roles_count || 0;
    } catch (error) {
        console.error('Error fetching server stats:', error);
        // 顯示錯誤提示
        const statsContainer = document.getElementById('stats-container');
        statsContainer.querySelectorAll('.stat-value').forEach(el => {
            el.innerHTML = '<i class="fas fa-exclamation-circle"></i>';
        });
    }
}

// 獲取機器人狀態
async function fetchBotStatus() {
    try {
        const response = await fetch('/api/health');
        if (!response.ok) throw new Error('Failed to fetch bot status');
        const data = await response.json();
        const botStatus = data.bot_status;
        let statusHTML = '';
        if (botStatus.is_running) {
            if (botStatus.is_ready) {
                statusHTML = `
                    <span class="status-badge status-online">
                        <i class="fas fa-circle"></i> 在線
                    </span>
                    <p class="mt-2">
                        <strong>狀態:</strong> ${botStatus.status_message || '正常運行中'}<br>
                        <strong>延遲:</strong> ${botStatus.latency || 'N/A'}<br>
                        <strong>運行時間:</strong> ${botStatus.uptime || 'N/A'}<br>
                        <strong>記憶體使用:</strong> ${botStatus.memory_usage || 'N/A'}<br>
                        <strong>服務器:</strong> ${botStatus.guilds_count || 0}
                    </p>
                    <a href="/admin/bot" class="action-btn mt-2">
                        <i class="fas fa-cogs"></i> 管理機器人
                    </a>
                `;
            } else {
                statusHTML = `
                    <span class="status-badge status-idle">
                        <i class="fas fa-circle"></i> 正在連接
                    </span>
                    <p class="mt-2">${botStatus.status_message || '機器人正在啟動中，請稍候...'}</p>
                    <a href="/admin/bot" class="action-btn mt-2">
                        <i class="fas fa-cogs"></i> 查看詳情
                    </a>
                `;
            }
        } else {
            statusHTML = `
                <span class="status-badge status-offline">
                    <i class="fas fa-circle"></i> 離線
                </span>
                <p class="mt-2">${botStatus.status_message || '機器人目前未運行'}</p>
                <a href="/admin/bot" class="action-btn mt-2">
                    <i class="fas fa-play"></i> 啟動機器人
                </a>
            `;
        }
        document.getElementById('bot-status').innerHTML = statusHTML;
    } catch (error) {
        console.error('Error fetching bot status:', error);
        document.getElementById('bot-status').innerHTML = `
            <span class="status-badge status-offline">
                <i class="fas fa-exclamation-circle"></i> 錯誤
            </span>
            <p class="mt-2">無法獲取機器人狀態</p>
            <a href="/admin/bot" class="action-btn mt-2">
                <i class="fas fa-cogs"></i> 檢查設置
            </a>
        `;
    }
}

// 獲取最近活動
async function fetchRecentActivities() {
    try {
        // 嘗試獲取最近活動資料
        // 注意：後端需要實現此API
        const response = await fetch('/api/recent-activities');
        if (!response.ok) {
            throw new Error('Failed to fetch recent activities');
        }
        const activities = await response.json();
        if (activities.length === 0) {
            document.getElementById('recent-activities').innerHTML = `
                <p class="text-muted text-center py-3">暫無活動記錄</p>
            `;
            return;
        }
        let activitiesHTML = '';
        activities.forEach(activity => {
            const time = new Date(activity.timestamp).toLocaleString();
            let icon = 'fa-info-circle';
            // 根據活動類型選擇圖標
            switch (activity.type) {
                case 'voice':
                    icon = 'fa-microphone';
                    break;
                case 'member':
                    icon = 'fa-user';
                    break;
                case 'message':
                    icon = 'fa-comment';
                    break;
                case 'admin':
                    icon = 'fa-shield-alt';
                    break;
            }
            activitiesHTML += `
                <div class="activity-item">
                    <i class="fas ${icon} activity-icon"></i>
                    ${activity.description}
                    <div class="activity-time">${time}</div>
                </div>
            `;
        });
        document.getElementById('recent-activities').innerHTML = activitiesHTML;
    } catch (error) {
        console.error('Error fetching recent activities:', error);
        document.getElementById('recent-activities').innerHTML = `
            <p class="text-center py-3">
                <i class="fas fa-exclamation-circle text-warning"></i>
                無法載入活動記錄
            </p>
        `;
    }
}
