from flask import Blueprint, request, jsonify
import requests  # Discord API 請求
from datetime import datetime
import traceback
from web.routes.auth_admin import admin_required
from config import Config
from shared_config import bot

bp = Blueprint('admin_roles', __name__)

# ================= Mongo 快取/回退支援 =================
try:  # 延遲導入，避免 Mongo 未配置時整體崩潰
    from web.db_mongo import get_note_db
    _roles_col = get_note_db()['discord_roles']
    _roles_members_col = get_note_db()['discord_role_members']
except Exception:  # pragma: no cover - 若 Mongo 不可用則使用 None 以便後續條件判斷
    _roles_col = None
    _roles_members_col = None

# ============ 頁面視圖 (供導航使用) ============
@bp.route('/admin/roles')
@admin_required
def admin_roles():
    """身分組管理主頁 (僅回傳模板)"""
    return jsonify({'error': 'roles.html 模板遺失'}) if False else __import__('flask').render_template('admin/roles.html')

@bp.route('/api/roles')
@admin_required
def get_roles():
    return get_discord_roles()

@bp.route('/api/discord/roles')
@admin_required
def get_discord_roles():
    try:
        # 1) 優先 bot 快取
        if bot and bot.is_ready():
            try:
                guild = bot.get_guild(int(Config.GUILD_ID))
                if guild:
                    role_counts = {}
                    for m in guild.members:
                        for r in m.roles:
                            role_counts[str(r.id)] = role_counts.get(str(r.id), 0) + 1
                    g_roles = []
                    for r in guild.roles:
                        g_roles.append({
                            'id': str(r.id),
                            'name': r.name,
                            'color': r.color.value if hasattr(r.color, 'value') else getattr(r.color, 'value', 0),
                            'position': getattr(r, 'position', 0),
                            'hoist': getattr(r, 'hoist', False),
                            'mentionable': getattr(r, 'mentionable', False),
                            'managed': getattr(r, 'managed', False),
                            'permissions': str(getattr(r, 'permissions', 0).value if hasattr(r, 'permissions') and hasattr(r.permissions, 'value') else int(getattr(r, 'permissions', 0))),
                            'members': role_counts.get(str(r.id), 0)
                        })
                    # PyMongo Collection 不支援直接布林判斷
                    if _roles_col is not None:
                        for role_doc in g_roles:
                            try:
                                _roles_col.update_one({'id': role_doc['id']}, {'$set': {**role_doc, 'fetched_at': datetime.utcnow().isoformat()}}, upsert=True)
                            except Exception as ce:  # pragma: no cover
                                print(f"[Mongo] upsert role cache (bot) failed: {ce}")
                    return jsonify({'roles': g_roles, 'source': 'bot-cache'})
            except Exception as be:
                print(f"[Roles] bot cache retrieval failed: {be}")

        headers = {
            'Authorization': f'Bot {Config.DISCORD_TOKEN}',
            'Content-Type': 'application/json'
        }
        resp = requests.get(
            f'https://discord.com/api/v9/guilds/{Config.GUILD_ID}/roles',
            headers=headers,
            timeout=10
        )
        if resp.status_code != 200:
            err_body = ''
            try:
                err_body = resp.text[:300]
            except Exception:
                pass
            if _roles_col is not None:
                cached_roles = list(_roles_col.find({}, {'_id': 0}))
                if cached_roles:
                    return jsonify({'roles': cached_roles, 'source': 'cache-api-fallback', 'api_status': resp.status_code, 'api_error': err_body})
            return jsonify({'error': '無法獲取身分組 (API failed, no cache)', 'api_status': resp.status_code, 'api_error': err_body}), 500

        roles = resp.json()
        role_counts = {}
        try:
            mem_resp = requests.get(
                f'https://discord.com/api/v9/guilds/{Config.GUILD_ID}/members?limit=1000',
                headers=headers,
                timeout=15
            )
            if mem_resp.status_code == 200:
                members = mem_resp.json()
                for member in members:
                    for rid in member.get('roles', []):
                        role_counts[rid] = role_counts.get(rid, 0) + 1
        except Exception as me:
            print(f"[Roles] member fetch failed: {me}")

        for role in roles:
            role['members'] = role_counts.get(role['id'], 0)
            if _roles_col is not None:
                try:
                    cache_doc = {**role, 'fetched_at': datetime.utcnow().isoformat()}
                    _roles_col.update_one({'id': role['id']}, {'$set': cache_doc}, upsert=True)
                except Exception as ce:
                    print(f"[Mongo] upsert role cache failed: {ce}")
        return jsonify({'roles': roles, 'source': 'live'})
    except Exception as e:
        print(f"Error fetching roles: {e}")
        traceback.print_exc()
        if _roles_col is not None:
            try:
                cached_roles = list(_roles_col.find({}, {'_id': 0}))
                if cached_roles:
                    return jsonify({'roles': cached_roles, 'source': 'cache-error-fallback'}), 200
            except Exception:
                pass
        return jsonify({'error': '伺服器錯誤 (no cache)'}), 500

@bp.route('/api/members/<member_id>/roles', methods=['GET'])
@admin_required
def get_member_roles(member_id):
    try:
        headers = {
            'Authorization': f'Bot {Config.DISCORD_TOKEN}',
            'Content-Type': 'application/json'
        }
        response = requests.get(
            f'https://discord.com/api/v9/guilds/{Config.GUILD_ID}/members/{member_id}',
            headers=headers
        )
        if response.status_code != 200:
            return jsonify({'error': '無法獲取成員身分組'}), 500
        member = response.json()
        return jsonify(member.get('roles', []))
    except Exception as e:
        print(f"Error fetching member roles: {e}")
        return jsonify({'error': '伺服器錯誤'}), 500

@bp.route('/api/discord/roles/<role_id>/members')
@admin_required
def get_role_members(role_id):
    try:
        headers = {
            'Authorization': f'Bot {Config.DISCORD_TOKEN}',
            'Content-Type': 'application/json'
        }
        
        response = requests.get(
            f'https://discord.com/api/v9/guilds/{Config.GUILD_ID}/members?limit=1000',
            headers=headers
        )
        
        if response.status_code != 200:
            return jsonify({'error': '無法獲取伺服器成員'}), 500
            
        all_members = response.json()
        
        role_members = []
        for member in all_members:
            if role_id in member.get('roles', []):
                role_members.append({
                    'id': member['user']['id'],
                    'username': member['user'].get('global_name') or member['user']['username'],
                    'avatar': member['user'].get('avatar'),
                    'nick': member.get('nick')
                })

        # 快取成員列表（可能較大，僅存 id 與時間戳）
        if _roles_members_col is not None:
            try:
                _roles_members_col.update_one(
                    {'role_id': role_id},
                    {'$set': {
                        'role_id': role_id,
                        'member_ids': [m['id'] for m in role_members],
                        'count': len(role_members),
                        'fetched_at': datetime.utcnow().isoformat()
                    }},
                    upsert=True
                )
            except Exception as ce:  # pragma: no cover
                print(f"[Mongo] upsert role_members cache failed: {ce}")
        return jsonify({'members': role_members, 'count': len(role_members)})
    except Exception as e:
        print(f"Error fetching role members: {e}")
        traceback.print_exc()
        # 回退成員快取
        if _roles_members_col is not None:
            try:
                cached = _roles_members_col.find_one({'role_id': role_id}, {'_id': 0})
                if cached:
                    return jsonify({'members': [{'id': mid} for mid in cached.get('member_ids', [])], 'count': cached.get('count', 0), 'source': 'cache'}), 200
            except Exception:
                pass
        return jsonify({'error': str(e)}), 500

@bp.route('/api/discord/permissions')
@admin_required
def get_discord_permissions():
    permissions = [
        {
            'name': 'CREATE_INSTANT_INVITE',
            'value': '1',
            'displayName': '建立邀請',
            'description': '允許成員創建伺服器邀請連結',
            'category': '通用權限'
        },
        {
            'name': 'KICK_MEMBERS',
            'value': '2',
            'displayName': '踢出成員',
            'description': '允許成員踢出其他成員',
            'category': '成員管理'
        },
        {
            'name': 'BAN_MEMBERS',
            'value': '4',
            'displayName': '封鎖成員',
            'description': '允許成員封鎖其他成員',
            'category': '成員管理'
        },
        {
            'name': 'ADMINISTRATOR',
            'value': '8',
            'displayName': '管理員',
            'description': '擁有所有權限，可以繞過所有頻道權限限制',
            'category': '高級權限'
        },
        {
            'name': 'MANAGE_CHANNELS',
            'value': '16',
            'displayName': '管理頻道',
            'description': '允許成員創建、編輯和刪除頻道',
            'category': '頻道管理'
        },
        {
            'name': 'MANAGE_GUILD',
            'value': '32',
            'displayName': '管理伺服器',
            'description': '允許成員更改伺服器名稱、圖標等設置',
            'category': '高級權限'
        },
        {
            'name': 'ADD_REACTIONS',
            'value': '64',
            'displayName': '新增反應',
            'description': '允許成員為訊息添加新的反應',
            'category': '文字頻道'
        },
        {
            'name': 'VIEW_AUDIT_LOG',
            'value': '128',
            'displayName': '查看審核日誌',
            'description': '允許成員查看伺服器的審核日誌',
            'category': '高級權限'
        },
        {
            'name': 'PRIORITY_SPEAKER',
            'value': '256',
            'displayName': '優先發言',
            'description': '允許成員在語音頻道中被優先聽到',
            'category': '語音頻道'
        },
        {
            'name': 'STREAM',
            'value': '512',
            'displayName': '視訊',
            'description': '允許成員在語音頻道中共享畫面',
            'category': '語音頻道'
        },
        {
            'name': 'VIEW_CHANNEL',
            'value': '1024',
            'displayName': '查看頻道',
            'description': '允許成員查看頻道',
            'category': '通用權限'
        },
        {
            'name': 'SEND_MESSAGES',
            'value': '2048',
            'displayName': '發送訊息',
            'description': '允許成員在文字頻道中發送訊息',
            'category': '文字頻道'
        },
        {
            'name': 'SEND_TTS_MESSAGES',
            'value': '4096',
            'displayName': '發送TTS訊息',
            'description': '允許成員發送文字轉語音訊息',
            'category': '文字頻道'
        },
        {
            'name': 'MANAGE_MESSAGES',
            'value': '8192',
            'displayName': '管理訊息',
            'description': '允許成員刪除其他成員的訊息',
            'category': '文字頻道'
        },
        {
            'name': 'EMBED_LINKS',
            'value': '16384',
            'displayName': '嵌入連結',
            'description': '允許成員的連結自動嵌入預覽',
            'category': '文字頻道'
        },
        {
            'name': 'ATTACH_FILES',
            'value': '32768',
            'displayName': '附加檔案',
            'description': '允許成員上傳檔案',
            'category': '文字頻道'
        },
        {
            'name': 'READ_MESSAGE_HISTORY',
            'value': '65536',
            'displayName': '查看訊息歷史',
            'description': '允許成員查看頻道的訊息歷史',
            'category': '文字頻道'
        },
        {
            'name': 'MENTION_EVERYONE',
            'value': '131072',
            'displayName': '提及 @everyone/@here',
            'description': '允許成員使用 @everyone 和 @here',
            'category': '文字頻道'
        },
        {
            'name': 'USE_EXTERNAL_EMOJIS',
            'value': '262144',
            'displayName': '使用外部表情符號',
            'description': '允許成員使用來自其他伺服器的表情符號',
            'category': '文字頻道'
        },
        {
            'name': 'CONNECT',
            'value': '1048576',
            'displayName': '連接語音',
            'description': '允許成員連接到語音頻道',
            'category': '語音頻道'
        },
        {
            'name': 'SPEAK',
            'value': '2097152',
            'displayName': '語音發言',
            'description': '允許成員在語音頻道中發言',
            'category': '語音頻道'
        },
        {
            'name': 'MUTE_MEMBERS',
            'value': '4194304',
            'displayName': '靜音成員',
            'description': '允許成員將其他成員靜音',
            'category': '語音頻道'
        },
        {
            'name': 'DEAFEN_MEMBERS',
            'value': '8388608',
            'displayName': '拒聽成員',
            'description': '允許成員將其他成員拒聽',
            'category': '語音頻道'
        },
        {
            'name': 'MOVE_MEMBERS',
            'value': '16777216',
            'displayName': '移動成員',
            'description': '允許成員將其他成員移動到不同的語音頻道',
            'category': '語音頻道'
        },
        {
            'name': 'USE_VAD',
            'value': '33554432',
            'displayName': '使用語音活動',
            'description': '允許成員使用語音活動檢測',
            'category': '語音頻道'
        },
        {
            'name': 'CHANGE_NICKNAME',
            'value': '67108864',
            'displayName': '更改暱稱',
            'description': '允許成員更改自己的暱稱',
            'category': '成員管理'
        },
        {
            'name': 'MANAGE_NICKNAMES',
            'value': '134217728',
            'displayName': '管理暱稱',
            'description': '允許成員更改其他成員的暱稱',
            'category': '成員管理'
        },
        {
            'name': 'MANAGE_ROLES',
            'value': '268435456',
            'displayName': '管理身分組',
            'description': '允許成員創建和編輯身分組',
            'category': '高級權限'
        },
        {
            'name': 'MANAGE_WEBHOOKS',
            'value': '536870912',
            'displayName': '管理 Webhooks',
            'description': '允許成員創建、編輯和刪除 Webhooks',
            'category': '高級權限'
        },
        {
            'name': 'MANAGE_EMOJIS',
            'value': '1073741824',
            'displayName': '管理表情符號',
            'description': '允許成員上傳和管理伺服器表情符號',
            'category': '高級權限'
        }
    ]
    
    return jsonify(permissions)

@bp.route('/api/discord/roles', methods=['POST'])
@admin_required
def create_discord_role():
    try:
        data = request.json
        headers = {
            'Authorization': f'Bot {Config.DISCORD_TOKEN}',
            'Content-Type': 'application/json'
        }
        
        role_data = {
            'name': data.get('name', 'New Role'),
            'color': data.get('color', 0),
            'hoist': data.get('hoist', False),
            'permissions': data.get('permissions', 0),
            'mentionable': data.get('mentionable', False)
        }
        
        response = requests.post(
            f'https://discord.com/api/v9/guilds/{Config.GUILD_ID}/roles',
            headers=headers,
            json=role_data
        )
        
        if response.status_code != 200:
            return jsonify({'error': f'Failed to create role: {response.text}'}), 500

        role_resp = response.json()
        if _roles_col is not None:
            try:
                _roles_col.update_one({'id': role_resp['id']}, {'$set': {**role_resp, 'fetched_at': datetime.utcnow().isoformat()}}, upsert=True)
            except Exception as ce:  # pragma: no cover
                print(f"[Mongo] cache create role failed: {ce}")
        return jsonify(role_resp)
    except Exception as e:
        print(f"Error creating role: {str(e)}")
        return jsonify({'error': str(e)}), 500

@bp.route('/api/roles', methods=['POST'])
@admin_required
def create_role():
    return create_discord_role()

@bp.route('/api/discord/roles/<role_id>', methods=['PATCH'])
@admin_required
def update_discord_role(role_id):
    try:
        data = request.json
        headers = {
            'Authorization': f'Bot {Config.DISCORD_TOKEN}',
            'Content-Type': 'application/json'
        }
        
        print(f"Updating role {role_id} with data: {data}")
        
        role_data = {
            'name': data.get('name'),
            'color': data.get('color'),
            'hoist': data.get('hoist'),
            'permissions': int(data.get('permissions', 0)),
            'mentionable': data.get('mentionable', False)
        }
        
        role_data = {k: v for k, v in role_data.items() if v is not None}
        
        print(f"Processed role data for API: {role_data}")
        
        response = requests.patch(
            f'https://discord.com/api/v9/guilds/{Config.GUILD_ID}/roles/{role_id}',
            headers=headers,
            json=role_data
        )
        
        if response.status_code != 200:
            print(f"Discord API Error: {response.status_code} - {response.text}")
            return jsonify({'error': f'Failed to update role: {response.text}'}), 500

        role_resp = response.json()
        if _roles_col is not None:
            try:
                _roles_col.update_one({'id': role_resp['id']}, {'$set': {**role_resp, 'fetched_at': datetime.utcnow().isoformat()}}, upsert=True)
            except Exception as ce:  # pragma: no cover
                print(f"[Mongo] cache update role failed: {ce}")
        return jsonify(role_resp)
    except Exception as e:
        print(f"Error updating role: {str(e)}")
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

@bp.route('/api/roles/<role_id>', methods=['PUT'])
@admin_required
def update_role(role_id):
    return update_discord_role(role_id)

@bp.route('/api/discord/roles/<role_id>', methods=['DELETE'])
@admin_required
def delete_discord_role(role_id):
    try:
        headers = {
            'Authorization': f'Bot {Config.DISCORD_TOKEN}',
            'Content-Type': 'application/json'
        }
        
        response = requests.delete(
            f'https://discord.com/api/v9/guilds/{Config.GUILD_ID}/roles/{role_id}',
            headers=headers
        )
        
        if response.status_code != 204:
            return jsonify({'error': f'Failed to delete role: {response.text}'}), 500

        if _roles_col is not None:
            try:
                _roles_col.delete_one({'id': role_id})
                if _roles_members_col is not None:
                    _roles_members_col.delete_one({'role_id': role_id})
            except Exception as ce:  # pragma: no cover
                print(f"[Mongo] cache delete role failed: {ce}")
        return jsonify({'success': True})
    except Exception as e:
        print(f"Error deleting role: {str(e)}")
        return jsonify({'error': str(e)}), 500

@bp.route('/api/roles/<role_id>', methods=['DELETE'])
@admin_required
def delete_role(role_id):
    return delete_discord_role(role_id)
