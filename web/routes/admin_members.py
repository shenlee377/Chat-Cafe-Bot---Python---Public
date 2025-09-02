from flask import Blueprint, jsonify, request, render_template, session
from datetime import datetime, timedelta
import requests
# 從 auth_admin 模塊導入 admin_required 裝飾器，而不是從 web.decorators 導入
from web.routes.auth_admin import admin_required
from web.decorators import discord_required
from config import Config
from shared_config import bot
from bot.cogs.user_info_cog import UserInfoCog

# Create a Blueprint
bp = Blueprint('admin_members', __name__)

@bp.route('/api/members/<member_id>', methods=['GET', 'PUT'])
@admin_required
def get_member_details(member_id):
    """取得或更新單一成員資料 (修正原本重複路由導致回傳 ... 問題)"""
    try:
        headers = {
            'Authorization': f'Bot {Config.DISCORD_TOKEN}',
            'Content-Type': 'application/json'
        }

        if request.method == 'PUT':
            data = request.json or {}
            update_payload = {}
            if 'nick' in data:
                update_payload['nick'] = data['nick']
            if not update_payload:
                return jsonify({'error': '沒有可更新的欄位'}), 400
            resp = requests.patch(
                f'https://discord.com/api/v9/guilds/{Config.GUILD_ID}/members/{member_id}',
                headers=headers,
                json=update_payload
            )
            if resp.status_code not in (200, 201, 204):
                return jsonify({'error': f'更新失敗: {resp.status_code}', 'details': resp.text}), 500
            return jsonify({'success': True})

        # GET 成員 (優先使用 bot 緩存)
        member_data = None
        presence = {}
        if bot and bot.is_ready():
            guild = bot.get_guild(int(Config.GUILD_ID))
            if guild:
                m = guild.get_member(int(member_id))
                if m:
                    member_data = {
                        'user': {
                            'id': str(m.id),
                            'username': m.name,
                            'global_name': getattr(m, 'global_name', None),
                            'avatar': m.avatar.key if getattr(m, 'avatar', None) else None,
                            'discriminator': getattr(m, 'discriminator', None)
                        },
                        'nick': m.nick,
                        'roles': [str(r.id) for r in m.roles],
                        'joined_at': m.joined_at.isoformat() if m.joined_at else None,
                        'premium_since': m.premium_since.isoformat() if getattr(m, 'premium_since', None) else None,
                        'communication_disabled_until': m.timed_out_until.isoformat() if getattr(m, 'timed_out_until', None) else None
                    }
                    presence = {
                        'status': str(m.status),
                        'activity': str(m.activity) if m.activity else None
                    }

        # 若無快取則呼叫 Discord API
        if member_data is None:
            resp = requests.get(
                f'https://discord.com/api/v9/guilds/{Config.GUILD_ID}/members/{member_id}',
                headers=headers
            )
            if resp.status_code != 200:
                return jsonify({'error': f'無法取得成員資料: {resp.status_code}'}), 500
            member_data = resp.json()
            # API 不含 presence，保持離線狀態
            presence = {'status': 'offline', 'activity': None}

        member_data['status'] = presence.get('status')
        member_data['activity'] = presence.get('activity')
        return jsonify(member_data)
    except Exception as e:
        import traceback
        print(f"Error getting/updating member details: {e}\n{traceback.format_exc()}")
        return jsonify({'error': str(e)}), 500

@bp.route('/api/admin/members')
@admin_required
def api_members():
    """使用 MongoDB 取得站內使用者帳號列表 (取代舊 SQLite/其他來源)。"""
    try:
        from web.db_mongo import users_col
        docs = list(users_col().find({}, { 'account': 1, 'display_name': 1, 'is_admin': 1 }))
        members = []
        for d in docs:
            members.append({
                'id': str(d.get('_id')),
                'account': d.get('account'),
                'display_name': d.get('display_name') or d.get('account'),
                'is_admin': bool(d.get('is_admin'))
            })
        return jsonify(members)
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@bp.route('/api/admin/members/<member_id>', methods=['GET', 'PUT', 'DELETE'])
@admin_required
async def api_member(member_id):
    try:
        if request.method == 'GET':
            # 使用 Discord API 獲取成員詳細資訊
            headers = {
                'Authorization': f'Bot {Config.DISCORD_TOKEN}',
                'Content-Type': 'application/json'
            }
            
            response = requests.get(
                f'https://discord.com/api/v9/guilds/{Config.GUILD_ID}/members/{member_id}',
                headers=headers
            )
            
            if response.status_code != 200:
                return jsonify({'error': f'無法獲取成員資訊: {response.status_code}'}), 500
                
            member = response.json()
            return jsonify(member)
            
        elif request.method == 'PUT':
            # 更新成員資訊
            data = request.json
            headers = {
                'Authorization': f'Bot {Config.DISCORD_TOKEN}',
                'Content-Type': 'application/json'
            }
            
            update_data = {}
            if 'nick' in data:
                update_data['nick'] = data['nick']
                
            response = requests.patch(
                f'https://discord.com/api/v9/guilds/{Config.GUILD_ID}/members/{member_id}',
                headers=headers,
                json=update_data
            )
            
            if response.status_code not in [200, 201, 204]:
                return jsonify({'error': f'更新成員失敗: {response.status_code}'}), 500
                
            return jsonify({'success': True})
            
        elif request.method == 'DELETE':
            # 從伺服器中移除成員 (踢出功能)
            headers = {
                'Authorization': f'Bot {Config.DISCORD_TOKEN}'
            }
            
            response = requests.delete(
                f'https://discord.com/api/v9/guilds/{Config.GUILD_ID}/members/{member_id}',
                headers=headers
            )
            
            if response.status_code not in [200, 201, 204]:
                return jsonify({'error': f'移除成員失敗: {response.status_code}'}), 500
                
            return jsonify({'success': True})
    except Exception as e:
        import traceback
        print(f"API member 錯誤: {e}\n{traceback.format_exc()}")
        return jsonify({'error': str(e)}), 500

@bp.route('/api/admin/members/<member_id>/roles', methods=['PUT'])
@admin_required
def update_member_roles(member_id):
    try:
        data = request.json
        role_ids = data.get('roles', [])
        
        if not isinstance(role_ids, list):
            return jsonify({'error': '角色 ID 必須是一個列表'}), 400
        
        headers = {
            'Authorization': f'Bot {Config.DISCORD_TOKEN}',
            'Content-Type': 'application/json'
        }
        
        # 獲取當前成員資訊以找出已有的角色
        response = requests.get(
            f'https://discord.com/api/v9/guilds/{Config.GUILD_ID}/members/{member_id}',
            headers=headers
        )
        
        if response.status_code != 200:
            return jsonify({'error': f'無法獲取成員資訊: {response.status_code}'}), 500
            
        current_member = response.json()
        current_roles = current_member.get('roles', [])
        
        # 使用 Discord API 更新成員的身分組
        update_data = {
            'roles': role_ids
        }
        
        response = requests.patch(
            f'https://discord.com/api/v9/guilds/{Config.GUILD_ID}/members/{member_id}',
            headers=headers,
            json=update_data
        )
        
        if response.status_code not in [200, 201, 204]:
            return jsonify({'error': f'更新身分組失敗: {response.status_code}'}), 500
            
        # 構建回應
        added_roles = [role for role in role_ids if role not in current_roles]
        removed_roles = [role for role in current_roles if role not in role_ids]
        
        return jsonify({
            'success': True,
            'added_roles': added_roles,
            'removed_roles': removed_roles
        })
    except Exception as e:
        import traceback
        print(f"更新成員身分組錯誤: {e}\n{traceback.format_exc()}")
        return jsonify({'error': str(e)}), 500

@bp.route('/api/admin/members/<member_id>/timeout', methods=['POST'])
@admin_required
def timeout_member_api(member_id):
    try:
        data = request.json
        duration_minutes = int(data.get('duration', 10))  # 預設禁言 10 分鐘
        
        # 計算禁言結束時間 (ISO 8601 格式)
        now = datetime.utcnow()
        communication_disabled_until = (now + timedelta(minutes=duration_minutes)).isoformat()
        
        # 使用 Discord API 禁言成員
        headers = {
            'Authorization': f'Bot {Config.DISCORD_TOKEN}',
            'Content-Type': 'application/json'
        }
        
        update_data = {
            'communication_disabled_until': communication_disabled_until
        }
        
        response = requests.patch(
            f'https://discord.com/api/v9/guilds/{Config.GUILD_ID}/members/{member_id}',
            headers=headers,
            json=update_data
        )
        
        if response.status_code not in [200, 201, 204]:
            return jsonify({'error': f'禁言成員失敗: {response.status_code}', 'details': response.text}), 500
            
        return jsonify({
            'success': True,
            'communication_disabled_until': communication_disabled_until,
            'duration_minutes': duration_minutes
        })
    except Exception as e:
        import traceback
        print(f"禁言成員錯誤: {e}\n{traceback.format_exc()}")
        return jsonify({'error': str(e)}), 500

@bp.route('/api/admin/members/<member_id>/block', methods=['POST'])
@admin_required
def block_member_api(member_id):
    try:
        # 使用 Discord API 封鎖成員 (先踢出，然後設置禁止)
        headers = {
            'Authorization': f'Bot {Config.DISCORD_TOKEN}',
            'Content-Type': 'application/json'
        }
        
        # 1. 首先踢出成員
        response = requests.delete(
            f'https://discord.com/api/v9/guilds/{Config.GUILD_ID}/members/{member_id}',
            headers=headers
        )
        
        if response.status_code not in [200, 201, 204]:
            return jsonify({'error': f'踢出成員失敗: {response.status_code}'}), 500
        
        # 2. 然後將成員加入到伺服器的封鎖名單
        response = requests.put(
            f'https://discord.com/api/v9/guilds/{Config.GUILD_ID}/bans/{member_id}',
            headers=headers,
            json={
                'delete_message_days': 1  # 刪除過去一天內的訊息
            }
        )
        
        if response.status_code not in [200, 201, 204]:
            return jsonify({'error': f'封鎖成員失敗: {response.status_code}', 'details': response.text}), 500
            
        return jsonify({'success': True})
    except Exception as e:
        import traceback
        print(f"封鎖成員錯誤: {e}\n{traceback.format_exc()}")
        return jsonify({'error': str(e)}), 500

@bp.route('/api/admin/members/<member_id>/kick', methods=['POST'])
@admin_required
def kick_member_api(member_id):
    try:
        # 使用 Discord API 踢出成員
        headers = {
            'Authorization': f'Bot {Config.DISCORD_TOKEN}',
            'Content-Type': 'application/json'
        }
        
        # 如果有提供原因，也一併傳送
        data = {}
        if request.json and 'reason' in request.json:
            data['reason'] = request.json['reason']
        
        response = requests.delete(
            f'https://discord.com/api/v9/guilds/{Config.GUILD_ID}/members/{member_id}',
            headers=headers,
            json=data if data else None
        )
        
        if response.status_code not in [200, 201, 204]:
            return jsonify({'error': f'踢出成員失敗: {response.status_code}', 'details': response.text}), 500
            
        return jsonify({'success': True})
    except Exception as e:
        import traceback
        print(f"踢出成員錯誤: {e}\n{traceback.format_exc()}")
        return jsonify({'error': str(e)}), 500

@bp.route('/admin/members')
@admin_required
def admin_members():
    return render_template('admin/members.html', bot_token=Config.DISCORD_TOKEN)

@bp.route('/api/members/search')
@admin_required
def search_members():
    try:
        # 獲取搜尋關鍵字
        query = request.args.get('query', '').strip().lower()
        
        if not query:
            return jsonify([])
        
        # 使用機器人物件直接獲取成員列表，而不是使用 Discord API
        if bot and bot.is_ready():
            guild = bot.get_guild(int(Config.GUILD_ID))
            if not guild:
                print(f"無法獲取伺服器 ID: {Config.GUILD_ID}")
                return jsonify({'error': '無法獲取伺服器資訊'}), 500
            
            # 從機器人緩存中獲取所有成員
            all_members = []
            for member in guild.members:
                # 將機器人成員物件轉換為與 API 格式相容的字典
                member_dict = {
                    'user': {
                        'id': str(member.id),
                        'username': member.name,
                        'avatar': member.avatar.key if member.avatar else None,
                        'global_name': member.global_name if hasattr(member, 'global_name') else None,
                        'discriminator': member.discriminator if hasattr(member, 'discriminator') else None
                    },
                    'nick': member.nick,
                    'roles': [str(role.id) for role in member.roles],
                    'joined_at': member.joined_at.isoformat() if member.joined_at else None,
                    'premium_since': member.premium_since.isoformat() if hasattr(member, 'premium_since') and member.premium_since else None,
                    'communication_disabled_until': member.timed_out_until.isoformat() if hasattr(member, 'timed_out_until') and member.timed_out_until else None
                }
                all_members.append(member_dict)
            
            # 在本地進行搜尋過濾
            filtered_members = []
            for member in all_members:
                # 確保基本資料結構存在
                if 'user' not in member:
                    continue
                    
                user = member['user']
                username = user.get('username', '').lower()
                global_name = user.get('global_name', '').lower() if user.get('global_name') else ''
                nickname = member.get('nick', '').lower() if member.get('nick') else ''
                user_id = user.get('id', '')
                
                # 檢查用戶名、全域名稱、暱稱或 ID 是否包含搜尋關鍵字
                if (query in username or 
                    (global_name and query in global_name) or 
                    (nickname and query in nickname) or 
                    query in user_id):
                    filtered_members.append(member)
            
            return jsonify(filtered_members)
        else:
            # 如果機器人未就緒，嘗試使用 Discord API
            print("機器人未就緒，嘗試使用 Discord API")
            headers = {
                'Authorization': f'Bot {Config.DISCORD_TOKEN}',
                'Content-Type': 'application/json'
            }
            
            # 嘗試獲取成員列表
            try:
                response = requests.get(
                    f'https://discord.com/api/v9/guilds/{Config.GUILD_ID}/members?limit=1000',
                    headers=headers
                )
                
                if response.status_code != 200:
                    print(f"Discord API 錯誤: {response.status_code}, {response.text}")
                    return jsonify({'error': f'Discord API 錯誤: {response.status_code}'}), 500
                
                all_members = response.json()
                
                # 在本地進行搜尋過濾
                filtered_members = []
                for member in all_members:
                    # 確保基本資料結構存在
                    if 'user' not in member:
                        continue
                        
                    user = member['user']
                    username = user.get('username', '').lower()
                    global_name = user.get('global_name', '').lower() if user.get('global_name') else ''
                    nickname = member.get('nick', '').lower() if member.get('nick') else ''
                    user_id = user.get('id', '')
                    
                    # 檢查用戶名、全域名稱、暱稱或 ID 是否包含搜尋關鍵字
                    if (query in username or 
                        (global_name and query in global_name) or 
                        (nickname and query in nickname) or 
                        query in user_id):
                        filtered_members.append(member)
                
                return jsonify(filtered_members)
            except Exception as api_error:
                print(f"使用 Discord API 搜尋時發生錯誤: {str(api_error)}")
                return jsonify({'error': f'API 請求錯誤: {str(api_error)}'}), 500
    except Exception as e:
        import traceback
        error_traceback = traceback.format_exc()
        print(f"搜尋成員時出錯: {str(e)}\n{error_traceback}")
        return jsonify({'error': str(e)}), 500

# 已移除舊的 manage_member_details 佔用路由，避免覆蓋上方正確實作

@bp.route('/api/members')
@admin_required
def get_members():
    """分頁取得成員列表 (快取 + API 補全) ，支援排序與角色篩選。

    Query Params:
      page: 第幾頁 (1-based)
      limit: 每頁筆數 (1~100)
      sort: 排序欄位 (joined|name|id) 預設 joined
      order: asc|desc 預設 desc (最近加入在前)
      role: 角色 ID (可多個, 逗號分隔) => 僅顯示擁有任一其中角色的成員
    """
    page = max(1, int(request.args.get('page', 1)))
    limit = max(1, min(100, int(request.args.get('limit', 25))))
    sort_field = request.args.get('sort', 'joined')
    order = request.args.get('order', 'desc')
    role_filter_raw = request.args.get('role')
    role_filters = [r.strip() for r in role_filter_raw.split(',')] if role_filter_raw else []

    headers = {
        'Authorization': f'Bot {Config.DISCORD_TOKEN}',
        'Content-Type': 'application/json'
    }

    collected = []  # list of standardized dicts
    total_members = None
    source = 'cache'

    try:
        guild_obj = None
        if bot and bot.is_ready():
            guild_obj = bot.get_guild(int(Config.GUILD_ID))
        # 基本 guild 成員總數 (若可獲得)
        if guild_obj:
            try:
                total_members = getattr(guild_obj, 'member_count', None)
            except Exception:
                total_members = None

        # 1) 先用 gateway 快取
        if guild_obj:
            for m in guild_obj.members:
                collected.append({
                    'user': {
                        'id': str(m.id),
                        'username': m.name,
                        'global_name': getattr(m, 'global_name', None),
                        'avatar': m.avatar.key if getattr(m, 'avatar', None) else None,
                        'discriminator': getattr(m, 'discriminator', None)
                    },
                    'nick': m.nick,
                    'roles': [str(r.id) for r in m.roles],
                    'joined_at': m.joined_at.isoformat() if m.joined_at else None,
                    'presence_status': str(getattr(m, 'status', 'unknown'))
                })

        # 2) 若快取不足以覆蓋欲顯示頁面，使用 REST API 補齊 (分段 after)
        need_count_for_page = page * limit
        if total_members is not None and total_members < need_count_for_page:
            # 如果伺服器總人數本身就少於需顯示數，不需要補
            pass
        else:
            if len(collected) < need_count_for_page:
                source = 'cache+api'
                # 以目前已收集的最大 ID 為 after 起點 (Discord 列表按 ID 遞增)
                # 若 collected 為空 after=None
                # 我們只補到需要的數量 (或再多一點以確保排序)
                fetched_ids = {c['user']['id'] for c in collected}
                after = None
                if collected:
                    try:
                        after = max(int(c['user']['id']) for c in collected)
                    except Exception:
                        after = None
                safety_loops = 0
                while len(collected) < need_count_for_page and safety_loops < 25:  # 防止無限迴圈
                    url = f'https://discord.com/api/v9/guilds/{Config.GUILD_ID}/members?limit=1000'
                    if after:
                        url += f'&after={after}'
                    resp = requests.get(url, headers=headers, timeout=15)
                    if resp.status_code != 200:
                        break  # 不阻擋，使用已有資料
                    batch = resp.json()
                    if not batch:
                        break
                    for item in batch:
                        uid = item.get('user', {}).get('id')
                        if not uid or uid in fetched_ids:
                            continue
                        fetched_ids.add(uid)
                        collected.append({
                            'user': {
                                'id': uid,
                                'username': item.get('user', {}).get('username'),
                                'global_name': item.get('user', {}).get('global_name'),
                                'avatar': item.get('user', {}).get('avatar'),
                                'discriminator': item.get('user', {}).get('discriminator'),
                            },
                            'nick': item.get('nick'),
                            'roles': item.get('roles', []),
                            'joined_at': item.get('joined_at'),
                            'presence_status': 'unknown'
                        })
                    try:
                        after = int(batch[-1]['user']['id'])
                    except Exception:
                        after = None
                    if len(batch) < 1000:
                        break
                    safety_loops += 1

        # 若仍未知總數, 以收集數估計
        if total_members is None:
            total_members = len(collected)

        # 角色篩選
        if role_filters:
            collected = [m for m in collected if any(rid in role_filters for rid in m.get('roles', []))]
            total_members = len(collected)

        # 排序 key
        def sort_key(m):
            if sort_field == 'name':
                name = (m['user'].get('global_name') or m['user'].get('username') or '').lower()
                return (name, m['user']['id'])
            if sort_field == 'id':
                try:
                    return (int(m['user']['id']),)
                except Exception:
                    return (0,)
            # default joined
            try:
                return (datetime.fromisoformat(m['joined_at'].replace('Z','')) if m.get('joined_at') else datetime.utcnow(), m['user']['id'])
            except Exception:
                return (datetime.utcnow(), m['user']['id'])

        reverse = (order != 'asc')
        collected.sort(key=sort_key, reverse=reverse)

        total_pages = (total_members + limit - 1) // limit if total_members else 1
        start_index = (page - 1) * limit
        page_slice = collected[start_index:start_index+limit]

        return jsonify({
            'members': page_slice,
            'page': page,
            'limit': limit,
            'totalMembers': total_members,
            'totalPages': total_pages,
            'source': source,
            'sort': sort_field,
            'order': order,
            'roleFilter': role_filters
        })
    except Exception as e:
        import traceback
        print(f"獲取成員時出錯: {e}\n{traceback.format_exc()}")
        return jsonify({'error': str(e)}), 500
