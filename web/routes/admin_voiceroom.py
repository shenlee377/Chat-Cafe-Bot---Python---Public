from flask import Blueprint, render_template, redirect, url_for, jsonify, request, current_app, session
import json
import requests
import traceback
from datetime import datetime
from web.routes.auth_admin import admin_required
from config import Config
from bot.cogs.user_info_cog import UserInfoCog
from shared_config import bot

# ================= MongoDB 支援 =================
try:  # 延遲導入避免啟動期錯誤
    from web.db_mongo import voice_rooms_col, get_note_db
    _mongo_db = get_note_db()
    _voice_rooms_col = voice_rooms_col()
    _perm_logs_col = _mongo_db['voice_permission_logs']
    _text_logs_col = _mongo_db['voice_text_logs']
    _mongo_ready = True
    # 可選建立索引（忽略失敗）
    try:
        _perm_logs_col.create_index('channel_id')
        _text_logs_col.create_index('channel_id')
        _perm_logs_col.create_index([('timestamp', -1)])
        _text_logs_col.create_index([('timestamp', -1)])
    except Exception:  # pragma: no cover
        pass
except Exception as _mongo_err:  # pragma: no cover
    _mongo_ready = False
    _voice_rooms_col = None
    _perm_logs_col = None
    _text_logs_col = None
    _MONGO_IMPORT_ERROR = _mongo_err

bp = Blueprint('admin_voiceroom', __name__)

@bp.route('/voice-rooms')
@admin_required
def voice_rooms_page():
    return render_template('voice_rooms.html')

@bp.route('/api/voice-rooms')
@admin_required
def get_voice_rooms():
    try:
        guild_id = int(Config.GUILD_ID)
        bot_ready = False
        try:
            bot_ready = bool(bot and hasattr(bot, 'is_ready') and bot.is_ready())
        except Exception:
            bot_ready = False

        # 取得 Mongo 快取的擁有者資料
        channel_owners: dict[str, str] = {}
        if _voice_rooms_col:
            try:
                for doc in _voice_rooms_col.find({'guild_id': str(guild_id)}):
                    channel_owners[str(doc.get('channel_id'))] = doc.get('owner_id') or 'Unknown'
            except Exception as me:  # pragma: no cover
                print(f"[Mongo] read voice_rooms error: {me}")

        active_rooms: list[dict] = []

        # 優先使用 bot 內建快取（即時，避免 REST 重覆呼叫與無效 voice-states 端點）
        if bot_ready:
            try:
                guild = None
                try:
                    guild = bot.get_guild(guild_id)
                except Exception:
                    guild = None
                if guild:
                    # 包含語音與 Stage 類型
                    voice_like_channels = []
                    try:
                        voice_like_channels.extend(getattr(guild, 'voice_channels', []))
                    except Exception:
                        pass
                    try:
                        # stage_channels 屬性在新版 discord.py 才有，容錯
                        stage = getattr(guild, 'stage_channels', [])
                        voice_like_channels.extend(stage)
                    except Exception:
                        pass
                    for vc in voice_like_channels:
                        try:
                            channel_id = str(vc.id)
                            owner_id = channel_owners.get(channel_id, 'Unknown')
                            owner_name = 'Unknown'
                            if owner_id != 'Unknown':
                                try:
                                    owner_info = UserInfoCog.get_user_info(int(owner_id))
                                    if owner_info:
                                        owner_name = owner_info.get('display_name', 'Unknown')
                                except Exception as oe:
                                    print(f"Resolve owner info error: {oe}")
                            members = []
                            for m in (getattr(vc, 'members', []) or []):
                                try:
                                    avatar_hash = getattr(m, 'avatar', None) or (getattr(m, 'display_avatar', None).key if hasattr(m, 'display_avatar') else None)
                                    avatar_url = None
                                    if avatar_hash and getattr(m, 'id', None):
                                        avatar_url = f"https://cdn.discordapp.com/avatars/{m.id}/{avatar_hash}.png"
                                    members.append({
                                        'id': str(m.id),
                                        'display_name': getattr(m, 'display_name', getattr(m, 'name', 'Unknown')),
                                        'avatar_url': avatar_url
                                    })
                                except Exception as me:
                                    print(f"Member parse error: {me}")
                            room_info = {
                                'channel_id': channel_id,
                                'channel_name': getattr(vc, 'name', 'Unknown'),
                                'owner_id': owner_id,
                                'owner_name': owner_name,
                                'settings': {
                                    'user_limit': getattr(vc, 'user_limit', 0) or 0,
                                    'bitrate': getattr(vc, 'bitrate', 64000) or 64000,
                                    'region': getattr(vc, 'rtc_region', None)
                                },
                                'members': members
                            }
                            active_rooms.append(room_info)
                            # 更新快取
                            if _voice_rooms_col is not None:
                                try:
                                    _voice_rooms_col.update_one(
                                        {'guild_id': str(guild_id), 'channel_id': channel_id},
                                        {'$set': {
                                            'guild_id': str(guild_id),
                                            'channel_id': channel_id,
                                            'owner_id': owner_id if owner_id != 'Unknown' else None,
                                            'channel_name': getattr(vc, 'name', 'Unknown'),
                                            'participants': [m['id'] for m in members],
                                            'active': True,
                                            'updated_at': datetime.utcnow().isoformat()
                                        }, '$setOnInsert': {'created_at': datetime.utcnow().isoformat()}},
                                        upsert=True
                                    )
                                except Exception as ce:  # pragma: no cover
                                    print(f"[Mongo] upsert voice_room cache (bot) failed: {ce}")
                        except Exception as ve:
                            print(f"Process voice channel error: {ve}")
            except Exception as be:
                print(f"Bot cache processing error (fallback to REST): {be}")

        # 若 bot 尚未就緒或無法取得資料，使用 REST 後備（僅取得頻道基本資料，不嘗試成員）
        if not active_rooms:
            headers = {
                'Authorization': f'Bot {Config.DISCORD_TOKEN}',
                'Content-Type': 'application/json'
            }
            try:
                resp = requests.get(
                    f'https://discord.com/api/v10/guilds/{guild_id}/channels',
                    headers=headers,
                    timeout=10
                )
                if resp.status_code == 429:
                    return jsonify({'error': 'rate_limited', 'message': 'Discord API 速率限制，稍後再試', 'active_rooms': [], 'bot_ready': bot_ready}), 503
                if resp.status_code != 200:
                    print(f"Discord API error: {resp.status_code} {resp.text}")
                    return jsonify({'error': 'discord_api_error', 'message': f'取得頻道失敗 (HTTP {resp.status_code})', 'active_rooms': [], 'bot_ready': bot_ready}), 502
                channels = resp.json()
                for ch in channels:
                    try:
                        if ch.get('type') not in (2, 13):  # 2=voice,13=stage
                            continue
                        cid = ch.get('id')
                        owner_id = channel_owners.get(cid, 'Unknown')
                        owner_name = 'Unknown'
                        if owner_id != 'Unknown':
                            try:
                                owner_info = UserInfoCog.get_user_info(int(owner_id))
                                if owner_info:
                                    owner_name = owner_info.get('display_name', 'Unknown')
                            except Exception:
                                pass
                        room_info = {
                            'channel_id': cid,
                            'channel_name': ch.get('name'),
                            'owner_id': owner_id,
                            'owner_name': owner_name,
                            'settings': {
                                'user_limit': ch.get('user_limit', 0) or 0,
                                'bitrate': ch.get('bitrate', 64000) or 64000,
                                'region': ch.get('rtc_region')
                            },
                            'members': []  # 無即時成員（REST 無法直接獲取）
                        }
                        active_rooms.append(room_info)
                    except Exception as ce:
                        print(f"Process REST channel error: {ce}")
            except requests.RequestException as re:
                print(f"Discord REST fallback error: {re}")
                return jsonify({'error': 'discord_network_error', 'message': str(re), 'active_rooms': [], 'bot_ready': bot_ready}), 502

        return jsonify({
            'active_rooms': active_rooms,
            'inactive_rooms': [],
            'deleted_rooms': [],
            'bot_ready': bot_ready
        })

    except Exception as e:
        print(f"Error in get_voice_rooms: {e}")
        traceback.print_exc()
        return jsonify({'error': 'internal_error', 'message': str(e), 'active_rooms': [], 'inactive_rooms': [], 'deleted_rooms': [], 'bot_ready': False}), 500

@bp.route('/api/voice-rooms/<channel_id>', methods=['PUT'])
@admin_required
def update_voice_room(channel_id):
    try:
        data = request.json
        if not data or 'status' not in data:
            return jsonify({"error": "Missing status in request"}), 400
        # 更新 Mongo 狀態
        if not _voice_rooms_col:
            return jsonify({"error": "MongoDB not ready"}), 500
        try:
            update_doc = {
                'status': data['status'],
                'active': data['status'] == 'active',
                'updated_at': datetime.utcnow().isoformat()
            }
            _voice_rooms_col.update_one(
                {'guild_id': str(Config.GUILD_ID), 'channel_id': channel_id},
                {'$set': update_doc, '$setOnInsert': {'created_at': datetime.utcnow().isoformat()}},
                upsert=True
            )
        except Exception as me:
            print(f"[Mongo] update voice room status failed: {me}")
            return jsonify({"error": "Mongo update failed"}), 500
        return jsonify({"success": True})
    except Exception as e:
        print(f"Error in update_voice_room: {e}")
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500

@bp.route('/api/voice-rooms/<channel_id>', methods=['DELETE'])
@admin_required
def delete_voice_room(channel_id):
    try:
        headers = {
            'Authorization': f'Bot {Config.DISCORD_TOKEN}',
            'Content-Type': 'application/json'
        }
        
        try:
            response = requests.delete(
                f'https://discord.com/api/v9/channels/{channel_id}',
                headers=headers,
                timeout=10  # Add timeout
            )
            
            if response.status_code != 204:
                print(f"Discord API delete error: Status {response.status_code}, Response: {response.text}")
                raise Exception(f'Failed to delete channel: Status {response.status_code}')
                
            # 更新 Mongo 狀態標記刪除
            if _voice_rooms_col is not None:
                try:
                    _voice_rooms_col.update_one(
                        {'guild_id': str(Config.GUILD_ID), 'channel_id': channel_id},
                        {'$set': {
                            'status': 'deleted',
                            'active': False,
                            'deleted_at': datetime.utcnow().isoformat(),
                            'updated_at': datetime.utcnow().isoformat()
                        }}
                    )
                except Exception as me:  # pragma: no cover
                    print(f"[Mongo] mark voice room deleted failed: {me}")
            
            return jsonify({"success": True})
            
        except requests.RequestException as e:
            print(f"Request to Discord API failed during deletion: {e}")
            return jsonify({"error": f"Discord API error: {str(e)}"}), 500
            
    except ValueError:
        return jsonify({"error": "Invalid channel ID"}), 400
    except Exception as e:
        print(f"Error deleting channel: {e}")
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500

@bp.route('/api/voice-rooms/<channel_id>/members')
@admin_required
def get_voice_room_members(channel_id):
    try:
        guild_id = int(Config.GUILD_ID)
        # 優先使用 bot 快取
        try:
            if bot and hasattr(bot, 'is_ready') and bot.is_ready():
                guild = bot.get_guild(guild_id)
                if guild:
                    ch = guild.get_channel(int(channel_id))
                    if ch and hasattr(ch, 'members'):
                        members = []
                        for m in getattr(ch, 'members', []) or []:
                            try:
                                avatar_hash = getattr(m, 'avatar', None) or (getattr(m, 'display_avatar', None).key if hasattr(m, 'display_avatar') else None)
                                avatar_url = None
                                if avatar_hash and getattr(m, 'id', None):
                                    avatar_url = f"https://cdn.discordapp.com/avatars/{m.id}/{avatar_hash}.png"
                                members.append({
                                    'id': str(m.id),
                                    'username': getattr(m, 'display_name', getattr(m, 'name', 'Unknown')),
                                    'avatar_url': avatar_url
                                })
                            except Exception:
                                pass
                        return jsonify(members)
        except Exception as be:
            print(f"Bot cache members fallback due error: {be}")

        headers = {
            'Authorization': f'Bot {Config.DISCORD_TOKEN}',
            'Content-Type': 'application/json'
        }
        
        # 先獲取頻道信息確認這是一個語音頻道
        try:
            channel_response = requests.get(
                f'https://discord.com/api/v10/channels/{channel_id}',
                headers=headers,
                timeout=10
            )
            
            if channel_response.status_code != 200:
                print(f"Discord API error: Status {channel_response.status_code}, Response: {channel_response.text}")
                return jsonify({
                    'error': f'Failed to get channel info: Status {channel_response.status_code}'
                }), channel_response.status_code
                
            channel = channel_response.json()
            if channel.get('type') not in (2, 13):  # 2=voice, 13=stage
                return jsonify({
                    'error': f'Channel {channel_id} is not a voice channel'
                }), 400
        except requests.RequestException as e:
            print(f"Request to Discord API failed: {e}")
            return jsonify({
                'error': f'Discord API error: {str(e)}'
            }), 500
            
        # 獲取頻道中的成員 - 使用 Guild 的成員端點
        try:
            # 我們需要使用另一個API端點來獲取語音頻道中的用戶
            # Discord API沒有直接端點來獲取頻道中的成員，所以我們要獲取所有成員
            members_response = requests.get(
                f'https://discord.com/api/v10/guilds/{Config.GUILD_ID}/members?limit=1000',
                headers=headers,
                timeout=15  # 較長的超時時間，因為這個請求可能較大
            )
            
            if members_response.status_code != 200:
                print(f"Discord API error: Status {members_response.status_code}, Response: {members_response.text}")
                return jsonify({
                    'error': f'Failed to get guild members: Status {members_response.status_code}'
                }), members_response.status_code
                
            all_members = members_response.json()
            
            # 獲取當前在語音狀態中的用戶 - 這需要使用額外的端點
            voice_states_response = requests.get(
                f'https://discord.com/api/v10/guilds/{Config.GUILD_ID}/voice-states',
                headers=headers,
                timeout=10
            )
            
            # 如果無法獲取語音狀態，我們仍然返回空列表而不是錯誤
            # 因為Discord API可能沒有該端點或需要特殊權限
            voice_channel_members = []
            
            if voice_states_response.status_code == 200:
                voice_states = voice_states_response.json()
                
                # 過濾出在特定頻道的語音狀態
                channel_voice_states = [
                    state for state in voice_states 
                    if state.get('channel_id') == channel_id
                ]
                
                # 將語音狀態與成員信息合併
                for state in channel_voice_states:
                    member_id = state.get('user_id')
                    if not member_id:
                        continue
                        
                    # 在所有成員中查找該用戶
                    member_info = next(
                        (m for m in all_members if m.get('user', {}).get('id') == member_id), 
                        None
                    )
                    
                    if member_info:
                        user = member_info.get('user', {})
                        member_data = {
                            'id': user.get('id'),
                            'username': member_info.get('nick') or user.get('username', 'Unknown'),
                            'avatar_url': f"https://cdn.discordapp.com/avatars/{user.get('id')}/{user.get('avatar')}.png" if user.get('avatar') else None
                        }
                        voice_channel_members.append(member_data)
                
            # 回寫參與者快取
            if _voice_rooms_col is not None and voice_channel_members:
                try:
                    _voice_rooms_col.update_one(
                        {'guild_id': str(Config.GUILD_ID), 'channel_id': channel_id},
                        {'$set': {
                            'participants': [m['id'] for m in voice_channel_members],
                            'updated_at': datetime.utcnow().isoformat()
                        }}
                    )
                except Exception as me:  # pragma: no cover
                    print(f"[Mongo] update participants failed: {me}")
            
            return jsonify(voice_channel_members)
            
        except requests.RequestException as e:
            print(f"Request to Discord API failed: {e}")
            return jsonify([])  # 返回空列表而不是錯誤狀態碼
            
    except Exception as e:
        print(f"Error in get_voice_room_members: {str(e)}")
        traceback.print_exc()
        return jsonify([])  # 在出錯時返回空列表以避免前端錯誤

@bp.route('/api/voice-rooms/<channel_id>/settings')
@admin_required
def get_voice_room_settings(channel_id):
    try:
        headers = {
            'Authorization': f'Bot {Config.DISCORD_TOKEN}',
            'Content-Type': 'application/json'
        }
        
        try:
            response = requests.get(
                f'https://discord.com/api/v9/channels/{channel_id}',
                headers=headers,
                timeout=10  # Add timeout
            )
            
            if response.status_code != 200:
                print(f"Discord API error: Status {response.status_code}, Response: {response.text}")
                return jsonify({
                    'error': f'Failed to get channel settings: Status {response.status_code}',
                    'message': response.text
                }), response.status_code
            
            channel = response.json()
        except requests.RequestException as e:
            print(f"Request to Discord API failed: {e}")
            return jsonify({
                'error': f'Discord API error: {str(e)}'
            }), 500
        
        settings = {
            'name': channel.get('name', ''),
            'user_limit': channel.get('user_limit', 0),
            'bitrate': channel.get('bitrate', 64000)
        }
        
        return jsonify(settings)
    except Exception as e:
        print(f"Error in get_voice_room_settings: {str(e)}")
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500

@bp.route('/api/voice-rooms/<channel_id>/settings', methods=['PATCH'])
@admin_required
def update_voice_room_settings(channel_id):
    try:
        data = request.get_json()
        if not data:
            print("No JSON data provided in request")
            return jsonify({"error": "No data provided"}), 400
        
        # 記錄接收到的原始數據，以便調試
        print(f"Received settings update request for channel {channel_id}: {data}")
        
        # Validate and prepare data for API request
        patch_data = {}
        if 'name' in data:
            patch_data['name'] = data['name']
        if 'user_limit' in data:
            # 確保用戶限制是整數
            try:
                patch_data['user_limit'] = int(data['user_limit'])
            except (ValueError, TypeError):
                print(f"Invalid user_limit value: {data['user_limit']}")
                return jsonify({"error": "user_limit must be an integer"}), 400
                
        if 'bitrate' in data:
            # 確保比特率是整數並在Discord允許的範圍內
            try:
                bitrate = int(data['bitrate'])
                # Discord 限制: 8000 到 384000
                if bitrate < 8000 or bitrate > 384000:
                    print(f"Bitrate out of range: {bitrate}")
                    return jsonify({"error": "bitrate must be between 8000 and 384000"}), 400
                patch_data['bitrate'] = bitrate
            except (ValueError, TypeError):
                print(f"Invalid bitrate value: {data['bitrate']}")
                return jsonify({"error": "bitrate must be an integer"}), 400
            
        if not patch_data:
            print("No valid settings provided in request")
            return jsonify({"error": "No valid settings provided"}), 400
        
        print(f"Prepared data for Discord API: {patch_data}")
        
        headers = {
            'Authorization': f'Bot {Config.DISCORD_TOKEN}',
            'Content-Type': 'application/json'
        }
        
        try:
            # 增加重試邏輯
            max_retries = 3
            retry_count = 0
            success = False
            updated_channel = None
            
            while retry_count < max_retries and not success:
                try:
                    response = requests.patch(
                        f'https://discord.com/api/v9/channels/{channel_id}',
                        headers=headers,
                        json=patch_data,
                        timeout=10  # Add timeout
                    )
                    
                    # 檢查回應
                    if response.status_code == 200:
                        success = True
                        updated_channel = response.json()
                        print(f"Channel settings updated successfully: {updated_channel}")
                    else:
                        print(f"Discord API error on attempt {retry_count+1}: Status {response.status_code}, Response: {response.text}")
                        retry_count += 1
                        if retry_count < max_retries:
                            print(f"Retrying in 1 second...")
                            import time
                            time.sleep(1)
                        else:
                            return jsonify({
                                'error': f'Failed to update channel settings: Status {response.status_code}',
                                'message': response.text
                            }), response.status_code
                except requests.RequestException as e:
                    print(f"Request to Discord API failed on attempt {retry_count+1}: {e}")
                    retry_count += 1
                    if retry_count < max_retries:
                        print(f"Retrying in 1 second...")
                        import time
                        time.sleep(1)
                    else:
                        return jsonify({
                            'error': f'Discord API error: {str(e)}'
                        }), 500
            
            if not success or not updated_channel:
                return jsonify({
                    'error': 'Failed to update channel settings after all retry attempts'
                }), 500
                
            # 返回更新後的設置以便前端更新顯示
            return jsonify({
                "success": True,
                "settings": {
                    "name": updated_channel.get('name'),
                    "user_limit": updated_channel.get('user_limit', 0),
                    "bitrate": updated_channel.get('bitrate')
                }
            })
            
        except Exception as e:
            print(f"Error updating channel settings: {e}")
            return jsonify({
                'error': f'Discord API error: {str(e)}'
            }), 500
    except Exception as e:
        print(f"Error in update_voice_room_settings: {str(e)}")
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500

@bp.route('/api/voice-rooms/<channel_id>/logs/permission')
@admin_required
def get_voice_room_permission_logs(channel_id):
    try:
        if not _perm_logs_col:
            return jsonify([])
        logs = []
        try:
            cursor = _perm_logs_col.find({'channel_id': channel_id}).sort('timestamp', -1).limit(100)
            for doc in cursor:
                user_name = 'Unknown'
                operator_name = 'Unknown'
                target_name = 'Unknown'
                try:
                    if doc.get('user_id'):
                        ui = UserInfoCog.get_user_info(doc.get('user_id'))
                        if ui: user_name = ui.get('display_name', 'Unknown')
                    if doc.get('operator_id'):
                        oi = UserInfoCog.get_user_info(doc.get('operator_id'))
                        if oi: operator_name = oi.get('display_name', 'Unknown')
                    if doc.get('target_id'):
                        ti = UserInfoCog.get_user_info(doc.get('target_id'))
                        if ti: target_name = ti.get('display_name', 'Unknown')
                except Exception as ce:  # pragma: no cover
                    print(f"[Mongo] resolve user info error: {ce}")
                details = doc.get('details') or {}
                logs.append({
                    'id': str(doc.get('_id')),
                    'channel_id': doc.get('channel_id'),
                    'user_id': doc.get('user_id'),
                    'user_name': user_name,
                    'target_id': doc.get('target_id'),
                    'target_name': target_name,
                    'action': doc.get('action'),
                    'details': details,
                    'operator_id': doc.get('operator_id'),
                    'operator_name': operator_name,
                    'timestamp': doc.get('timestamp')
                })
        except Exception as me:  # pragma: no cover
            print(f"[Mongo] query permission logs failed: {me}")
        return jsonify(logs)
            
    except Exception as e:
        print(f"Error in get_voice_room_permission_logs: {str(e)}")
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500

@bp.route('/api/voice-rooms/<channel_id>/logs/text')
@admin_required
def get_voice_room_text_logs(channel_id):
    try:
        if not _text_logs_col:
            return jsonify([])
        logs = []
        try:
            cursor = _text_logs_col.find({'channel_id': channel_id}).sort('timestamp', -1).limit(100)
            for doc in cursor:
                user_name = 'Unknown'
                try:
                    if doc.get('user_id'):
                        ui = UserInfoCog.get_user_info(doc.get('user_id'))
                        if ui: user_name = ui.get('display_name', 'Unknown')
                except Exception as ce:  # pragma: no cover
                    print(f"[Mongo] resolve user info error: {ce}")
                logs.append({
                    'id': str(doc.get('_id')),
                    'channel_id': doc.get('channel_id'),
                    'user_id': doc.get('user_id'),
                    'user_name': user_name,
                    'message': doc.get('message'),
                    'timestamp': doc.get('timestamp')
                })
        except Exception as me:  # pragma: no cover
            print(f"[Mongo] query text logs failed: {me}")
        return jsonify(logs)
            
    except Exception as e:
        print(f"Error in get_voice_room_text_logs: {str(e)}")
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500

@bp.route('/admin/voice-rooms')
@admin_required
def admin_voice_rooms():
    return render_template('admin/voice_rooms.html')
