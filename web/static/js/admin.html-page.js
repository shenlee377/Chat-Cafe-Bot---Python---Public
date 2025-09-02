// 從 admin.html 移植的 JS
function showTab(tabId) {
    document.querySelectorAll('.tab').forEach(tab => {
        tab.classList.remove('active');
    });
    document.getElementById(tabId).classList.add('active');
}
function showVoiceTab(tabId) {
    document.querySelectorAll('.voice-tab').forEach(tab => {
        tab.classList.remove('active');
    });
    document.getElementById(tabId).classList.add('active');
}
function closeModal() {
    document.getElementById('report-modal').style.display = 'none';
}
async function fetchBotStatus() {
    try {
        const response = await fetch('/bot-status');
        const status = await response.text();
        document.getElementById('bot-status').innerText = status;
    } catch (error) {
        console.error('Error fetching bot status:', error);
        document.getElementById('bot-status').innerText = '錯誤';
    }
}
async function fetchBotStatusDetails() {
    try {
        const response = await fetch('/bot-status-details');
        const details = await response.json();
        document.getElementById('bot-status-details').innerText = `狀態: ${details.status}, PID: ${details.pid || 'N/A'}`;
    } catch (error) {
        console.error('Error fetching bot status details:', error);
        document.getElementById('bot-status-details').innerText = '錯誤';
    }
}
async function fetchMemoryUsage() {
    try {
        const response = await fetch('/memory-usage');
        const memoryUsage = await response.text();
        document.getElementById('memory-usage').innerText = memoryUsage;
    } catch (error) {
        console.error('Error fetching memory usage:', error);
        document.getElementById('memory-usage').innerText = '無法獲取記憶體使用';
    }
}
async function fetchUptime() {
    try {
        const response = await fetch('/uptime');
        const uptime = await response.text();
        document.getElementById('uptime').innerText = uptime;
    } catch (error) {
        console.error('Error fetching uptime:', error);
        document.getElementById('uptime').innerText = '無法獲取運行時間';
    }
}
async function fetchLatency() {
    try {
        const response = await fetch('/latency');
        const latency = await response.text();
        document.getElementById('latency').innerText = latency;
    } catch (error) {
        console.error('Error fetching latency:', error);
        document.getElementById('latency').innerText = '無法獲取延遲';
    }
}
async function fetchGuildCount() {
    try {
        const response = await fetch('/guild-count');
        const guildCount = await response.text();
        document.getElementById('guild-count').innerText = guildCount;
    } catch (error) {
        console.error('Error fetching guild count:', error);
        document.getElementById('guild-count').innerText = '無法獲取伺服器數';
    }
}
async function fetchVoiceConnections() {
    try {
        const response = await fetch('/voice-connections');
        const voiceConnections = await response.text();
        document.getElementById('voice-connections').innerText = voiceConnections;
    } catch (error) {
        console.error('Error fetching voice connections:', error);
        document.getElementById('voice-connections').innerText = '無法獲取語音連接數';
    }
}
async function fetchErrorCount() {
    try {
        const response = await fetch('/error-count');
        const errorCount = await response.text();
        document.getElementById('error-count').innerText = errorCount;
    } catch (error) {
        console.error('Error fetching error count:', error);
        document.getElementById('error-count').innerText = '無法獲取錯誤計數';
    }
}
async function fetchFeatureStatus() {
    try {
        const response = await fetch('/feature-status');
        const featureStatus = await response.json();
        document.getElementById('voice-status').innerText = featureStatus.voice.status;
        document.getElementById('voice-last-updated').innerText = featureStatus.voice.lastUpdated;
        document.getElementById('db-status').innerText = featureStatus.database.status;
        document.getElementById('db-last-updated').innerText = featureStatus.database.lastUpdated;
        document.getElementById('api-status').innerText = featureStatus.api.status;
        document.getElementById('api-last-updated').innerText = featureStatus.api.lastUpdated;
        document.getElementById('command-status').innerText = featureStatus.command.status;
        document.getElementById('command-last-updated').innerText = featureStatus.command.lastUpdated;
    } catch (error) {
        console.error('Error fetching feature status:', error);
        alert('無法獲取功能狀態');
    }
}
async function fetchLogOutput() {
    try {
        const response = await fetch('/log-output');
        const output = await response.text();
        document.getElementById('log-output').value = output;
    } catch (error) {
        console.error('Error fetching log output:', error);
        document.getElementById('log-output').value = '無法獲取日誌資訊';
    }
}
async function startBot() {
    try {
        await fetch('/start-bot', { method: 'POST' });
        fetchBotStatus();
        fetchBotStatusDetails();
        fetchMemoryUsage();
        fetchUptime();
        fetchLatency();
        fetchGuildCount();
        fetchVoiceConnections();
        fetchErrorCount();
        fetchFeatureStatus();
        fetchLogOutput();
    } catch (error) {
        console.error('Error starting bot:', error);
        alert('啟動機器人時發生錯誤');
    }
}
async function stopBot() {
    try {
        await fetch('/stop-bot', { method: 'POST' });
        fetchBotStatus();
        fetchBotStatusDetails();
        fetchMemoryUsage();
        fetchUptime();
        fetchLatency();
        fetchGuildCount();
        fetchVoiceConnections();
        fetchErrorCount();
        fetchFeatureStatus();
        fetchLogOutput();
    } catch (error) {
        console.error('Error stopping bot:', error);
        alert('停止機器人時發生錯誤');
    }
}
async function fetchUsers() {
    try {
        const response = await fetch('/admin/users');
        const users = await response.json();
        const userTableBody = document.getElementById('user-table').querySelector('tbody');
        userTableBody.innerHTML = '';
        users.forEach(user => {
            const row = document.createElement('tr');
            row.innerHTML = `
                <td>${user[0]}</td>
                <td>${user[1]}</td>
                <td>${user[2]}</td>
                <td>
                    <button class="action-btn" onclick="viewUser('${user[0]}')"><i class="fas fa-eye"></i></button>
                    <button class="action-btn" onclick="editUser('${user[0]}')"><i class="fas fa-edit"></i></button>
                </td>
            `;
            userTableBody.appendChild(row);
        });
    } catch (error) {
        console.error('Error fetching users:', error);
        alert('獲取用戶資訊時發生錯誤');
    }
}
async function fetchVoiceChannels() {
    try {
        const response = await fetch('/api/voice-channels');
        const channels = await response.json();
        const channelTableBody = document.getElementById('voice-channel-table').querySelector('tbody');
        channelTableBody.innerHTML = '';
        channels.forEach(channel => {
            const row = document.createElement('tr');
            row.innerHTML = `
                <td>${channel[0]}</td>
                <td>${channel[1]}</td>
                <td>${channel[2]}</td>
                <td>${channel[3]}</td>
                <td>
                    <button class="action-btn" onclick="viewVoiceChannelDetails(${channel[0]})"><i class="fas fa-eye"></i></button>
                    <button class="action-btn" onclick="editVoiceChannel(${channel[0]})"><i class="fas fa-edit"></i></button>
                    <button class="action-btn danger" onclick="deleteVoiceChannel(${channel[0]})"><i class="fas fa-trash"></i></button>
                </td>
            `;
            channelTableBody.appendChild(row);
        });
    } catch (error) {
        console.error('Error fetching voice channels:', error);
        alert('獲取語音頻道時發生錯誤');
    }
}
async function fetchVoiceHistory() {
    try {
        const response = await fetch('/api/voice-history');
        const history = await response.json();
        const historyTableBody = document.getElementById('voice-history-table').querySelector('tbody');
        historyTableBody.innerHTML = '';
        history.forEach(entry => {
            const row = document.createElement('tr');
            row.innerHTML = `
                <td>${entry[0]}</td>
                <td>${entry[1]}</td>
                <td>${entry[2]}</td>
                <td><button class="action-btn" onclick="viewVoiceHistoryEntry(${entry[0]})"><i class="fas fa-eye"></i></button></td>
            `;
            historyTableBody.appendChild(row);
        });
    } catch (error) {
        console.error('Error fetching voice history:', error);
        alert('獲取語音歷史紀錄時發生錯誤');
    }
}
async function fetchVoicePermissions() {
    try {
        const response = await fetch('/api/voice-channels-permissions');
        const permissions = await response.json();
        if (!Array.isArray(permissions)) {
            throw new Error('Invalid response format');
        }
        const permissionsTableBody = document.getElementById('voice-permissions-table').querySelector('tbody');
        permissionsTableBody.innerHTML = '';
        permissions.forEach(permission => {
            const row = document.createElement('tr');
            row.innerHTML = `
                <td>${permission[0]}</td>
                <td>${permission[1]}</td>
                <td>${permission[2]}</td>
                <td>${permission[3]}</td>
                <td><button class="action-btn" onclick="viewVoicePermission(${permission[0]})"><i class="fas fa-eye"></i></button></td>
            `;
            permissionsTableBody.appendChild(row);
        });
    } catch (error) {
        console.error('Error fetching voice permissions:', error);
        alert('獲取語音權限時發生錯誤');
    }
}
async function viewVoiceChannelDetails(channelId) {
    try {
        const response = await fetch(`/api/voice-channels/${channelId}`);
        const channel = await response.json();
        alert(`頻道 ID: ${channel[0]}\n名稱: ${channel[1]}\n用戶限制: ${channel[2]}\n比特率: ${channel[3]}`);
    } catch (error) {
        console.error('Error viewing channel details:', error);
        alert('無法查看頻道詳細資訊');
    }
}
async function viewVoiceHistoryEntry(historyId) {
    try {
        const response = await fetch(`/api/voice-history/${historyId}`);
        const entry = await response.json();
        alert(`紀錄 ID: ${entry[0]}\n頻道 ID: ${entry[1]}\n用戶 ID: ${entry[2]}`);
    } catch (error) {
        console.error('Error viewing history entry:', error);
        alert('無法查看歷史紀錄詳細資訊');
    }
}
async function viewVoicePermission(permissionId) {
    try {
        const response = await fetch(`/api/voice-channels-permissions/${permissionId}`);
        const permission = await response.json();
        alert(`權限 ID: ${permission[0]}\n頻道 ID: ${permission[1]}\n用戶 ID: ${permission[2]}\n權限: ${permission[3]}`);
    } catch (error) {
        console.error('Error viewing permission:', error);
        alert('無法查看權限詳細資訊');
    }
}
async function editVoiceChannel(channelId) {
    try {
        const name = prompt('輸入新的頻道名稱:');
        if (name === null) return;
        const userLimit = prompt('輸入新的用戶限制:');
        if (userLimit === null) return;
        const bitrate = prompt('輸入新的比特率:');
        if (bitrate === null) return;
        const response = await fetch(`/api/voice-channels/${channelId}`, {
            method: 'PUT',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({ 
                name, 
                user_limit: userLimit, 
                bitrate 
            })
        });
        if (response.ok) {
            fetchVoiceChannels();
            alert('頻道已更新');
        } else {
            alert('更新失敗');
        }
    } catch (error) {
        console.error('Error editing channel:', error);
        alert('編輯頻道時發生錯誤');
    }
}
async function deleteVoiceChannel(channelId) {
    try {
        if (!confirm('確定要刪除此頻道嗎？此操作無法復原！')) {
            return;
        }
        const response = await fetch(`/api/voice-channels/${channelId}`, {
            method: 'DELETE'
        });
        if (response.ok) {
            fetchVoiceChannels();
            alert('頻道已刪除');
        } else {
            alert('刪除失敗');
        }
    } catch (error) {
        console.error('Error deleting channel:', error);
        alert('刪除頻道時發生錯誤');
    }
}
async function fetchBotMetrics() {
    try {
        const memoryResponse = await fetch('/api/bot/memory-usage');
        const memoryData = await memoryResponse.json();
        document.getElementById('memory-usage').innerText = `${memoryData.memory_usage || 'N/A'} MB`;
        const uptimeResponse = await fetch('/api/bot/uptime');
        const uptimeData = await uptimeResponse.json();
        document.getElementById('uptime').innerText = `${uptimeData.uptime || 'N/A'} 秒`;
        const latencyResponse = await fetch('/api/bot/latency');
        const latencyData = await latencyResponse.json();
        document.getElementById('latency').innerText = `${latencyData.latency || 'N/A'} ms`;
        const serversResponse = await fetch('/api/bot/connected-servers');
        const serversData = await serversResponse.json();
        document.getElementById('guild-count').innerText = `${serversData.connected_servers || 'N/A'}`;
        const voiceResponse = await fetch('/api/bot/voice-connections');
        const voiceData = await voiceResponse.json();
        document.getElementById('voice-connections').innerText = `${voiceData.voice_connections || 'N/A'}`;
    } catch (error) {
        console.error('Error fetching bot metrics:', error);
    }
}
document.addEventListener('DOMContentLoaded', () => {
    fetchBotStatus();
    fetchBotStatusDetails();
    setInterval(fetchBotStatus, 5000);
    setInterval(fetchBotStatusDetails, 5000);
    fetchMemoryUsage();
    fetchUptime();
    fetchLatency();
    fetchGuildCount();
    fetchVoiceConnections();
    fetchErrorCount();
    fetchFeatureStatus();
    fetchLogOutput();
    fetchBotMetrics();
    setInterval(fetchMemoryUsage, 5000);
    setInterval(fetchUptime, 5000);
    setInterval(fetchLatency, 5000);
    setInterval(fetchGuildCount, 5000);
    setInterval(fetchVoiceConnections, 5000);
    setInterval(fetchErrorCount, 5000);
    setInterval(fetchFeatureStatus, 5000);
    setInterval(fetchLogOutput, 15000);
    setInterval(fetchBotMetrics, 5000);
    window.onclick = function(event) {
        if (event.target.classList.contains('modal')) {
            event.target.style.display = 'none';
        }
    };
});
