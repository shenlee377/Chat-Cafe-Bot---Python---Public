from flask import Blueprint, render_template, redirect, url_for, session, request, jsonify
import requests
import traceback  # 錯誤追蹤
from datetime import datetime
# 從 auth_admin 模塊導入 admin_required 裝飾器
from web.routes.auth_admin import admin_required
from config import Config
from shared_config import bot, queue_update
try:
    from web.db_mongo import get_cache, set_cache
except Exception:
    def get_cache(*a, **k):
        return None
    def set_cache(*a, **k):
        pass

bp = Blueprint('admin_channels_and_categories', __name__)

@bp.route('/api/channels')
@admin_required
def get_channels():
    try:
        headers = {
            'Authorization': f'Bot {Config.DISCORD_TOKEN}',
            'Content-Type': 'application/json'
        }
        response = requests.get(
            f'https://discord.com/api/v9/guilds/{Config.GUILD_ID}/channels',
            headers=headers
        )
        if response.status_code != 200:
            raise Exception('Failed to get channels')
        raw_channels = response.json()
        # 標準化格式
        channels = []
        for ch in raw_channels:
            channels.append({
                'id': str(ch.get('id')),
                'name': ch.get('name'),
                'type': ch.get('type'),
                'parent_id': ch.get('parent_id') if 'parent_id' in ch else None
            })
        return jsonify(channels)
    except Exception as e:
        print(f"Error getting channels: {str(e)}")
        return jsonify({'error': f'Failed to get channels: {str(e)}'}), 500

@bp.route('/api/channels/<channel_id>', methods=['PUT'])
@admin_required
def update_channel(channel_id):
    data = request.json
    try:
        headers = {
            'Authorization': f'Bot {Config.DISCORD_TOKEN}',
            'Content-Type': 'application/json'
        }
        response = requests.patch(
            f'https://discord.com/api/v9/channels/{channel_id}',
            headers=headers,
            json=data
        )
        
        if response.status_code != 200:
            raise Exception('Failed to update channel')
        
        return jsonify({'success': True})
    except Exception as e:
        print(f"Error updating channel: {str(e)}")
        return jsonify({'error': f'Failed to update channel: {str(e)}'}), 500

@bp.route('/api/channels', methods=['POST'])
@admin_required
def create_channel():
    data = request.json
    try:
        headers = {
            'Authorization': f'Bot {Config.DISCORD_TOKEN}',
            'Content-Type': 'application/json'
        }
        response = requests.post(
            f'https://discord.com/api/v9/guilds/{Config.GUILD_ID}/channels',
            headers=headers,
            json=data
        )
        
        if response.status_code != 201:
            raise Exception('Failed to create channel')
        
        return jsonify({'success': True})
    except Exception as e:
        print(f"Error creating channel: {str(e)}")
        return jsonify({'error': f'Failed to create channel: {str(e)}'}), 500

@bp.route('/api/channels/<channel_id>', methods=['DELETE'])
@admin_required
def delete_channel(channel_id):
    try:
        headers = {
            'Authorization': f'Bot {Config.DISCORD_TOKEN}',
            'Content-Type': 'application/json'
        }
        response = requests.delete(
            f'https://discord.com/api/v9/channels/{channel_id}',
            headers=headers
        )
        
        if response.status_code != 204:
            raise Exception('Failed to delete channel')
        
        return jsonify({'success': True})
    except Exception as e:
        print(f"Error deleting channel: {e}")
        return jsonify({'error': f'Failed to delete channel: {str(e)}'}), 500

@bp.route('/api/channels/<channel_id>/permissions', methods=['PUT'])
@admin_required
def update_channel_permissions(channel_id):
    try:
        data = request.json
        
        # 檢查參數是否完整
        required_fields = ['id', 'type', 'permission', 'action']
        for field in required_fields:
            if field not in data:
                return jsonify({'error': f'Missing required field: {field}'}), 400
        
        # 強制轉換類型確保安全
        target_id = str(data['id'])
        target_type = int(data['type'])  # 0 是角色，1 是成員
        permission = int(data['permission'])
        action = str(data['action'])  # allow, deny, neutral
        
        # 獲取當前權限設置
        headers = {
            'Authorization': f'Bot {Config.DISCORD_TOKEN}',
            'Content-Type': 'application/json'
        }
        
        channel_response = requests.get(
            f'https://discord.com/api/v9/channels/{channel_id}',
            headers=headers
        )
        
        if channel_response.status_code != 200:
            return jsonify({'error': f'Could not get channel details: {channel_response.status_code}'}), 500
        
        channel_data = channel_response.json()
        overwrites = channel_data.get('permission_overwrites', [])
        
        # 尋找目標的現有權限設置
        target_overwrite = None
        for overwrite in overwrites:
            if str(overwrite.get('id')) == target_id and overwrite.get('type') == target_type:
                target_overwrite = overwrite
                break
        
        # 計算新的允許和拒絕值
        allow_value = 0
        deny_value = 0
        
        if target_overwrite:
            allow_value = int(target_overwrite.get('allow', 0))
            deny_value = int(target_overwrite.get('deny', 0))
        
        # 根據動作修改權限值
        if action == 'allow':
            allow_value |= permission  # 設置允許位
            deny_value &= ~permission  # 清除拒絕位
        elif action == 'deny':
            deny_value |= permission  # 設置拒絕位
            allow_value &= ~permission  # 清除允許位
        elif action == 'neutral':
            allow_value &= ~permission  # 清除允許位
            deny_value &= ~permission  # 清除拒絕位
        
        # 準備更新資料
        permission_data = {
            'id': target_id,
            'type': target_type,
            'allow': str(allow_value),
            'deny': str(deny_value)
        }
        
        # 發送更新請求
        update_response = requests.put(
            f'https://discord.com/api/v9/channels/{channel_id}/permissions/{target_id}',
            headers=headers,
            json=permission_data
        )
        
        if update_response.status_code not in [200, 201, 204]:
            return jsonify({
                'error': f'Failed to update permissions: {update_response.status_code}',
                'details': update_response.text
            }), 500
        
        # 透過 queue_update 進入 Mongo 佇列
        queue_update({
            'type': 'update_channel_permissions',
            'channel_id': int(channel_id),
            'permissions': permission_data,
            'timestamp': datetime.now().isoformat()
        })
        
        return jsonify({'success': True})
        
    except Exception as e:
        error_message = f"Error updating channel permissions: {str(e)}"
        print(error_message)
        traceback.print_exc()
        return jsonify({'error': error_message}), 500

@bp.route('/api/channels/bulk', methods=['PUT'])
@admin_required
def bulk_update_channels():
    data = request.json
    queue_update({
        'type': 'bulk_channel_update',
        'updates': data,
        'timestamp': datetime.now().isoformat()
    })
    return jsonify({'success': True})

@bp.route('/api/channels/categories', methods=['GET', 'POST'])
@admin_required
def manage_categories():
    if (request.method == 'GET'):
        # 僅使用 Mongo 快取；若無資料回傳空陣列
        try:
            data = get_cache('channel_cache') or {}
            categories = [ch for ch in data.values() if (ch.get('type') == 'category')]
            return jsonify(categories)
        except Exception as e:
            return jsonify({'error': f'取得分類失敗: {e}' }), 500
            
    elif (request.method == 'POST'):
        data = request.json
        queue_update({
            'type': 'create_category',
            'category_data': data
        })
        return jsonify({'success': True})
    
@bp.route('/api/admin/members', methods=['GET', 'POST'])
@admin_required
def manage_members():
    from web.db_mongo import users_col, upsert_user_account
    if request.method == 'GET':
        try:
            docs = list(users_col().find({}, {'account':1,'display_name':1,'is_admin':1}))
            members = []
            for d in docs:
                members.append({
                    'id': str(d.get('_id')),
                    'name': d.get('display_name') or d.get('account'),
                    'role': 'admin' if d.get('is_admin') else 'user'
                })
            return jsonify(members)
        except Exception as e:
            return jsonify({'error': str(e)}), 500
    if request.method == 'POST':
        try:
            data = request.json or {}
            account = data.get('account') or data.get('name')
            if not account:
                return jsonify({'error':'account required'}), 400
            doc = upsert_user_account(account, password_hash=None, is_admin=(data.get('role')=='admin'))
            return jsonify({'success': True, 'id': str(doc.get('_id'))}), 201
        except Exception as e:
            return jsonify({'error': str(e)}), 500

@bp.route('/api/admin/members/<int:member_id>', methods=['PUT', 'DELETE'])
@admin_required
def manage_member(member_id):
    from bson import ObjectId
    from web.db_mongo import users_col
    if request.method == 'PUT':
        try:
            data = request.json or {}
            role = data.get('role')
            name = data.get('name')
            update = {}
            if role is not None:
                update['is_admin'] = (role=='admin')
            if name:
                update['display_name'] = name
            if not update:
                return jsonify({'error':'no fields to update'}), 400
            users_col().update_one({'_id': ObjectId(str(member_id))}, {'$set': update})
            return jsonify({'success': True})
        except Exception as e:
            return jsonify({'error': str(e)}), 500

@bp.route('/api/admin/pending-updates', methods=['GET'])
@admin_required
def list_pending_updates():
    try:
        from web.db_mongo import pending_updates_col
        status = request.args.get('status')  # optional filter
        q = {}
        if status:
            q['status'] = status
        docs = list(pending_updates_col().find(q).sort('created_at', -1).limit(200))
        def norm(d):
            d2 = {
                'id': str(d.get('_id')),
                'type': d.get('type'),
                'status': d.get('status'),
                'created_at': d.get('created_at'),
                'updated_at': d.get('updated_at'),
            }
            if 'error' in d:
                d2['error'] = d['error']
            return d2
        return jsonify([norm(d) for d in docs])
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@bp.route('/api/discord/members', methods=['GET'])
@admin_required
def fetch_discord_members():
    try:
        # 分頁參數
        page = int(request.args.get('page', 1))
        limit = int(request.args.get('limit', 25))  # 每頁 25 個成員
        
        headers = {
            'Authorization': f'Bot {Config.DISCORD_TOKEN}'
        }

        # 取得伺服器的成員數量
        try:
            # 先嘗試從 Discord API 獲取伺服器資訊
            guild_response = requests.get(
                f'https://discord.com/api/v9/guilds/{Config.GUILD_ID}?with_counts=true',
                headers=headers
            )
            
            if guild_response.status_code == 200:
                guild_data = guild_response.json()
                # 使用 Discord API 返回的確切成員數量
                estimated_total = guild_data.get('approximate_member_count', 1000)
            else:
                # 如果無法獲取，使用預設的較大數值
                estimated_total = 1000  # 預設為 1000 個成員
        except Exception as e:
            print(f"Error getting guild member count: {e}")
            estimated_total = 1000  # 出錯時使用預設值
        
        # 計算總頁數
        total_pages = (estimated_total + limit - 1) // limit
        
        # 計算跳過的成員數量
        offset = (page - 1) * limit

        # 實際獲取指定頁的成員
        # Discord API 不支持 offset，這裡使用循環請求來模擬分頁
        members = []
        after = "0"  # 從頭開始
        
        # 獲取先前頁的最後一個成員 ID
        for i in range(0, offset, 100):  # Discord API 一次最多返回 100 個
            temp_limit = min(100, offset - i)
            if temp_limit <= 0:
                break
                
            temp_response = requests.get(
                f'https://discord.com/api/v9/guilds/{Config.GUILD_ID}/members?limit={temp_limit}&after={after}',
                headers=headers
            )
            
            if temp_response.status_code != 200:
                return jsonify({'error': 'Failed to fetch members from Discord API'}), temp_response.status_code
                
            temp_members = temp_response.json()
            if not temp_members:
                break
                
            after = temp_members[-1]['user']['id']
        
        # 獲取當前頁的成員
        current_page_response = requests.get(
            f'https://discord.com/api/v9/guilds/{Config.GUILD_ID}/members?limit={limit}&after={after}',
            headers=headers
        )
        
        if current_page_response.status_code != 200:
            return jsonify({'error': 'Failed to fetch members from Discord API'}), current_page_response.status_code
            
        current_page_members = current_page_response.json()
        
        # 返回分頁資料
        return jsonify({
            'members': current_page_members,
            'currentPage': page,
            'totalPages': total_pages,
            'totalMembers': estimated_total
        })
        
    except Exception as e:
        print(f"Error in fetch_discord_members: {str(e)}")
        return jsonify({'error': str(e)}), 500

@bp.route('/api/discord/member/<int:member_id>', methods=['GET'])
@admin_required
def get_member_details(member_id):
    try:
        headers = {
            'Authorization': f'Bot {Config.DISCORD_TOKEN}'
        }

        # Discord API URL to fetch member details
        url = f'https://discord.com/api/v9/guilds/{Config.GUILD_ID}/members/{member_id}'
        response = requests.get(url, headers=headers)

        if response.status_code != 200:
            return jsonify({'error': 'Failed to fetch member details'}), response.status_code

        member = response.json()

        # Fetch user details for additional information
        user_url = f'https://discord.com/api/v9/users/{member_id}'
        user_response = requests.get(user_url, headers=headers)

        if user_response.status_code == 200:
            user_data = user_response.json()
            member['user'] = user_data

        return jsonify(member)
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@bp.route('/api/channels/<channel_id>', methods=['GET'])
@admin_required
def get_channel_details(channel_id):
    try:
        headers = {
            'Authorization': f'Bot {Config.DISCORD_TOKEN}',
            'Content-Type': 'application/json'
        }
        # 获取频道基本信息
        response = requests.get(
            f'https://discord.com/api/v9/channels/{channel_id}',
            headers=headers
        )
        
        if response.status_code != 200:
            raise Exception(f'Failed to get channel details: {response.text}')
        
        channel_data = response.json()
        
        # 如果是语音频道，获取更多详细信息
        if channel_data.get('type') == 2:  # 2 是语音频道类型
            # 获取频道内的成员
            try:
                # 获取该频道的连接成员 (这需要通过 Bot 实例才能完整获取)
                connected_members = []
                if bot and bot.is_ready():
                    guild = bot.get_guild(int(Config.GUILD_ID))
                    if guild:
                        channel = guild.get_channel(int(channel_id))
                        if channel:
                            connected_members = [
                                {
                                    'id': str(member.id),
                                    'name': member.name,
                                    'display_name': member.display_name,
                                    'avatar_url': str(member.avatar.url) if member.avatar else None
                                }
                                for member in channel.members
                            ]
                
                channel_data['connected_members'] = connected_members
            except Exception as e:
                print(f"Error getting channel members: {str(e)}")
                channel_data['connected_members'] = []
                
            # 获取权限覆盖
            try:
                permission_overrides = []
                for target_id, override in channel_data.get('permission_overwrites', []):
                    # 尝试确定这是角色还是用户
                    target_type = override.get('type', 0)
                    target_info = {
                        'id': target_id,
                        'type': 'role' if target_type == 0 else 'member',
                        'name': 'Unknown'
                    }
                    
                    # 如果是角色，尝试获取角色名称
                    if target_type == 0:
                        role_response = requests.get(
                            f'https://discord.com/api/v9/guilds/{Config.GUILD_ID}/roles',
                            headers=headers
                        )
                        if role_response.status_code == 200:
                            roles = role_response.json()
                            for role in roles:
                                if role['id'] == target_id:
                                    target_info['name'] = role['name']
                                    break
                    
                    # 如果是用户，尝试获取用户名称
                    else:
                        user_response = requests.get(
                            f'https://discord.com/api/v9/users/{target_id}',
                            headers=headers
                        )
                        if user_response.status_code == 200:
                            user = user_response.json()
                            target_info['name'] = user.get('username', 'Unknown User')
                    
                    permission_overrides.append({
                        'target': target_info,
                        'allow': override.get('allow', 0),
                        'deny': override.get('deny', 0)
                    })
                
                channel_data['permission_overrides_info'] = permission_overrides
            except Exception as e:
                print(f"Error getting permission overrides: {str(e)}")
                channel_data['permission_overrides_info'] = []
        
        # 获取父分类
        if 'parent_id' in channel_data and channel_data['parent_id']:
            try:
                parent_response = requests.get(
                    f'https://discord.com/api/v9/channels/{channel_data["parent_id"]}',
                    headers=headers
                )
                if parent_response.status_code == 200:
                    parent_data = parent_response.json()
                    channel_data['parent_name'] = parent_data.get('name', 'Unknown Category')
                else:
                    channel_data['parent_name'] = 'Unknown Category'
            except Exception as e:
                print(f"Error getting parent category: {str(e)}")
                channel_data['parent_name'] = 'Unknown Category'
        else:
            channel_data['parent_name'] = None
        
        print(f"Returning channel data for {channel_id}: {channel_data}")
        return jsonify(channel_data)
    except Exception as e:
        error_message = f"Error getting channel details: {str(e)}"
        print(error_message)
        traceback.print_exc()
        return jsonify({'error': error_message}), 500

@bp.route('/api/discord/channels')
@admin_required
def get_discord_channels():
    try:
        # 檢查機器人是否已準備就緒
        if bot and bot.is_ready():
            try:
                guild = bot.get_guild(int(Config.GUILD_ID))
                if guild:
                    all_channels = []
                    for ch in guild.channels:
                        all_channels.append({
                            'id': str(ch.id),
                            'name': ch.name,
                            'type': getattr(ch, 'type', {}).value if hasattr(ch, 'type') else 0,
                            'parent_id': str(ch.category_id) if ch.category_id else None,
                            'position': getattr(ch, 'position', 0)
                        })
                    channel_dict = {str(ch['id']): ch for ch in all_channels}
                    try:
                        set_cache('channel_cache', channel_dict, ttl_seconds=120)
                    except Exception:
                        pass
                    return jsonify(all_channels)
            except Exception as bot_error:
                print(f"Error getting channels from bot: {str(bot_error)}")
                traceback.print_exc()
        
        # 使用 Discord API 獲取頻道列表
        headers = {
            'Authorization': f'Bot {Config.DISCORD_TOKEN}',
            'Content-Type': 'application/json'
        }
        response = requests.get(
            f'https://discord.com/api/v9/guilds/{Config.GUILD_ID}/channels',
            headers=headers
        )
        if response.status_code != 200:
            if response.status_code == 503:
                # API 不可用時，只嘗試 Mongo 快取
                try:
                    data = get_cache('channel_cache') or {}
                    if data:
                        channels = [ch for ch in data.values()]
                        return jsonify(channels)
                except Exception:
                    pass
                return jsonify({'error': 'Discord API 服務目前無法使用'}), 503
            raise Exception(f'取得頻道資訊失敗: {response.status_code} - {response.text}')
        
        raw_channels = response.json()
        
        # 處理頻道數據
        channels = []
        for ch in raw_channels:
            channels.append({
                'id': str(ch.get('id')),
                'name': ch.get('name'),
                'type': ch.get('type'),
                'parent_id': str(ch.get('parent_id')) if ch.get('parent_id') else None,
                'position': ch.get('position', 0)
            })
        
        # 更新頻道緩存 (Mongo)
        try:
            channel_dict = {str(ch['id']): ch for ch in channels}
            set_cache('channel_cache', channel_dict, ttl_seconds=120)
        except Exception as e:
            print(f"Error updating channel cache in Mongo: {e}")
        return jsonify(channels)
    except Exception as e:
        error_message = f"Error getting channels: {str(e)}"
        print(error_message)
        traceback.print_exc()
        
        # 嘗試從 Mongo 緩存讀取
        try:
            data = get_cache('channel_cache') or {}
            if data:
                channels = [ch for ch in data.values()]
                return jsonify(channels)
        except Exception as cache_error:
            print(f"Error reading channel cache from Mongo: {str(cache_error)}")
        
        return jsonify({'error': error_message}), 500

@bp.route('/admin/channels')
@admin_required
def admin_channels():
    return render_template('admin/channels.html')
