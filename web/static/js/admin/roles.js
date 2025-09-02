// 全局變數
let allRoles = [];
let currentRoleId = null;

// 頁面載入時執行
document.addEventListener('DOMContentLoaded', function() {
    loadRoles();
    document.getElementById('createRoleBtn').addEventListener('click', showCreateRoleModal);
    document.getElementById('editRoleForm').addEventListener('submit', saveRoleChanges);
    document.getElementById('createRoleForm').addEventListener('submit', createNewRole);
    document.getElementById('deleteRoleBtn').addEventListener('click', showDeleteConfirm);
    document.getElementById('roleColor').addEventListener('input', updateColorPreview);
    document.getElementById('roleColorHex').addEventListener('input', updateColorFromHex);
    document.getElementById('newRoleColor').addEventListener('input', updateNewColorPreview);
    document.getElementById('newRoleColorHex').addEventListener('input', updateNewColorFromHex);
});

async function loadRoles() {
    const rolesContainer = document.getElementById('rolesList');
    try {
        let response = await fetch('/api/discord/roles', {cache:'no-store', credentials:'include'});
        if (!response.ok) {
            if(response.status===401||response.status===403){
                let txt='需要管理員登入';
                try{ const j=await response.json(); if(j.message) txt=j.message; }catch{}
                rolesContainer.innerHTML = `<div class="placeholder-text">${txt} <a href="/auth/login" style="color:#58a6ff;">登入</a></div>`;
                return;
            }
            // 嘗試解析後端錯誤訊息
            let errDetail = '';
            try { const ej = await response.json(); errDetail = ej.error || ''; } catch(_) {}
            console.warn('首次取得 /api/discord/roles 失敗，嘗試後備端點 /api/roles', errDetail);
            // 後備端點（指向同一函式，但避免暫時性路由問題）
            response = await fetch('/api/roles', {cache:'no-store', credentials:'include'});
            if (!response.ok) {
                if(response.status===401||response.status===403){
                    let txt='需要管理員登入';
                    try{ const j=await response.json(); if(j.message) txt=j.message; }catch{}
                    rolesContainer.innerHTML = `<div class="placeholder-text">${txt} <a href="/auth/login" style="color:#58a6ff;">登入</a></div>`;
                    return;
                }
                let err2 = '';
                try { const ej2 = await response.json(); err2 = ej2.error || ''; } catch(_) {}
                throw new Error(err2 || errDetail || 'Failed to fetch roles');
            }
        }
        const data = await response.json();
        if (data.error) throw new Error(data.error);
        // 後端回傳格式為 { roles: [...], source: 'live|cache' } 或直接陣列
        if (Array.isArray(data)) {
            allRoles = data;
        } else if (Array.isArray(data.roles)) {
            allRoles = data.roles;
        } else {
            throw new Error('回傳格式不正確 (缺少 roles 陣列)');
        }
        if (!allRoles.length) {
            console.warn('取得的 roles 陣列為空，可能 Discord API / 快取沒有資料');
        }
        renderRoles(allRoles);
    } catch (error) {
        console.error('Error loading roles:', error);
        rolesContainer.innerHTML = `<div class="placeholder-text">載入身分組時發生錯誤：${error.message}</div>`;
    }
}

function renderRoles(roles) {
    const rolesContainer = document.getElementById('rolesList');
    if (!Array.isArray(roles)) {
        rolesContainer.innerHTML = '<div class="placeholder-text">資料格式錯誤：非陣列</div>';
        return;
    }
    if (roles.length === 0) {
        rolesContainer.innerHTML = '<div class="placeholder-text">沒有找到任何身分組</div>';
        return;
    }
    roles.sort((a, b) => b.position - a.position);
    rolesContainer.innerHTML = '';
    roles.forEach(role => {
        const roleCard = document.createElement('div');
        roleCard.className = 'role-card';
        roleCard.setAttribute('data-role-id', role.id);
        const roleColor = role.color ? `#${role.color.toString(16).padStart(6, '0')}` : '#99aab5';
        roleCard.innerHTML = `
            <div class="role-info">
                <div class="role-color" style="background-color: ${roleColor}"></div>
                <div>
                    <div class="role-name">${role.name}</div>
                    <div class="role-meta">${role.members} 成員 • ID: ${role.id}</div>
                </div>
            </div>
            <div class="role-actions">
                <button class="role-btn" onclick="editRole('${role.id}')" title="編輯">
                    <i class="fas fa-edit"></i>
                </button>
                <button class="role-btn" onclick="showRoleMembers('${role.id}')" title="查看成員">
                    <i class="fas fa-users"></i>
                </button>
            </div>
        `;
        rolesContainer.appendChild(roleCard);
    });
}

function filterRoles() {
    const searchTerm = document.getElementById('roleSearch').value.toLowerCase();
    if (!searchTerm) {
        renderRoles(allRoles);
        return;
    }
    const filteredRoles = allRoles.filter(role => 
        role.name.toLowerCase().includes(searchTerm) || 
        role.id.includes(searchTerm)
    );
    renderRoles(filteredRoles);
}

async function editRole(roleId) {
    currentRoleId = roleId;
    try {
        const response = await fetch(`/api/discord/roles/${roleId}`);
        if (!response.ok) throw new Error('Failed to fetch role details');
        const role = await response.json();
        document.getElementById('roleId').value = role.id;
        document.getElementById('roleName').value = role.name;
        const roleColor = role.color ? `#${role.color.toString(16).padStart(6, '0')}` : '#000000';
        document.getElementById('roleColor').value = roleColor;
        document.getElementById('roleColorHex').value = roleColor;
        document.getElementById('colorPreview').style.backgroundColor = roleColor;
        document.getElementById('hoistRole').checked = role.hoist;
        document.getElementById('mentionableRole').checked = role.mentionable;
        loadPermissions(role.permissions);
        openModal('editRoleModal');
    } catch (error) {
        console.error('Error fetching role details:', error);
        alert(`載入身分組資訊失敗：${error.message}`);
    }
}

async function loadPermissions(currentPermissions) {
    const permissionsList = document.getElementById('permissionsList');
    permissionsList.innerHTML = '<div class="loading">載入權限設置...</div>';
    try {
        const response = await fetch('/api/discord/permissions');
        if (!response.ok) throw new Error('Failed to fetch permissions');
        const permissions = await response.json();
        permissionsList.innerHTML = '';
        const categories = {};
        permissions.forEach(perm => {
            if (!categories[perm.category]) {
                categories[perm.category] = [];
            }
            categories[perm.category].push(perm);
        });
        for (const category in categories) {
            const categoryDiv = document.createElement('div');
            categoryDiv.innerHTML = `<h4>${category}</h4>`;
            categories[category].forEach(perm => {
                const isChecked = (BigInt(currentPermissions) & BigInt(perm.value)) === BigInt(perm.value);
                const permItem = document.createElement('div');
                permItem.className = 'permission-item';
                permItem.innerHTML = `
                    <input type="checkbox" id="perm_${perm.name}" value="${perm.value}" 
                        ${isChecked ? 'checked' : ''} data-permission="${perm.name}">
                    <label for="perm_${perm.name}">
                        ${perm.displayName}
                        <span class="permission-info">${perm.description}</span>
                    </label>
                `;
                categoryDiv.appendChild(permItem);
            });
            permissionsList.appendChild(categoryDiv);
        }
    } catch (error) {
        console.error('Error loading permissions:', error);
        permissionsList.innerHTML = `<div class="placeholder-text">載入權限設置失敗：${error.message}</div>`;
    }
}

function updateColorPreview(e) {
    const color = e.target.value;
    document.getElementById('roleColorHex').value = color;
    document.getElementById('colorPreview').style.backgroundColor = color;
}

function updateColorFromHex(e) {
    let color = e.target.value;
    if (!color.startsWith('#')) color = '#' + color;
    if (/^#[0-9A-F]{6}$/i.test(color)) {
        document.getElementById('roleColor').value = color;
        document.getElementById('colorPreview').style.backgroundColor = color;
    }
}

function updateNewColorPreview(e) {
    const color = e.target.value;
    document.getElementById('newRoleColorHex').value = color;
    document.getElementById('newColorPreview').style.backgroundColor = color;
}

function updateNewColorFromHex(e) {
    let color = e.target.value;
    if (!color.startsWith('#')) color = '#' + color;
    if (/^#[0-9A-F]{6}$/i.test(color)) {
        document.getElementById('newRoleColor').value = color;
        document.getElementById('newColorPreview').style.backgroundColor = color;
    }
}

async function saveRoleChanges(e) {
    e.preventDefault();
    const roleId = document.getElementById('roleId').value;
    const name = document.getElementById('roleName').value;
    let color = document.getElementById('roleColorHex').value;
    if (color.startsWith('#')) color = color.substring(1);
    const hoist = document.getElementById('hoistRole').checked;
    const mentionable = document.getElementById('mentionableRole').checked;
    const permissionInputs = document.querySelectorAll('#permissionsList input[type="checkbox"]:checked');
    let permissions = BigInt(0);
    permissionInputs.forEach(input => {
        permissions |= BigInt(input.value);
    });
    try {
        const response = await fetch(`/api/discord/roles/${roleId}`, {
            method: 'PATCH',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                name,
                color: parseInt(color, 16),
                hoist,
                mentionable,
                permissions: permissions.toString()
            })
        });
        if (!response.ok) throw new Error('Failed to update role');
        const result = await response.json();
        closeModal('editRoleModal');
        loadRoles();
    } catch (error) {
        console.error('Error updating role:', error);
        alert(`更新身分組失敗：${error.message}`);
    }
}

function showCreateRoleModal() {
    document.getElementById('createRoleForm').reset();
    document.getElementById('newRoleColor').value = '#99aab5';
    document.getElementById('newRoleColorHex').value = '#99aab5';
    document.getElementById('newColorPreview').style.backgroundColor = '#99aab5';
    openModal('createRoleModal');
}

async function createNewRole(e) {
    e.preventDefault();
    const name = document.getElementById('newRoleName').value;
    let color = document.getElementById('newRoleColorHex').value;
    if (color.startsWith('#')) color = color.substring(1);
    const hoist = document.getElementById('newHoistRole').checked;
    const mentionable = document.getElementById('newMentionableRole').checked;
    try {
        const response = await fetch('/api/discord/roles', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                name,
                color: parseInt(color, 16),
                hoist,
                mentionable
            })
        });
        if (!response.ok) throw new Error('Failed to create role');
        const result = await response.json();
        closeModal('createRoleModal');
        loadRoles();
    } catch (error) {
        console.error('Error creating role:', error);
        alert(`創建身分組失敗：${error.message}`);
    }
}

async function showDeleteConfirm() {
    if (!currentRoleId) return;
    try {
        const response = await fetch(`/api/discord/roles/${currentRoleId}/members`);
        if (!response.ok) throw new Error('Failed to fetch role members');
    const data = await response.json();
    const members = Array.isArray(data) ? data : (data.members || []);
        const roleMembersDiv = document.getElementById('roleMembers');
        if (members.length === 0) {
            roleMembersDiv.innerHTML = '<p>這個身分組目前沒有任何成員。</p>';
        } else {
            roleMembersDiv.innerHTML = '<p>下列成員將會失去這個身分組：</p>';
            const membersList = document.createElement('div');
            members.slice(0, 10).forEach(member => {
                const memberItem = document.createElement('div');
                memberItem.className = 'member-item';
                const avatarUrl = member.avatar 
                    ? `https://cdn.discordapp.com/avatars/${member.id}/${member.avatar}.png` 
                    : `https://cdn.discordapp.com/embed/avatars/${parseInt(member.id) % 5}.png`;
                memberItem.innerHTML = `
                    <img src="${avatarUrl}" class="member-avatar" alt="${member.username}">
                    <span class="member-name">${member.username}</span>
                `;
                membersList.appendChild(memberItem);
            });
            if (members.length > 10) {
                const moreMembers = document.createElement('div');
                moreMembers.className = 'member-item';
                moreMembers.innerHTML = `<span class="member-name">以及其他 ${members.length - 10} 位成員...</span>`;
                membersList.appendChild(moreMembers);
            }
            roleMembersDiv.appendChild(membersList);
        }
        closeModal('editRoleModal');
        openModal('confirmDeleteModal');
    } catch (error) {
        console.error('Error fetching role members:', error);
        alert(`獲取身分組成員失敗：${error.message}`);
    }
}

async function confirmDeleteRole() {
    if (!currentRoleId) return;
    try {
        const response = await fetch(`/api/discord/roles/${currentRoleId}`, {
            method: 'DELETE'
        });
        if (!response.ok) throw new Error('Failed to delete role');
        closeModal('confirmDeleteModal');
        loadRoles();
    } catch (error) {
        console.error('Error deleting role:', error);
        alert(`刪除身分組失敗：${error.message}`);
    }
}

async function showRoleMembers(roleId) {
    currentRoleId = roleId;
    try {
        const response = await fetch(`/api/discord/roles/${roleId}/members`);
        if (!response.ok) throw new Error('Failed to fetch role members');
    const data = await response.json();
    const members = Array.isArray(data) ? data : (data.members || []);
        const roleMembersDiv = document.getElementById('roleMembers');
        if (members.length === 0) {
            roleMembersDiv.innerHTML = '<p>這個身分組目前沒有任何成員。</p>';
        } else {
            roleMembersDiv.innerHTML = `<p>擁有此身分組的成員（${members.length}人）：</p>`;
            const membersList = document.createElement('div');
            members.forEach(member => {
                const memberItem = document.createElement('div');
                memberItem.className = 'member-item';
                const avatarUrl = member.avatar 
                    ? `https://cdn.discordapp.com/avatars/${member.id}/${member.avatar}.png` 
                    : `https://cdn.discordapp.com/embed/avatars/${parseInt(member.id) % 5}.png`;
                memberItem.innerHTML = `
                    <img src="${avatarUrl}" class="member-avatar" alt="${member.username}">
                    <span class="member-name">${member.username}</span>
                `;
                membersList.appendChild(memberItem);
            });
            roleMembersDiv.appendChild(membersList);
        }
        openModal('confirmDeleteModal');
    } catch (error) {
        console.error('Error fetching role members:', error);
        alert(`獲取身分組成員失敗：${error.message}`);
    }
}

function openModal(modalId) {
    document.getElementById(modalId).style.display = 'block';
}

function closeModal(modalId) {
    document.getElementById(modalId).style.display = 'none';
}
