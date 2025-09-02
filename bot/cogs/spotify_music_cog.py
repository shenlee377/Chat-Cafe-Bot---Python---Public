"""Spotify 功能 Cog（不播放音樂，僅查詢 / 控制 Spotify 播放狀態）。

提供指令 (節錄)：
    /sp_profile      - 顯示已連結使用者的 Spotify 基本資料
    /sp_playlists    - 列出前 10 個播放清單 (含互動按鈕)
    /sp_tracks       - 列出前 10 首已收藏曲目 (含互動按鈕)
    /sp_search       - 搜尋 (曲目/藝人/專輯) 前 5 筆
    /sp_music_uri    - 輸入任意 Spotify 連結/URI，自動解析並播放 / 加入佇列 / 預覽
    /sp_now          - 顯示目前播放 (含公開分享按鈕)
    /sp_party*       - 一起聽派對相關指令

需先在網站連結 Spotify。若 token 過期且 refresh 失敗，提示重新授權。
"""

import discord, logging, asyncio, aiohttp, uuid
from urllib.parse import urlparse
from discord.ext import commands
from discord import app_commands
from typing import Optional
from datetime import datetime, timedelta
from config import Config

logger = logging.getLogger('discord_bot')

SPOTIFY_API = 'https://api.spotify.com/v1'
SPOTIFY_TOKEN_URL = 'https://accounts.spotify.com/api/token'

class SpotifyCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self._col = None
        # 播放控制需要的最小 scopes（官方文件）
        self.required_playback_scopes = {
            'user-read-playback-state',
            'user-modify-playback-state',
            'user-read-currently-playing'
        }
        # 一起聽派對資料結構
        self.parties = {}          # party_id -> party dict
        self.user_party = {}       # user_id -> party_id
        self.party_tasks = {}      # party_id -> asyncio.Task

    # 取得 Mongo 集合
    def _col_ref(self):
        if self._col is None:
            try:
                from Userfile.mongodb.db_mongo import get_note_db
                self._col = get_note_db()['spotify_links']
            except Exception as e:  # pragma: no cover
                logger.error(f"取得 spotify_links 集合失敗: {e}")
        return self._col

    def _get_doc(self, discord_id: int) -> Optional[dict]:
        col = self._col_ref()
        if col is None:
            return None
        # 嘗試以 discord_id（字串或整數）查找
        doc = col.find_one({'discord_id': str(discord_id)}) or col.find_one({'discord_id': discord_id})
        if doc:
            return doc
        # 若沒有任何匹配，嘗試自動綁定：當集合裡只有「一筆」尚未設 discord_id 的紀錄時視為使用者自己的並補上
        try:
            missing_cursor = col.find({'$or': [{'discord_id': None}, {'discord_id': ''}]}).limit(2)
            missing = list(missing_cursor)
            if len(missing) == 1:
                target = missing[0]
                col.update_one({'_id': target['_id']}, {'$set': {'discord_id': str(discord_id)}})
                target['discord_id'] = str(discord_id)
                logger.info(f"[SpotifyCog] 自動將未綁定紀錄補上 discord_id={discord_id}")
                return target
        except Exception as e:  # pragma: no cover
            logger.warning(f"自動補綁 discord_id 失敗: {e}")
        return doc

    async def _refresh_token(self, doc: dict) -> Optional[str]:
        """若 token 即將過期則嘗試 refresh。回傳可用 access_token 或 None。"""
        if not doc:
            return None
        access_token = doc.get('access_token')
        exp_at = doc.get('token_expires_at')
        refresh_token = doc.get('refresh_token')
        if not exp_at:
            return access_token
        try:
            exp_dt = datetime.fromisoformat(exp_at)
        except Exception:
            return access_token
        # 若還有 >60 秒有效就直接用
        if exp_dt > datetime.utcnow() + timedelta(seconds=60):
            return access_token
        if not refresh_token:
            return access_token  # 沒有 refresh_token 只能繼續用舊的（或失敗時提示重授權）
        cfg = Config()
        auth = aiohttp.helpers.BasicAuth(login=cfg.SPOTIFY_CLIENT_ID, password=cfg.SPOTIFY_CLIENT_SECRET)
        data = {'grant_type': 'refresh_token', 'refresh_token': refresh_token}
        try:
            async with aiohttp.ClientSession() as sess:
                async with sess.post(SPOTIFY_TOKEN_URL, data=data, auth=auth, timeout=20) as resp:
                    if resp.status >= 400:
                        txt = await resp.text()
                        logger.warning(f"Spotify refresh 失敗: {resp.status} {txt[:120]}")
                        return access_token
                    j = await resp.json()
                    new_token = j.get('access_token')
                    expires_in = j.get('expires_in', 3600)
                    if new_token:
                        new_exp = (datetime.utcnow() + timedelta(seconds=expires_in)).isoformat()
                        col = self._col_ref()
                        if col is not None:
                            col.update_one({'user_id': doc.get('user_id')}, {'$set': {'access_token': new_token, 'token_expires_at': new_exp}})
                        return new_token
        except Exception as e:
            logger.error(f"刷新 Spotify token 異常: {e}")
        return access_token

    async def _api_get(self, token: str, path: str, params: dict | None = None):
        headers = {'Authorization': f'Bearer {token}'}
        url = f"{SPOTIFY_API}{path}"
        async with aiohttp.ClientSession() as sess:
            async with sess.get(url, headers=headers, params=params, timeout=20) as resp:
                if resp.status == 401:
                    return None, 401, 'UNAUTHORIZED'
                if resp.status == 204:
                    return {}, 204, None
                if resp.status >= 400:
                    txt = await resp.text()
                    return None, resp.status, txt[:150]
                try:
                    return await resp.json(), resp.status, None
                except Exception:
                    return {}, resp.status, None

    async def _api_send(self, token: str, method: str, path: str, json_body=None, params: dict | None = None):
        headers = {'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'}
        url = f"{SPOTIFY_API}{path}"
        async with aiohttp.ClientSession() as sess:
            async with sess.request(method, url, headers=headers, json=json_body, params=params, timeout=20) as resp:
                if resp.status == 401:
                    return None, 401, 'UNAUTHORIZED'
                if resp.status == 403:
                    # 嘗試解析 JSON 以取得更精確的 reason
                    raw_txt = None
                    reason = None
                    message = None
                    try:
                        j = await resp.json()
                        if isinstance(j, dict):
                            err_obj = j.get('error') or {}
                            # Spotify 可能回傳 {"error": {"status":403, "message":..., "reason":...}}
                            message = err_obj.get('message') or j.get('message')
                            reason = err_obj.get('reason')
                        # 若解析成功，組合成可辨識字串
                        if message or reason:
                            parts = []
                            if message: parts.append(message)
                            if reason: parts.append(f"reason={reason}")
                            raw_txt = ' | '.join(parts)
                    except Exception:
                        pass
                    if not raw_txt:
                        try:
                            raw_txt = (await resp.text())[:300]
                        except Exception:
                            raw_txt = 'FORBIDDEN'
                    # 直接回傳 403 組合內容供上層辨識 premium / 無裝置 / 其他限制
                    return None, 403, raw_txt
                if resp.status in (200, 202, 204):
                    if resp.status == 204:
                        return {'ok': True}, resp.status, None
                    try:
                        return await resp.json(), resp.status, None
                    except Exception:
                        return {'ok': True}, resp.status, None
                if resp.status >= 400:
                    txt = await resp.text()
                    return None, resp.status, txt[:150]

    async def _ensure_premium(self, token: str, doc: dict) -> bool:
        # 檢查 product 是否 premium；若 doc 沒有，呼叫 /me 更新
        product = doc.get('product')
        if product:
            return str(product).lower() == 'premium'
        data, code, err = await self._api_get(token, '/me')
        if data and code < 300:
            product = data.get('product')
            col = self._col_ref()
            if col is not None:
                try:
                    col.update_one({'user_id': doc.get('user_id')}, {'$set': {'product': product, 'cached_user.product': product}})
                except Exception as e:
                    logger.debug(f"更新 product 時出錯: {e}")
            return str(product).lower() == 'premium'
        # 若 API 失敗，不確定是否 premium，回傳 False 但在上層避免誤導
        logger.warning(f"[SpotifyCog] 無法確認 premium 狀態 code={code} err={err}")
        return False

    def _ensure_linked(self, it: discord.Interaction) -> Optional[dict]:
        doc = self._get_doc(it.user.id)
        return doc

    async def _check_premium_or_reply(self, it: discord.Interaction, token: str, doc: dict) -> bool:
        product_before = doc.get('product')
        ok = await self._ensure_premium(token, doc)
        if ok:
            return True
        # 如果 product 不為 premium，但擁有播放 scopes，嘗試直接執行一次無害操作 (GET /me/player) 判斷 403 訊息
        scopes_raw = doc.get('scopes') or ''
        scopes = set(scopes_raw.split()) if isinstance(scopes_raw, str) else set(scopes_raw or [])
        missing_scopes = self.required_playback_scopes - scopes
        if missing_scopes:
            await it.followup.send(f"您的授權未包含播放控制必要 scopes：{', '.join(sorted(missing_scopes))}\n請在網站解除連結後重新授權 (需勾選播放相關權限)。", ephemeral=True)
            return False
        # 如果 scopes 足夠但 product 不為 premium，再次呼叫 /me/player 看是否真的是 premium 限制
        pdata, pcode, perr = await self._api_get(token, '/me/player')
        if pcode == 200 or pcode == 204:
            # 代表可以取得播放狀態，多半是 Premium，仍允許
            return True
        if self._is_premium_forbidden(pcode, perr):
            await it.followup.send('Spotify 回報需要 Premium 方案才能進行此操作。', ephemeral=True)
            return False
        # 其他錯誤（例如沒有作用中裝置）提示使用者啟動裝置再試
        if self._is_no_active_device(pcode, perr):
            await it.followup.send('找不到作用中播放裝置。請先在 Spotify App 播放任意歌曲後再試。', ephemeral=True)
            return False
        # 重新讀取（可能已填入）
        product_after = doc.get('product') or product_before
        if product_after is None:
            await it.followup.send('無法確認您的 Spotify 方案（API 回應失敗或逾時）。請稍後再試，或重新連結。', ephemeral=True)
            return False
        if str(product_after).lower() != 'premium':
            await it.followup.send(f'Spotify 帳號方案為 {product_after}，遠端播放控制僅支援 Premium。', ephemeral=True)
            return False
        # 理論上不會到這裡
        await it.followup.send('無法驗證 Premium 狀態。', ephemeral=True)
        return False

    def _is_premium_forbidden(self, code: int, err: Optional[str]) -> bool:
        if code != 403:
            return False
        if not err:
            return False
        low = err.lower()
        return 'premium required' in low or ('premium' in low and 'required' in low)

    def _is_no_active_device(self, code: int, err: Optional[str]) -> bool:
        if not err:
            return False
        low = err.lower()
        # 可能出現在 404 或 403（理論上 Spotify 是 404）
        if code in (403, 404):
            return ('no active device' in low) or ('player command failed' in low and 'no active device' in low)
        return False

    def _is_restriction(self, code: int, err: Optional[str]) -> bool:
        if code != 403 or not err:
            return False
        low = err.lower()
        return ('restriction violated' in low) or ('player command failed' in low and 'restriction' in low)

    async def _auto_transfer_if_possible(self, token: str) -> bool:
        """嘗試自動切換到可用裝置（優先 Computer/Speaker），以解決 NO_ACTIVE_DEVICE。成功則回傳 True。"""
        data, code, err = await self._api_get(token, '/me/player/devices')
        if code == 401 or not data:
            return False
        devices = data.get('devices') or []
        if not devices:
            return False
        # 已有作用中裝置就視為可用
        if any(d.get('is_active') for d in devices):
            return True
        # 選擇偏好的裝置
        pref = None
        for t in ('Computer', 'Speaker', 'Smartphone'):
            pref = next((d for d in devices if (d.get('type') == t and not d.get('is_restricted'))), None)
            if pref:
                break
        if not pref:
            pref = devices[0]
        body = {'device_ids': [pref.get('id')], 'play': True}
        res, scode, serr = await self._api_send(token, 'PUT', '/me/player', json_body=body)
        return bool(res and (scode and scode < 300))

    async def _api_send_with_auto_transfer(self, token: str, method: str, path: str, *, json_body=None, params=None):
        """包裝 _api_send：若回應為 NO_ACTIVE_DEVICE，嘗試自動切換裝置後重試一次。"""
        res, code, err = await self._api_send(token, method, path, json_body=json_body, params=params)
        if self._is_no_active_device(code, err):
            if await self._auto_transfer_if_possible(token):
                res, code, err = await self._api_send(token, method, path, json_body=json_body, params=params)
        return res, code, err

    @app_commands.command(name='sp_debug_link', description='(管理) 檢視目前 Spotify 綁定紀錄摘要')
    async def sp_debug_link(self, it: discord.Interaction):
        # 僅管理員使用：檢查 guild 權限或使用者 ID
        admin_ids = getattr(Config, 'ADMIN_USER_IDS', []) or []
        if str(it.user.id) not in [str(x) for x in admin_ids]:
            await it.response.send_message('需要管理員權限。', ephemeral=True)
            return
        await it.response.defer(ephemeral=True)
        col = self._col_ref()
        if col is None:
            await it.followup.send('集合不可用。', ephemeral=True)
            return
        doc = self._get_doc(it.user.id)
        if not doc:
            # 顯示集合中前 3 筆概要供排查
            sample = list(col.find().limit(3))
            lines = ['未找到綁定紀錄。樣本:']
            for s in sample:
                lines.append(f"- user_id={s.get('user_id')} discord_id={s.get('discord_id')} updated={s.get('updated_at')}")
            await it.followup.send('\n'.join(lines)[:1900], ephemeral=True)
            return
        safe = {k: doc.get(k) for k in ('user_id','discord_id','updated_at','token_expires_at')}
        safe['has_refresh_token'] = bool(doc.get('refresh_token'))
        await it.followup.send(str(safe), ephemeral=True)

    @app_commands.command(name='sp_profile', description='顯示已連結 Spotify 的使用者基本資料')
    async def sp_profile(self, it: discord.Interaction):
        await it.response.defer(ephemeral=True)
        doc = self._ensure_linked(it)
        if not doc:
            await it.followup.send('尚未連結 Spotify，請前往網站設定頁連結。', ephemeral=True)
            return
        token = await self._refresh_token(doc)
        data, code, err = await self._api_get(token, '/me')
        if not data:
            if code == 401:
                await it.followup.send('存取失敗：token 過期，請重新在網站授權。', ephemeral=True)
            else:
                await it.followup.send(f'取得資料失敗 ({code}): {err}', ephemeral=True)
            return
        embed = discord.Embed(title='Spotify 個人資料', color=0x1DB954)
        embed.add_field(name='顯示名稱', value=data.get('display_name') or '—', inline=True)
        embed.add_field(name='ID', value=data.get('id') or '—', inline=True)
        embed.add_field(name='產品（方案）', value=data.get('product') or '—', inline=True)
        followers = (data.get('followers') or {}).get('total')
        if followers is not None:
            embed.add_field(name='追隨者', value=str(followers), inline=True)
        if data.get('email'):
            embed.add_field(name='Email', value=data.get('email'), inline=True)
        if data.get('external_urls', {}).get('spotify'):
            embed.add_field(name='連結', value=f"[前往 Spotify]({data['external_urls']['spotify']})", inline=False)
        if data.get('images'):
            img = data['images'][0]
            if img.get('url'):
                embed.set_thumbnail(url=img['url'])
        # 附加唯讀面板連結欄位（僅本人 panel）
        panel_uid = (doc or {}).get('user_id')
        if panel_uid:
            panel_url = f"https://dashboard.coffeeshoptw.com/spotify/panel?user={panel_uid}"
            embed.add_field(name='面板 (唯讀)', value=f"[查看 / 分享]({panel_url})", inline=False)

        original_embed = embed

        class ProfileShareView(discord.ui.View):
            def __init__(self, owner_id: int, timeout: int = 120):
                super().__init__(timeout=timeout)
                self.owner_id = owner_id

            async def interaction_check(self, interaction: discord.Interaction) -> bool:
                if interaction.user.id != self.owner_id:
                    await interaction.response.send_message('僅指令發起者可使用此按鈕。', ephemeral=True)
                    return False
                return True

            @discord.ui.button(label='公開分享', style=discord.ButtonStyle.primary)
            async def share(self, interaction: discord.Interaction, button: discord.ui.Button):  # type: ignore
                pub = original_embed.copy()
                # 若尚未在欄位中加入面板連結（保險判斷），再補上
                try:
                    if panel_uid:
                        if not any('前往咖啡廳網站' in (f.name or '') for f in pub.fields):
                            purl = f"https://dashboard.coffeeshoptw.com/spotify/panel?user={panel_uid}"
                            pub.add_field(name='面板 (唯讀)', value=f"[查看 / 分享]({purl})", inline=False)
                except Exception:
                    pass
                pub.set_footer(text=f"由 {interaction.user.display_name} 分享 • {datetime.utcnow().strftime('%H:%M:%S')} UTC")
                try:
                    await interaction.channel.send(content=f"{interaction.user.mention} 的 Spotify 資料：", embed=pub)  # type: ignore
                    await interaction.response.send_message('已分享。', ephemeral=True)
                except Exception:
                    await interaction.response.send_message('分享失敗，可能沒有頻道訊息權限。', ephemeral=True)

        view = ProfileShareView(it.user.id)
        await it.followup.send(embed=embed, view=view, ephemeral=True)

    @app_commands.command(name='sp_premium_info', description='顯示 Premium 檢測資訊 (僅本人)')
    async def sp_premium_debug(self, it: discord.Interaction):
        await it.response.defer(ephemeral=True)
        doc = self._ensure_linked(it)
        if not doc:
            await it.followup.send('尚未連結。', ephemeral=True)
            return
        token = await self._refresh_token(doc)
        before = doc.get('product')
        ok = await self._ensure_premium(token, doc)
        after = doc.get('product')
        scopes = doc.get('scopes')
        scopes_set = set(scopes.split()) if isinstance(scopes, str) else set(scopes or [])
        missing = sorted(self.required_playback_scopes - scopes_set)
        await it.followup.send(
            f"premium_ok={ok} before={before} after={after}\nscopes_count={len(scopes_set)} missing_scopes={missing or 'None'}",
            ephemeral=True
        )

    @app_commands.command(name='sp_playlists', description='列出前 10 個 Spotify 播放清單')
    async def sp_playlists(self, it: discord.Interaction):
        await it.response.defer(ephemeral=True)
        doc = self._ensure_linked(it)
        if not doc:
            await it.followup.send('尚未連結 Spotify。', ephemeral=True)
            return
        token = await self._refresh_token(doc)
        data, code, err = await self._api_get(token, '/me/playlists', params={'limit': 10})
        if not data:
            await it.followup.send(f'讀取失敗 ({code}): {err}', ephemeral=True)
            return
        items = data.get('items', [])
        if not items:
            await it.followup.send('沒有播放清單。', ephemeral=True)
            return
        def build_embed(playlists):
            embed = discord.Embed(title='🎧 我的播放清單 (前 10)', color=0x1DB954)
            desc_lines = []
            for i, pl in enumerate(playlists, 1):
                name = pl.get('name') or '未命名'
                tracks = (pl.get('tracks') or {}).get('total')
                url = (pl.get('external_urls') or {}).get('spotify')
                owner = (pl.get('owner') or {}).get('display_name') or ''
                line = f"**{i}.** {name} ({tracks} 首)" + (f" • {owner}" if owner else '') + (f"\n{url}" if url else '')
                desc_lines.append(line)
            embed.description = '\n\n'.join(desc_lines)[:3900]
            if playlists and (playlists[0].get('images')):
                try:
                    img = playlists[0]['images'][0].get('url') if playlists[0]['images'] else None
                    if img:
                        embed.set_thumbnail(url=img)
                except Exception:
                    pass
            embed.set_footer(text='選單選取後可播放 / 分享 | /sp_tracks 查看收藏曲目')
            return embed

        original_items = items
        embed = build_embed(original_items)

        cog = self
        class PlaylistView(discord.ui.View):
            def __init__(self, owner_id: int, playlists: list[dict], *, timeout: int = 180):
                super().__init__(timeout=timeout)
                self.owner_id = owner_id
                self.playlists = playlists
                self.selected_index = 0

            async def interaction_check(self, interaction: discord.Interaction) -> bool:
                if interaction.user.id != self.owner_id:
                    await interaction.response.send_message('僅發起者可操作。', ephemeral=True)
                    return False
                return True

            def current(self):
                if not self.playlists:
                    return None
                if self.selected_index < 0 or self.selected_index >= len(self.playlists):
                    self.selected_index = 0
                return self.playlists[self.selected_index]

            @discord.ui.select(  # type: ignore
                placeholder='選擇播放清單',
                min_values=1,
                max_values=1,
                options=[discord.SelectOption(label=(p.get('name') or '未命名')[:90], value=str(i)) for i,p in enumerate(original_items)]
            )
            async def select_pl(self, interaction: discord.Interaction, select: discord.ui.Select):  # type: ignore
                try:
                    self.selected_index = int(select.values[0])
                except Exception:
                    self.selected_index = 0
                pl = self.current()
                if pl:
                    await interaction.response.send_message(f"已選擇：{pl.get('name')}", ephemeral=True)
                else:
                    await interaction.response.send_message('選擇失敗。', ephemeral=True)

            @discord.ui.button(label='播放清單', style=discord.ButtonStyle.success)
            async def play_btn(self, interaction: discord.Interaction, button: discord.ui.Button):  # type: ignore
                pl = self.current()
                if not pl:
                    await interaction.response.send_message('沒有可播放的清單。', ephemeral=True)
                    return
                uri = pl.get('uri')
                if not uri:
                    await interaction.response.send_message('清單缺少 URI。', ephemeral=True)
                    return
                t = await cog._refresh_token(doc)
                # 播放 context（無裝置時自動切換並重試）
                _, c, e = await cog._api_send_with_auto_transfer(t, 'PUT', '/me/player/play', json_body={'context_uri': uri})
                if c and c < 300:
                    await interaction.response.send_message('已送出播放。', ephemeral=True)
                else:
                    await interaction.response.send_message(f'播放失敗 ({c}): {e}', ephemeral=True)

            @discord.ui.button(label='分享', style=discord.ButtonStyle.secondary)
            async def share_btn(self, interaction: discord.Interaction, button: discord.ui.Button):  # type: ignore
                pl = self.current()
                if not pl:
                    await interaction.response.send_message('沒有可分享的清單。', ephemeral=True)
                    return
                url = (pl.get('external_urls') or {}).get('spotify')
                name = pl.get('name') or '未命名'
                if not url:
                    await interaction.response.send_message('清單沒有公開網址。', ephemeral=True)
                    return
                try:
                    await interaction.channel.send(f"{interaction.user.mention} 推薦播放清單：**{name}**\n{url}")  # type: ignore
                    await interaction.response.send_message('已分享。', ephemeral=True)
                except Exception:
                    await interaction.response.send_message('分享失敗。', ephemeral=True)

            @discord.ui.button(label='刷新', style=discord.ButtonStyle.primary)
            async def refresh_btn(self, interaction: discord.Interaction, button: discord.ui.Button):  # type: ignore
                t = await cog._refresh_token(doc)
                new_data, cc, ee = await cog._api_get(t, '/me/playlists', params={'limit': 10})
                if not new_data or cc >= 400:
                    await interaction.response.send_message(f'刷新失敗 ({cc})', ephemeral=True)
                    return
                self.playlists = new_data.get('items', [])
                # 重建 options
                select = None
                for child in self.children:
                    if isinstance(child, discord.ui.Select):
                        select = child
                        break
                if select:
                    select.options = [discord.SelectOption(label=(p.get('name') or '未命名')[:90], value=str(i)) for i,p in enumerate(self.playlists)]
                emb2 = build_embed(self.playlists)
                try:
                    await interaction.message.edit(embed=emb2, view=self)  # type: ignore
                    await interaction.response.send_message('已刷新。', ephemeral=True)
                except Exception:
                    await interaction.response.send_message('刷新顯示失敗。', ephemeral=True)

            @discord.ui.button(label='關閉', style=discord.ButtonStyle.danger)
            async def close_btn(self, interaction: discord.Interaction, button: discord.ui.Button):  # type: ignore
                for child in self.children:
                    child.disabled = True
                try:
                    await interaction.message.edit(view=self)  # type: ignore
                except Exception:
                    pass
                await interaction.response.send_message('已關閉。', ephemeral=True)

        view = PlaylistView(it.user.id, original_items)
        await it.followup.send(embed=embed, view=view, ephemeral=True)

    @app_commands.command(name='sp_tracks', description='列出前 10 首收藏曲目')
    async def sp_tracks(self, it: discord.Interaction):
        await it.response.defer(ephemeral=True)
        doc = self._ensure_linked(it)
        if not doc:
            await it.followup.send('尚未連結 Spotify。', ephemeral=True)
            return
        token = await self._refresh_token(doc)
        data, code, err = await self._api_get(token, '/me/tracks', params={'limit': 10})
        if not data:
            await it.followup.send(f'讀取失敗 ({code}): {err}', ephemeral=True)
            return
        items = data.get('items', [])
        if not items:
            await it.followup.send('沒有收藏曲目。', ephemeral=True)
            return
        def build_embed(tracks):
            embed = discord.Embed(title='❤️ 收藏曲目 (前 10)', color=0x1DB954)
            desc_lines = []
            for i, entry in enumerate(tracks, 1):
                track = entry.get('track') or {}
                title = track.get('name') or '—'
                artists = ', '.join(a.get('name') for a in track.get('artists', [])[:3]) or '—'
                url = (track.get('external_urls') or {}).get('spotify')
                added_at = entry.get('added_at')
                if added_at:
                    try:
                        added_rel = added_at.split('T')[0]
                    except Exception:
                        added_rel = ''
                else:
                    added_rel = ''
                line = f"**{i}.** {title} — {artists}" + (f" • {added_rel}" if added_rel else '') + (f"\n{url}" if url else '')
                desc_lines.append(line)
            embed.description = '\n\n'.join(desc_lines)[:3900]
            if tracks and ((tracks[0].get('track') or {}).get('album') or {}).get('images'):
                imgs = (tracks[0]['track']['album']['images'])
                if imgs:
                    embed.set_thumbnail(url=imgs[0].get('url'))
            embed.set_footer(text='選單選取後可播放 / 加入佇列 / 分享')
            return embed

        original_items = items
        embed = build_embed(original_items)
        cog = self
        class TracksView(discord.ui.View):
            def __init__(self, owner_id: int, tracks: list[dict], *, timeout: int = 180):
                super().__init__(timeout=timeout)
                self.owner_id = owner_id
                self.tracks = tracks
                self.selected_index = 0

            async def interaction_check(self, interaction: discord.Interaction) -> bool:
                if interaction.user.id != self.owner_id:
                    await interaction.response.send_message('僅發起者可操作。', ephemeral=True)
                    return False
                return True

            def current(self):
                if not self.tracks:
                    return None
                if self.selected_index < 0 or self.selected_index >= len(self.tracks):
                    self.selected_index = 0
                return self.tracks[self.selected_index]

            @discord.ui.select(  # type: ignore
                placeholder='選擇曲目',
                min_values=1,
                max_values=1,
                options=[discord.SelectOption(label=((e.get('track') or {}).get('name') or '—')[:90], value=str(i)) for i,e in enumerate(original_items)]
            )
            async def select_track(self, interaction: discord.Interaction, select: discord.ui.Select):  # type: ignore
                try:
                    self.selected_index = int(select.values[0])
                except Exception:
                    self.selected_index = 0
                trk = self.current()
                if trk:
                    name = (trk.get('track') or {}).get('name') or '—'
                    await interaction.response.send_message(f'已選擇：{name}', ephemeral=True)
                else:
                    await interaction.response.send_message('選擇失敗。', ephemeral=True)

            @discord.ui.button(label='播放', style=discord.ButtonStyle.success)
            async def play_btn(self, interaction: discord.Interaction, button: discord.ui.Button):  # type: ignore
                trk = self.current()
                if not trk:
                    await interaction.response.send_message('無曲目。', ephemeral=True)
                    return
                tdata = trk.get('track') or {}
                uri = tdata.get('uri')
                if not uri:
                    await interaction.response.send_message('缺少 URI。', ephemeral=True)
                    return
                t = await cog._refresh_token(doc)
                _, c, e = await cog._api_send_with_auto_transfer(t, 'PUT', '/me/player/play', json_body={'uris': [uri]})
                if c and c < 300:
                    await interaction.response.send_message('已送出播放。', ephemeral=True)
                else:
                    await interaction.response.send_message(f'播放失敗 ({c}): {e}', ephemeral=True)

            @discord.ui.button(label='加入佇列', style=discord.ButtonStyle.primary)
            async def queue_btn(self, interaction: discord.Interaction, button: discord.ui.Button):  # type: ignore
                trk = self.current()
                if not trk:
                    await interaction.response.send_message('無曲目。', ephemeral=True)
                    return
                tdata = trk.get('track') or {}
                uri = tdata.get('uri')
                if not uri:
                    await interaction.response.send_message('缺少 URI。', ephemeral=True)
                    return
                t = await cog._refresh_token(doc)
                _, c, e = await cog._api_send_with_auto_transfer(t, 'POST', '/me/player/queue', params={'uri': uri})
                if c and c < 300:
                    await interaction.response.send_message('已加入佇列。', ephemeral=True)
                else:
                    await interaction.response.send_message(f'加入佇列失敗 ({c}): {e}', ephemeral=True)

            @discord.ui.button(label='分享', style=discord.ButtonStyle.secondary)
            async def share_btn(self, interaction: discord.Interaction, button: discord.ui.Button):  # type: ignore
                trk = self.current()
                if not trk:
                    await interaction.response.send_message('無曲目。', ephemeral=True)
                    return
                tdata = trk.get('track') or {}
                name = tdata.get('name') or '—'
                url = (tdata.get('external_urls') or {}).get('spotify')
                if not url:
                    await interaction.response.send_message('沒有可分享連結。', ephemeral=True)
                    return
                try:
                    await interaction.channel.send(f"{interaction.user.mention} 分享歌曲：**{name}**\n{url}")  # type: ignore
                    await interaction.response.send_message('已分享。', ephemeral=True)
                except Exception:
                    await interaction.response.send_message('分享失敗。', ephemeral=True)

            @discord.ui.button(label='刷新', style=discord.ButtonStyle.primary)
            async def refresh_btn(self, interaction: discord.Interaction, button: discord.ui.Button):  # type: ignore
                t = await cog._refresh_token(doc)
                new_data, cc, ee = await cog._api_get(t, '/me/tracks', params={'limit': 10})
                if not new_data or cc >= 400:
                    await interaction.response.send_message(f'刷新失敗 ({cc})', ephemeral=True)
                    return
                self.tracks = new_data.get('items', [])
                # 更新選單 options
                select = None
                for child in self.children:
                    if isinstance(child, discord.ui.Select):
                        select = child
                        break
                if select:
                    select.options = [discord.SelectOption(label=((e.get('track') or {}).get('name') or '—')[:90], value=str(i)) for i,e in enumerate(self.tracks)]
                emb2 = build_embed(self.tracks)
                try:
                    await interaction.message.edit(embed=emb2, view=self)  # type: ignore
                    await interaction.response.send_message('已刷新。', ephemeral=True)
                except Exception:
                    await interaction.response.send_message('刷新顯示失敗。', ephemeral=True)

            @discord.ui.button(label='關閉', style=discord.ButtonStyle.danger)
            async def close_btn(self, interaction: discord.Interaction, button: discord.ui.Button):  # type: ignore
                for child in self.children:
                    child.disabled = True
                try:
                    await interaction.message.edit(view=self)  # type: ignore
                except Exception:
                    pass
                await interaction.response.send_message('已關閉。', ephemeral=True)

        view = TracksView(it.user.id, original_items)
        await it.followup.send(embed=embed, view=view, ephemeral=True)

    @app_commands.command(name='sp_search', description='搜尋 Spotify (track/artist/album)')
    @app_commands.describe(kind='搜尋類型：track / artist / album', query='關鍵字')
    async def sp_search(self, it: discord.Interaction, kind: str, query: str):
        kind = kind.lower()
        if kind not in ('track','artist','album'):
            await it.response.send_message('類型必須為 track/artist/album', ephemeral=True)
            return
        await it.response.defer(ephemeral=True)
        doc = self._ensure_linked(it)
        if not doc:
            await it.followup.send('尚未連結 Spotify。', ephemeral=True)
            return
        token = await self._refresh_token(doc)
        data, code, err = await self._api_get(token, '/search', params={'q': query, 'type': kind, 'limit': 5})
        if not data:
            await it.followup.send(f'搜尋失敗 ({code}): {err}', ephemeral=True)
            return
        container = data.get(kind + 's') or {}
        items = container.get('items', [])
        if not items:
            await it.followup.send('沒有結果。', ephemeral=True)
            return
        # 建立 Embed 輸出
        embed = discord.Embed(
            title=f"Spotify 搜尋結果 - {kind.title()}",
            description=f"關鍵字：**{query}** (前 {len(items)} 筆)",
            color=0x1DB954
        )

        def _fmt_duration(ms: int | None) -> str:
            if not ms:
                return '—'
            s = ms // 1000
            return f"{s//60}:{s%60:02d}"

        for i, item in enumerate(items, 1):
            name = item.get('name') or '—'
            url = (item.get('external_urls') or {}).get('spotify')
            label = f"{i}. {name}" if i <= 25 else name  # 25 fields 上限

            if kind == 'track':
                artists = ', '.join(a.get('name') for a in item.get('artists', [])[:3]) or '—'
                dur = _fmt_duration(item.get('duration_ms'))
                album = (item.get('album') or {}).get('name') or '—'
                value_lines = [f"👤 {artists}", f"💿 {album}", f"⏱ {dur}"]
                pop = item.get('popularity')
                if pop is not None:
                    value_lines.append(f"🔥 Popularity {pop}")
                if url:
                    value_lines.append(url)
                value = '\n'.join(value_lines)
                # 第一筆 track 用縮圖
                if i == 1:
                    imgs = (item.get('album') or {}).get('images') or []
                    if imgs:
                        embed.set_thumbnail(url=imgs[0].get('url'))

            elif kind == 'artist':
                genres = ', '.join((item.get('genres') or [])[:3]) or '—'
                followers = (item.get('followers') or {}).get('total')
                value_lines = [f"🎼 Genres: {genres}"]
                if followers is not None:
                    value_lines.append(f"👥 {followers} followers")
                pop = item.get('popularity')
                if pop is not None:
                    value_lines.append(f"🔥 Popularity {pop}")
                if url:
                    value_lines.append(url)
                value = '\n'.join(value_lines)
                if i == 1:
                    imgs = item.get('images') or []
                    if imgs:
                        embed.set_thumbnail(url=imgs[0].get('url'))

            else:  # album
                artists = ', '.join(a.get('name') for a in item.get('artists', [])[:3]) or '—'
                release = item.get('release_date') or '—'
                total_tracks = item.get('total_tracks')
                value_lines = [f"👤 {artists}", f"📅 {release}"]
                if total_tracks is not None:
                    value_lines.append(f"🎵 {total_tracks} tracks")
                if url:
                    value_lines.append(url)
                value = '\n'.join(value_lines)
                if i == 1:
                    imgs = item.get('images') or []
                    if imgs:
                        embed.set_thumbnail(url=imgs[0].get('url'))

            # Discord field value 1024 字限制
            if len(value) > 1024:
                value = value[:1000] + '...'
            embed.add_field(name=label, value=value or '—', inline=False)

        await it.followup.send(embed=embed, ephemeral=True)

    # ====================== 播放控制類 Slash 指令 ======================

    # ---------- 一起聽功能核心 ----------
    def _get_party(self, user_id: int):
        pid = self.user_party.get(user_id)
        if not pid:
            return None
        party = self.parties.get(pid)
        if not party or party.get('closed'):
            # 清除殘留
            self.user_party.pop(user_id, None)
            if pid in self.parties and party and party.get('closed'):
                self.parties.pop(pid, None)
            return None
        return party

    async def _sync_party_once(self, party: dict):
        """以主持人播放狀態同步其它成員。"""
        host_id = party['host_id']
        host_doc = self._get_doc(host_id)
        if not host_doc:
            party['closed'] = True
            return
        token = await self._refresh_token(host_doc)
        data, code, err = await self._api_get(token, '/me/player')
        if code != 200 or not data:
            return
        party['last_state'] = data
        item = (data.get('item') or {})
        track_uri = item.get('uri')
        if not track_uri:
            return
        position = data.get('progress_ms') or 0
        is_playing = data.get('is_playing')
        # 對成員同步
        for uid in list(party['members']):
            if uid == host_id:
                continue
            doc = self._get_doc(uid)
            if not doc:
                continue
            t = await self._refresh_token(doc)
            # 播放同一首
            body = {'uris': [track_uri]}
            await self._api_send(t, 'PUT', '/me/player/play', json_body=body)
            if position:
                await self._api_send(t, 'PUT', '/me/player/seek', params={'position_ms': position})
            if not is_playing:
                await self._api_send(t, 'PUT', '/me/player/pause')

    async def _party_loop(self, party_id: str):  # pragma: no cover (背景同步)
        while True:
            party = self.parties.get(party_id)
            if not party or party.get('closed'):
                break
            try:
                await self._sync_party_once(party)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.debug(f"Party {party_id} sync error: {e}")
            await asyncio.sleep(20)
        # 清理
        self.parties.pop(party_id, None)
        for uid, pid in list(self.user_party.items()):
            if pid == party_id:
                self.user_party.pop(uid, None)
        self.party_tasks.pop(party_id, None)

    def _ensure_party_task(self, party_id: str):
        if party_id in self.party_tasks:
            return
        self.party_tasks[party_id] = asyncio.create_task(self._party_loop(party_id))

    async def _list_active_listeners(self, guild: discord.Guild) -> list[dict]:
        col = self._col_ref()
        # PyMongo Collection 不支援 bool()，需用 is None 判斷
        if col is None:
            return []
        docs = col.find({'discord_id': {'$ne': None, '$ne': ''}}).limit(60)
        members_map = {m.id: m for m in guild.members}
        results = []
        sem = asyncio.Semaphore(8)

        async def check(doc):
            did_raw = doc.get('discord_id')
            try:
                did = int(did_raw)
            except Exception:
                return
            if did not in members_map:
                return
            t = await self._refresh_token(doc)
            async with sem:
                data, code, err = await self._api_get(t, '/me/player')
            if code == 200 and data and data.get('is_playing') and data.get('item'):
                item = data.get('item')
                track = item.get('name')
                artists = ', '.join(a.get('name') for a in item.get('artists', [])[:2])
                results.append({'discord_id': did, 'track': track, 'artists': artists})

        tasks = [check(d) for d in docs]
        await asyncio.gather(*tasks, return_exceptions=True)
        return results[:30]

    def _party_control_guard(self, it: discord.Interaction):
        party = self._get_party(it.user.id)
        if party and party['host_id'] != it.user.id:
            return party
        return party

    @app_commands.command(name='sp_now', description='顯示目前 Spotify 播放狀態')
    async def sp_now(self, it: discord.Interaction):
        await it.response.defer(ephemeral=True)
        doc = self._ensure_linked(it)
        if not doc:
            await it.followup.send('尚未連結 Spotify。', ephemeral=True)
            return
        party = self._get_party(it.user.id)
        if party and party['host_id'] != it.user.id:
            # 改用 host token 查詢
            host_doc = self._get_doc(party['host_id'])
            if host_doc:
                doc = host_doc
        token = await self._refresh_token(doc)
        data, code, err = await self._api_get(token, '/me/player')
        if code == 401:
            await it.followup.send('Token 過期，請重新授權。', ephemeral=True)
            return
        if code == 204 or not data:
            await it.followup.send('沒有作用中的播放裝置。', ephemeral=True)
            return
        item = (data.get('item') or {})
        device = (data.get('device') or {})
        context = data.get('context') or {}
        is_playing = data.get('is_playing')
        shuffle = data.get('shuffle_state')
        repeat = data.get('repeat_state')  # off / track / context
        progress = data.get('progress_ms') or 0
        duration = item.get('duration_ms') or 0

        def fmt_time(ms: int) -> str:
            if not ms:
                return '0:00'
            s = int(ms/1000)
            return f"{s//60}:{s%60:02d}"

        def progress_bar(p: int, d: int, width: int = 20) -> str:
            if not d or d <= 0:
                return '─'*width
            ratio = max(0.0, min(1.0, p / d))
            filled = int(ratio * width)
            if filled >= width:
                filled = width - 1  # 留一格位置放指示
            # 使用指示符號顯示頭位置
            bar_chars = ['─'] * width
            for i in range(filled):
                bar_chars[i] = '━'
            pointer_idx = min(width-1, filled)
            bar_chars[pointer_idx] = '◉'
            return ''.join(bar_chars)

        name = item.get('name') or '—'
        artists_list = [a.get('name') for a in item.get('artists', []) if a.get('name')]
        artists = ', '.join(artists_list[:3]) or '—'
        album = (item.get('album') or {}).get('name') or '—'
        track_url = (item.get('external_urls') or {}).get('spotify')
        album_url = ((item.get('album') or {}).get('external_urls') or {}).get('spotify')

        # Context (playlist / album / artist ...)
        ctx_uri = context.get('uri')
        ctx_label = None
        if ctx_uri:
            # e.g. spotify:playlist:..., spotify:album:..., spotify:artist:...
            parts = ctx_uri.split(':')
            if len(parts) >= 3:
                ctype = parts[1]
                short_id = parts[2][:10] + ('…' if len(parts[2]) > 10 else '')
                mapping = {
                    'playlist': '播放清單',
                    'album': '專輯',
                    'artist': '藝人',
                    'show': 'Podcast',
                    'episode': 'Podcast 集數'
                }
                ctx_label = f"{mapping.get(ctype, ctype)} ({short_id})"

        volume = device.get('volume_percent')
        dev_name = device.get('name') or '—'
        dev_type = device.get('type') or '—'

        bar = progress_bar(progress, duration, 24)
        timing = f"{fmt_time(progress)} / {fmt_time(duration)}"

        embed = discord.Embed(
            title='🎵 目前播放',
            color=0x1DB954,
            description=(f"{'▶️' if is_playing else '⏸️'} **{name}**\n"
                         f"by {artists}\n"
                         f"專輯: {album}")
        )
        if track_url:
            embed.add_field(name='曲目連結', value=f"[開啟 Spotify]({track_url})", inline=True)
        if album_url:
            embed.add_field(name='專輯連結', value=f"[查看專輯]({album_url})", inline=True)
        if ctx_label:
            embed.add_field(name='播放來源', value=ctx_label, inline=True)
        embed.add_field(name='裝置', value=f"{dev_name} ({dev_type})", inline=True)
        if volume is not None:
            embed.add_field(name='音量', value=f"{volume}%", inline=True)
        embed.add_field(name='模式', value=f"Shuffle: {'開' if shuffle else '關'}\nRepeat: {repeat}", inline=True)

        embed.add_field(name='進度', value=f"`{bar}`\n{timing}", inline=False)
        if item.get('album') and (item.get('album').get('images')):
            img0 = item['album']['images'][0]
            if img0.get('url'):
                embed.set_thumbnail(url=img0['url'])
        embed.set_footer(text=f"更新時間 UTC {datetime.utcnow().strftime('%H:%M:%S')} | 使用 /sp_refresh 再次查詢")
        # 加入公開分享按鈕
        user_id = it.user.id
        original_embed = embed

        class NowPlayingShareView(discord.ui.View):
            def __init__(self, owner_id: int, timeout: int = 120):
                super().__init__(timeout=timeout)
                self.owner_id = owner_id

            async def interaction_check(self, interaction: discord.Interaction) -> bool:  # 僅限本人
                if interaction.user.id != self.owner_id:
                    await interaction.response.send_message('僅指令發起者可使用此按鈕。', ephemeral=True)
                    return False
                return True

            @discord.ui.button(label='公開分享', style=discord.ButtonStyle.primary)
            async def share(self, interaction: discord.Interaction, button: discord.ui.Button):  # type: ignore
                # 複製 embed 內容，於頻道公開發布
                pub = original_embed.copy()
                pub.set_footer(text=f"由 {interaction.user.display_name} 分享 • {datetime.utcnow().strftime('%H:%M:%S')} UTC")
                # 加入唯讀面板連結（若有 user_id）
                try:
                    share_uid = (doc or {}).get('user_id')
                    if share_uid:
                        panel_url = f"https://dashboard.coffeeshoptw.com/spotify/panel?user={share_uid}"
                        # 附加到描述結尾，避免覆蓋原內容
                        existing_desc = pub.description or ''
                        if panel_url not in existing_desc:
                            pub.description = (existing_desc + '\n' if existing_desc else '') + f"此Spotify用戶的詳細資訊：\n[前往咖啡廳服務生的網站]({panel_url})"
                except Exception:
                    pass
                try:
                    await interaction.channel.send(content=f"{interaction.user.mention} 正在聽：", embed=pub)  # type: ignore
                    await interaction.response.send_message('已分享。', ephemeral=True)
                except Exception:
                    await interaction.response.send_message('分享失敗，可能沒有頻道訊息權限。', ephemeral=True)

        view = NowPlayingShareView(user_id)
        await it.followup.send(embed=embed, view=view, ephemeral=True)

    # 合併原 /sp_play_uri 與 /sp_queue_add：接受任意 Spotify 連結或 URI，自動判斷型別並播放或加入佇列
    @app_commands.command(name='sp_music_uri', description='播放或加入佇列：輸入任意 Spotify 連結或 URI (track/album/playlist/artist/show/episode)')
    @app_commands.describe(link='Spotify 連結或 URI，如 https://open.spotify.com/track/... 或 spotify:track:...', action='play 或 queue (預設 play)')
    async def sp_music_uri(self, it: discord.Interaction, link: str, action: Optional[str] = 'play'):
        await it.response.defer(ephemeral=True)
        action = (action or 'play').lower()
        if action not in ('play', 'queue', 'preview'):
            await it.followup.send('action 只能為 play / queue / preview', ephemeral=True)
            return
        doc = self._ensure_linked(it)
        if not doc:
            await it.followup.send('尚未連結 Spotify。', ephemeral=True)
            return
        party = self._get_party(it.user.id)
        if party and party['host_id'] != it.user.id:
            await it.followup.send('您正在一起聽派對中，僅主持人可控制播放。', ephemeral=True)
            return

        # 解析輸入 (URI 或 open.spotify.com URL)
        raw = link.strip()

        def parse_spotify_input(s: str):
            # 回傳 (kind, id, uri) 或 (None, None, None)
            if s.startswith('spotify:'):
                parts = s.split(':')
                # spotify:track:<id>
                if len(parts) >= 3:
                    return parts[1], parts[2], ':'.join(parts[:3])
                return None, None, None
            if 'open.spotify.com' in s:
                try:
                    u = urlparse(s)
                    path = u.path  # /track/xxx
                    seg = [p for p in path.split('/') if p]
                    if len(seg) >= 2:
                        kind = seg[0]
                        sid = seg[1]
                        # 移除 query 中 si= 參數造成的 id 截斷
                        sid = sid.split('?')[0]
                        uri = f"spotify:{kind}:{sid}"
                        return kind, sid, uri
                except Exception:
                    return None, None, None
            return None, None, None

        kind, sid, uri = parse_spotify_input(raw)
        if not uri:
            await it.followup.send('無法解析此連結，請確認是否為有效的 Spotify 連結或 URI。', ephemeral=True)
            return
        kind = kind.lower()
        token = await self._refresh_token(doc)
        # 確認播放權限與 Premium（加入佇列同樣需要播放控制 scopes）
        if action != 'preview':  # preview 僅需讀取權限，暫不強制播放 scopes
            if not await self._check_premium_or_reply(it, token, doc):
                return

        playable_context_kinds = {'album', 'playlist', 'artist', 'show'}
        single_item_kinds = {'track', 'episode'}

        # ============ 預覽資料抓取邏輯 ============
        async def build_preview_embed(kind: str, sid: str, uri: str, token: str) -> Optional[discord.Embed]:
            """根據類型抓取必要資料並建立預覽 Embed。"""
            try:
                if kind == 'track':
                    data, code, err = await self._api_get(token, f'/tracks/{sid}')
                    if not data:
                        return None
                    name = data.get('name') or '—'
                    artists = ', '.join(a.get('name') for a in data.get('artists', [])[:3]) or '—'
                    album = (data.get('album') or {}).get('name') or '—'
                    url = (data.get('external_urls') or {}).get('spotify')
                    embed = discord.Embed(title=f'🎵 單曲預覽: {name}', color=0x1DB954)
                    embed.description = f'藝人: {artists}\n專輯: {album}' + (f"\n{url}" if url else '')
                    imgs = (data.get('album') or {}).get('images') or []
                    if imgs:
                        embed.set_thumbnail(url=imgs[0].get('url'))
                    embed.set_footer(text='使用按鈕播放或加入佇列')
                    return embed
                if kind == 'episode':
                    data, code, err = await self._api_get(token, f'/episodes/{sid}')
                    if not data:
                        return None
                    name = data.get('name') or '—'
                    show = (data.get('show') or {}).get('name') or '—'
                    url = (data.get('external_urls') or {}).get('spotify')
                    embed = discord.Embed(title=f'🎧 Podcast 集數預覽: {name}', color=0x1DB954)
                    embed.description = f'節目: {show}' + (f"\n{url}" if url else '')
                    imgs = (data.get('images') or [])
                    if imgs:
                        embed.set_thumbnail(url=imgs[0].get('url'))
                    embed.set_footer(text='使用按鈕播放或加入佇列')
                    return embed
                if kind == 'album':
                    data, code, err = await self._api_get(token, f'/albums/{sid}')
                    if not data:
                        return None
                    name = data.get('name') or '—'
                    artists = ', '.join(a.get('name') for a in data.get('artists', [])[:3]) or '—'
                    url = (data.get('external_urls') or {}).get('spotify')
                    tracks = (data.get('tracks') or {}).get('items', [])
                    lines = []
                    for i, t in enumerate(tracks[:10], 1):
                        tname = t.get('name') or '—'
                        tarts = ', '.join(a.get('name') for a in t.get('artists', [])[:2])
                        lines.append(f'{i}. {tname} — {tarts}')
                    embed = discord.Embed(title=f'💿 專輯預覽: {name}', color=0x1DB954)
                    embed.description = f'藝人: {artists}\n曲目 (前 {min(10, len(tracks))}):\n' + (('\n'.join(lines)) or '—')
                    if url:
                        embed.add_field(name='Spotify', value=f'[開啟]({url})', inline=False)
                    imgs = data.get('images') or []
                    if imgs:
                        embed.set_thumbnail(url=imgs[0].get('url'))
                    embed.set_footer(text='使用按鈕播放整張專輯')
                    return embed
                if kind == 'playlist':
                    data, code, err = await self._api_get(token, f'/playlists/{sid}')
                    if not data:
                        return None
                    name = data.get('name') or '—'
                    owner = ((data.get('owner') or {}).get('display_name')) or '—'
                    url = (data.get('external_urls') or {}).get('spotify')
                    tracks_items = (data.get('tracks') or {}).get('items', [])
                    lines = []
                    count_valid = 0
                    for entry in tracks_items:
                        tr = entry.get('track') or {}
                        if not tr:
                            continue
                        tname = tr.get('name') or '—'
                        tarts = ', '.join(a.get('name') for a in tr.get('artists', [])[:2])
                        count_valid += 1
                        if count_valid <= 10:
                            lines.append(f'{count_valid}. {tname} — {tarts}')
                        if count_valid >= 10:
                            break
                    embed = discord.Embed(title=f'📜 播放清單預覽: {name}', color=0x1DB954)
                    embed.description = f'擁有者: {owner}\n首曲 (前 {min(10, count_valid)}):\n' + (('\n'.join(lines)) or '—')
                    if url:
                        embed.add_field(name='Spotify', value=f'[開啟]({url})', inline=False)
                    imgs = data.get('images') or []
                    if imgs:
                        embed.set_thumbnail(url=imgs[0].get('url'))
                    embed.set_footer(text='使用按鈕播放整份清單')
                    return embed
                if kind == 'artist':
                    # 取藝人與熱門曲目
                    info, code1, err1 = await self._api_get(token, f'/artists/{sid}')
                    tops, code2, err2 = await self._api_get(token, f'/artists/{sid}/top-tracks', params={'market': 'US'})
                    if not info:
                        return None
                    name = info.get('name') or '—'
                    genres = ', '.join(info.get('genres', [])[:3]) or '—'
                    url = (info.get('external_urls') or {}).get('spotify')
                    top_items = (tops or {}).get('tracks', []) if tops else []
                    lines = []
                    for i, t in enumerate(top_items[:10], 1):
                        tname = t.get('name') or '—'
                        lines.append(f'{i}. {tname}')
                    embed = discord.Embed(title=f'👤 藝人預覽: {name}', color=0x1DB954)
                    embed.description = f'風格: {genres}\n熱門曲目 (前 {min(10, len(top_items))}):\n' + (('\n'.join(lines)) or '—')
                    if url:
                        embed.add_field(name='Spotify', value=f'[開啟]({url})', inline=False)
                    imgs = info.get('images') or []
                    if imgs:
                        embed.set_thumbnail(url=imgs[0].get('url'))
                    embed.set_footer(text='使用按鈕播放藝人電台/精選')
                    return embed
                if kind == 'show':
                    data, code, err = await self._api_get(token, f'/shows/{sid}', params={'market': 'US'})
                    if not data:
                        return None
                    name = data.get('name') or '—'
                    publisher = data.get('publisher') or '—'
                    url = (data.get('external_urls') or {}).get('spotify')
                    episodes = (data.get('episodes') or {}).get('items', [])
                    lines = []
                    for i, ep in enumerate(episodes[:5], 1):
                        ename = ep.get('name') or '—'
                        lines.append(f'{i}. {ename}')
                    embed = discord.Embed(title=f'🎙 Podcast 節目預覽: {name}', color=0x1DB954)
                    embed.description = f'出版者: {publisher}\n最新集數 (前 {min(5, len(episodes))}):\n' + (('\n'.join(lines)) or '—')
                    if url:
                        embed.add_field(name='Spotify', value=f'[開啟]({url})', inline=False)
                    imgs = data.get('images') or []
                    if imgs:
                        embed.set_thumbnail(url=imgs[0].get('url'))
                    embed.set_footer(text='使用按鈕播放節目 (Spotify 會選擇合適內容)')
                    return embed
            except Exception:
                return None

        # 若為 preview 或使用者僅想先看資訊 (action=preview)
        if action == 'preview':
            preview = await build_preview_embed(kind, sid, uri, token)
            if not preview:
                await it.followup.send('取得預覽失敗或不支援此型別。', ephemeral=True)
                return

            # 建立互動按鈕供後續操作
            outer_self = self
            class PreviewView(discord.ui.View):
                def __init__(self, owner_id: int, kind: str, uri: str, *, timeout: int = 180):
                    super().__init__(timeout=timeout)
                    self.owner_id = owner_id
                    self.kind = kind
                    self.uri = uri

                async def interaction_check(self, interaction: discord.Interaction) -> bool:
                    if interaction.user.id != self.owner_id:
                        await interaction.response.send_message('僅發起者可操作。', ephemeral=True)
                        return False
                    return True

                @discord.ui.button(label='播放', style=discord.ButtonStyle.success)
                async def play_btn(self, interaction: discord.Interaction, button: discord.ui.Button):  # type: ignore
                    d = outer_self._get_doc(interaction.user.id)
                    if not d:
                        await interaction.response.send_message('尚未連結 Spotify。', ephemeral=True)
                        return
                    t = await outer_self._refresh_token(d)
                    if not await outer_self._check_premium_or_reply(interaction, t, d):
                        return
                    body = {'context_uri': self.uri} if self.kind in playable_context_kinds else {'uris': [self.uri]}
                    _, c, e = await outer_self._api_send_with_auto_transfer(t, 'PUT', '/me/player/play', json_body=body)
                    if c and c < 300:
                        await interaction.response.send_message('已送出播放。', ephemeral=True)
                    else:
                        await interaction.response.send_message(f'播放失敗 ({c}): {e}', ephemeral=True)

                @discord.ui.button(label='加入佇列', style=discord.ButtonStyle.primary, disabled=False)
                async def queue_btn(self, interaction: discord.Interaction, button: discord.ui.Button):  # type: ignore
                    if self.kind not in single_item_kinds:
                        await interaction.response.send_message('僅單曲 / 集數可加入佇列。', ephemeral=True)
                        return
                    d = outer_self._get_doc(interaction.user.id)
                    if not d:
                        await interaction.response.send_message('尚未連結 Spotify。', ephemeral=True)
                        return
                    t = await outer_self._refresh_token(d)
                    if not await outer_self._check_premium_or_reply(interaction, t, d):
                        return
                    _, c, e = await outer_self._api_send_with_auto_transfer(t, 'POST', '/me/player/queue', params={'uri': self.uri})
                    if c and c < 300:
                        await interaction.response.send_message('已加入佇列。', ephemeral=True)
                    else:
                        await interaction.response.send_message(f'加入佇列失敗 ({c}): {e}', ephemeral=True)

                @discord.ui.button(label='公開分享', style=discord.ButtonStyle.secondary)
                async def share_btn(self, interaction: discord.Interaction, button: discord.ui.Button):  # type: ignore
                    try:
                        pub = preview.copy()
                        pub.set_footer(text=f"由 {interaction.user.display_name} 分享 • {datetime.utcnow().strftime('%H:%M:%S')} UTC")
                        await interaction.channel.send(content=f"{interaction.user.mention} 分享 Spotify 內容：", embed=pub)  # type: ignore
                        await interaction.response.send_message('已分享。', ephemeral=True)
                    except Exception:
                        await interaction.response.send_message('分享失敗。', ephemeral=True)

                @discord.ui.button(label='關閉', style=discord.ButtonStyle.danger)
                async def close_btn(self, interaction: discord.Interaction, button: discord.ui.Button):  # type: ignore
                    for child in self.children:
                        child.disabled = True
                    try:
                        await interaction.message.edit(view=self)  # type: ignore
                    except Exception:
                        pass
                    await interaction.response.send_message('已關閉。', ephemeral=True)

            view = PreviewView(it.user.id, kind, uri)
            # 若種類不是單曲/集數，加入佇列按鈕失效
            for child in view.children:
                if isinstance(child, discord.ui.Button) and child.label == '加入佇列' and kind not in single_item_kinds:
                    child.disabled = True
            await it.followup.send(embed=preview, view=view, ephemeral=True)
            return

        if action == 'queue':
            # 只能 queue track / episode
            if kind not in single_item_kinds:
                await it.followup.send('加入佇列僅支援單曲或單一 Podcast 集數 (track / episode)。', ephemeral=True)
                return
            # 呼叫 queue API
            _, code, err = await self._api_send_with_auto_transfer(token, 'POST', '/me/player/queue', params={'uri': uri})
            if code == 401:
                await it.followup.send('Token 過期。', ephemeral=True)
                return
            if self._is_no_active_device(code, err):
                await it.followup.send('沒有作用中的播放裝置，請先在 Spotify App 播放一首歌後再試。', ephemeral=True)
                return
            if code and code < 300:
                await it.followup.send('已加入佇列。', ephemeral=True)
            else:
                await it.followup.send(f'加入佇列失敗 ({code}): {err}', ephemeral=True)
            return

        # action == play
        body = None
        if kind in playable_context_kinds:
            body = {'context_uri': uri}
        elif kind in single_item_kinds:
            body = {'uris': [uri]}
        else:
            # 未知型別仍嘗試當作單一 URI 播放
            body = {'uris': [uri]}

        _, code, err = await self._api_send_with_auto_transfer(token, 'PUT', '/me/player/play', json_body=body)
        if code == 401:
            await it.followup.send('Token 過期。', ephemeral=True)
            return
        if self._is_no_active_device(code, err):
            await it.followup.send('沒有作用中的播放裝置，請先開啟 Spotify 播放 (手機/桌面/Web)。', ephemeral=True)
            return
        if self._is_premium_forbidden(code, err):
            await it.followup.send('需要 Spotify Premium 才能遠端播放。', ephemeral=True)
            return
        if code and code < 300:
            await it.followup.send('已送出播放。', ephemeral=True)
        else:
            await it.followup.send(f'播放失敗 ({code}): {err}', ephemeral=True)

    
    @app_commands.command(name='sp_pause', description='暫停 Spotify 播放')
    async def sp_pause(self, it: discord.Interaction):
        await it.response.defer(ephemeral=True)
        doc = self._ensure_linked(it)
        if not doc:
            await it.followup.send('尚未連結。', ephemeral=True)
            return
        party = self._get_party(it.user.id)
        if party and party['host_id'] != it.user.id:
            await it.followup.send('一起聽派對中僅主持人可控制。', ephemeral=True)
            return
        token = await self._refresh_token(doc)
        if not await self._check_premium_or_reply(it, token, doc):
            return
        # 先查詢狀態，若已經是暫停則直接回復，避免 Spotify 回傳 restriction 403
        state, scode, serr = await self._api_get(token, '/me/player')
        if scode == 200 and state and state.get('is_playing') is False:
            await it.followup.send('目前已是暫停狀態。', ephemeral=True)
            return
        res, code, err = await self._api_send(token, 'PUT', '/me/player/pause')
        if code == 401:
            await it.followup.send('Token 過期。', ephemeral=True)
            return
        if self._is_premium_forbidden(code, err):
            await it.followup.send('需要 Spotify Premium 才能暫停遠端播放。', ephemeral=True)
            return
        if self._is_no_active_device(code, err):
            await it.followup.send('沒有作用中的播放裝置。請先在 Spotify App 播放任意歌曲，或使用 /sp_play_uri 啟動。', ephemeral=True)
            return
        # 若是 restriction（多半是已經暫停）再確認一次狀態視為成功
        if self._is_restriction(code, err):
            state2, scode2, serr2 = await self._api_get(token, '/me/player')
            if scode2 == 200 and state2 and state2.get('is_playing') is False:
                await it.followup.send('目前已是暫停狀態。', ephemeral=True)
                return
        if not res:
            await it.followup.send(f'暫停失敗 ({code}): {err}', ephemeral=True)
            return
        await it.followup.send('已暫停。', ephemeral=True)

    @app_commands.command(name='sp_resume', description='恢復播放')
    async def sp_resume(self, it: discord.Interaction):
        await it.response.defer(ephemeral=True)
        doc = self._ensure_linked(it)
        if not doc:
            await it.followup.send('尚未連結。', ephemeral=True)
            return
        party = self._get_party(it.user.id)
        if party and party['host_id'] != it.user.id:
            await it.followup.send('一起聽派對中僅主持人可控制。', ephemeral=True)
            return
        token = await self._refresh_token(doc)
        if not await self._check_premium_or_reply(it, token, doc):
            return
        # 若已在播放中則直接回覆
        state, scode, serr = await self._api_get(token, '/me/player')
        if scode == 200 and state and state.get('is_playing') is True:
            await it.followup.send('目前已在播放中。', ephemeral=True)
            return
        res, code, err = await self._api_send_with_auto_transfer(token, 'PUT', '/me/player/play')
        if code == 401:
            await it.followup.send('Token 過期。', ephemeral=True)
            return
        if self._is_premium_forbidden(code, err):
            await it.followup.send('需要 Spotify Premium 才能控制播放。', ephemeral=True)
            return
        if self._is_no_active_device(code, err):
            await it.followup.send('沒有作用中的播放裝置。請先開啟 Spotify 裝置或 Web 播放，或用 /sp_play_uri 指定內容啟動。', ephemeral=True)
            return
        if self._is_restriction(code, err):
            state2, scode2, serr2 = await self._api_get(token, '/me/player')
            if scode2 == 200 and state2 and state2.get('is_playing') is True:
                await it.followup.send('目前已在播放中。', ephemeral=True)
                return
        if not res:
            await it.followup.send(f'恢復失敗 ({code}): {err}', ephemeral=True)
            return
        await it.followup.send('已恢復播放。', ephemeral=True)

    @app_commands.command(name='sp_next', description='下一首')
    async def sp_next(self, it: discord.Interaction):
        await it.response.defer(ephemeral=True)
        doc = self._ensure_linked(it)
        if not doc:
            await it.followup.send('尚未連結。', ephemeral=True)
            return
        party = self._get_party(it.user.id)
        if party and party['host_id'] != it.user.id:
            await it.followup.send('一起聽派對中僅主持人可控制。', ephemeral=True)
            return
        token = await self._refresh_token(doc)
        if not await self._check_premium_or_reply(it, token, doc):
            return
        res, code, err = await self._api_send(token, 'POST', '/me/player/next')
        if code == 401:
            await it.followup.send('Token 過期。', ephemeral=True)
            return
        if self._is_premium_forbidden(code, err):
            await it.followup.send('需要 Spotify Premium 才能切換曲目。', ephemeral=True)
            return
        if self._is_no_active_device(code, err):
            await it.followup.send('沒有作用中的播放裝置。請先在 Spotify App 播放任意歌曲後再試。', ephemeral=True)
            return
        if self._is_restriction(code, err):
            await it.followup.send('無法跳到下一首：可能已在播放清單尾端、單曲播放或無下一首。', ephemeral=True)
            return
        if not res:
            await it.followup.send(f'操作失敗 ({code}): {err}', ephemeral=True)
            return
        await it.followup.send('已切換下一首。', ephemeral=True)

    @app_commands.command(name='sp_prev', description='上一首')
    async def sp_prev(self, it: discord.Interaction):
        await it.response.defer(ephemeral=True)
        doc = self._ensure_linked(it)
        if not doc:
            await it.followup.send('尚未連結。', ephemeral=True)
            return
        party = self._get_party(it.user.id)
        if party and party['host_id'] != it.user.id:
            await it.followup.send('一起聽派對中僅主持人可控制。', ephemeral=True)
            return
        token = await self._refresh_token(doc)
        if not await self._check_premium_or_reply(it, token, doc):
            return
        res, code, err = await self._api_send(token, 'POST', '/me/player/previous')
        if code == 401:
            await it.followup.send('Token 過期。', ephemeral=True)
            return
        if self._is_premium_forbidden(code, err):
            await it.followup.send('需要 Spotify Premium 才能切換曲目。', ephemeral=True)
            return
        if self._is_no_active_device(code, err):
            await it.followup.send('沒有作用中的播放裝置。請先開始播放。', ephemeral=True)
            return
        if self._is_restriction(code, err):
            await it.followup.send('無法回到上一首：可能已在第一首或只有單曲。', ephemeral=True)
            return
        if not res:
            await it.followup.send(f'操作失敗 ({code}): {err}', ephemeral=True)
            return
        await it.followup.send('已切換上一首。', ephemeral=True)

    @app_commands.command(name='sp_seek', description='跳到指定秒數位置')
    @app_commands.describe(position='目標秒數 (整數)')
    async def sp_seek(self, it: discord.Interaction, position: int):
        await it.response.defer(ephemeral=True)
        if position < 0:
            await it.followup.send('秒數需 >= 0', ephemeral=True)
            return
        doc = self._ensure_linked(it)
        if not doc:
            await it.followup.send('尚未連結。', ephemeral=True)
            return
        party = self._get_party(it.user.id)
        if party and party['host_id'] != it.user.id:
            await it.followup.send('一起聽派對中僅主持人可控制。', ephemeral=True)
            return
        token = await self._refresh_token(doc)
        if not await self._check_premium_or_reply(it, token, doc):
            return
        res, code, err = await self._api_send(token, 'PUT', '/me/player/seek', params={'position_ms': position * 1000})
        if code == 401:
            await it.followup.send('Token 過期。', ephemeral=True)
            return
        if self._is_premium_forbidden(code, err):
            await it.followup.send('需要 Spotify Premium 才能跳轉。', ephemeral=True)
            return
        if self._is_no_active_device(code, err):
            await it.followup.send('沒有作用中的播放裝置。請在 Spotify App 播放後再試。', ephemeral=True)
            return
        if not res:
            await it.followup.send(f'操作失敗 ({code}): {err}', ephemeral=True)
            return
        await it.followup.send(f'已跳至 {position} 秒。', ephemeral=True)

    @app_commands.command(name='sp_volume', description='設定音量 (0-100)')
    async def sp_volume(self, it: discord.Interaction, volume: int):
        await it.response.defer(ephemeral=True)
        if volume < 0 or volume > 100:
            await it.followup.send('音量必須 0~100。', ephemeral=True)
            return
        doc = self._ensure_linked(it)
        if not doc:
            await it.followup.send('尚未連結。', ephemeral=True)
            return
        party = self._get_party(it.user.id)
        if party and party['host_id'] != it.user.id:
            await it.followup.send('一起聽派對中僅主持人可控制。', ephemeral=True)
            return
        token = await self._refresh_token(doc)
        if not await self._check_premium_or_reply(it, token, doc):
            return
        res, code, err = await self._api_send(token, 'PUT', '/me/player/volume', params={'volume_percent': volume})
        if code == 401:
            await it.followup.send('Token 過期。', ephemeral=True)
            return
        if self._is_premium_forbidden(code, err):
            await it.followup.send('需要 Spotify Premium 才能調整音量。', ephemeral=True)
            return
        if self._is_no_active_device(code, err):
            await it.followup.send('沒有作用中的播放裝置。請先啟動播放或切換裝置 (/sp_devices /sp_transfer)。', ephemeral=True)
            return
        if not res:
            await it.followup.send(f'設定失敗 ({code}): {err}', ephemeral=True)
            return
        await it.followup.send(f'音量已調整為 {volume}%。', ephemeral=True)

    @app_commands.command(name='sp_devices', description='列出可用播放裝置')
    async def sp_devices(self, it: discord.Interaction):
        await it.response.defer(ephemeral=True)
        doc = self._ensure_linked(it)
        if not doc:
            await it.followup.send('尚未連結。', ephemeral=True)
            return
    # 非主持人顯示主持人裝置？仍使用自己 token 以便選擇自身裝置，故不變。
        token = await self._refresh_token(doc)
        data, code, err = await self._api_get(token, '/me/player/devices')
        if code == 401:
            await it.followup.send('Token 過期。', ephemeral=True)
            return
        if not data:
            await it.followup.send(f'取得失敗 ({code}): {err}', ephemeral=True)
            return
        devices = data.get('devices', [])
        if not devices:
            await it.followup.send('沒有裝置 (請打開 Spotify App 或 Web Playback)。', ephemeral=True)
            return
        # 美化輸出：使用 Embed，標記作用中裝置，顯示音量、私有模式與可否用作播放
        embed = discord.Embed(title='Spotify 裝置列表', color=0x1DB954)
        active_idx = None
        lines = []
        for idx, d in enumerate(devices[:25], 1):
            name = d.get('name') or '—'
            dtype = d.get('type') or '—'
            did = d.get('id') or '—'
            vol = d.get('volume_percent')
            vol_txt = f"{vol}%" if vol is not None else '—'
            active = d.get('is_active')
            restr = []
            if d.get('is_private_session'): restr.append('Private')
            if not d.get('is_restricted'): pass
            else: restr.append('Restricted')
            caps = []
            if d.get('supports_volume'): caps.append('Vol')
            tag_extra = (' | '.join(restr + caps)) if (restr or caps) else ''
            prefix = '▶️' if active else f'{idx}.'
            if active: active_idx = idx
            short_id = did[:10] + ('…' if did and len(did) > 10 else '')
            lines.append(f"{prefix} {name} ({dtype})  音量:{vol_txt}  ID:`{short_id}`{('  ' + tag_extra) if tag_extra else ''}")
        desc = '\n'.join(lines)
        if active_idx:
            embed.description = f"作用中裝置標記為 ▶️\n\n{desc[:3800]}"
        else:
            embed.description = desc[:3900]
        embed.set_footer(text='使用 /sp_transfer 切換；/sp_volume 調整音量')
        await it.followup.send(embed=embed, ephemeral=True)

    @app_commands.command(name='sp_transfer', description='切換播放裝置 (需提供 device_id)')
    async def sp_transfer(self, it: discord.Interaction, device_id: str, play: Optional[bool] = False):
        await it.response.defer(ephemeral=True)
        doc = self._ensure_linked(it)
        if not doc:
            await it.followup.send('尚未連結。', ephemeral=True)
            return
        party = self._get_party(it.user.id)
        if party and party['host_id'] != it.user.id:
            await it.followup.send('一起聽派對中僅主持人可控制。', ephemeral=True)
            return
        token = await self._refresh_token(doc)
        if not await self._check_premium_or_reply(it, token, doc):
            return
        body = {'device_ids': [device_id], 'play': bool(play)}
        res, code, err = await self._api_send(token, 'PUT', '/me/player', json_body=body)
        if code == 401:
            await it.followup.send('Token 過期。', ephemeral=True)
            return
        if self._is_premium_forbidden(code, err):
            await it.followup.send('需要 Spotify Premium 才能切換播放裝置。', ephemeral=True)
            return
        if self._is_no_active_device(code, err):
            await it.followup.send('沒有作用中的播放裝置或無法切換，請確認目標 device_id 有出現在 /sp_devices。', ephemeral=True)
            return
        if not res:
            await it.followup.send(f'切換失敗 ({code}): {err}', ephemeral=True)
            return
        await it.followup.send('已切換裝置。', ephemeral=True)

    # ============== 一起聽 Slash 指令 ==============
    # 移除 name_localizations 以兼容目前 discord.py 版本
    @app_commands.command(name='sp_party', description='列出正在聽歌的使用者 / 建立「一起聽」')
    @app_commands.describe(create='勾選以建立新的派對 (若尚未在派對中)')
    async def sp_party(self, it: discord.Interaction, create: Optional[bool] = False):
        await it.response.defer(ephemeral=True)
        if not it.guild:
            await it.followup.send('僅可在伺服器中使用。', ephemeral=True)
            return
        doc = self._ensure_linked(it)
        if not doc:
            await it.followup.send('尚未連結 Spotify。', ephemeral=True)
            return
        party = self._get_party(it.user.id)
        active = await self._list_active_listeners(it.guild)
        def build_embed(party_obj, active_list):
            embed = discord.Embed(title='🎉 一起聽 / 活躍聽歌列表', color=0x1DB954)
            if active_list:
                listener_lines = [f"<@{a['discord_id']}> 🎵 {a['track']} - {a['artists']}" for a in active_list[:15]]
                embed.add_field(name='正在聽歌', value='\n'.join(listener_lines)[:1000], inline=False)
            else:
                embed.add_field(name='正在聽歌', value='（無）', inline=False)
            if party_obj:
                embed.add_field(
                    name='你的派對',
                    value=f"ID: **{party_obj['id']}**\n主持人: <@{party_obj['host_id']}>\n成員: {len(party_obj['members'])} 人",
                    inline=False
                )
            else:
                embed.add_field(name='你的派對', value='（未加入）', inline=False)
            embed.set_footer(text='同步每 20 秒 | 使用按鈕進行操作')
            return embed

        # 若使用 create 參數且還沒有派對 => 建立
        if create and not party:
            pid = uuid.uuid4().hex[:8]
            party = {
                'id': pid,
                'host_id': it.user.id,
                'members': {it.user.id},
                'created_at': datetime.utcnow(),
                'last_state': None,
                'closed': False
            }
            self.parties[pid] = party
            self.user_party[it.user.id] = pid
            self._ensure_party_task(pid)

        embed = build_embed(party, active)
        cog = self
        class PartyView(discord.ui.View):
            def __init__(self, owner_id: int, *, timeout: int = 180):
                super().__init__(timeout=timeout)
                self.owner_id = owner_id

            async def interaction_check(self, interaction: discord.Interaction) -> bool:
                if interaction.user.id != self.owner_id:
                    await interaction.response.send_message('僅發起者可操作。', ephemeral=True)
                    return False
                return True

            @discord.ui.button(label='建立派對', style=discord.ButtonStyle.success, disabled=bool(party))
            async def create_btn(self, interaction: discord.Interaction, button: discord.ui.Button):  # type: ignore
                if cog._get_party(interaction.user.id):
                    await interaction.response.send_message('已在派對中。', ephemeral=True)
                    return
                pid = uuid.uuid4().hex[:8]
                new_party = {
                    'id': pid,
                    'host_id': interaction.user.id,
                    'members': {interaction.user.id},
                    'created_at': datetime.utcnow(),
                    'last_state': None,
                    'closed': False
                }
                cog.parties[pid] = new_party
                cog.user_party[interaction.user.id] = pid
                cog._ensure_party_task(pid)
                new_active = await cog._list_active_listeners(interaction.guild)
                emb2 = build_embed(new_party, new_active)
                try:
                    # 禁用建立按鈕
                    button.disabled = True
                    await interaction.message.edit(embed=emb2, view=self)  # type: ignore
                except Exception:
                    pass
                await interaction.response.send_message(f'已建立派對 ID={pid}', ephemeral=True)

            @discord.ui.button(label='刷新', style=discord.ButtonStyle.primary)
            async def refresh_btn(self, interaction: discord.Interaction, button: discord.ui.Button):  # type: ignore
                p = cog._get_party(interaction.user.id)
                new_active = await cog._list_active_listeners(interaction.guild)
                emb2 = build_embed(p, new_active)
                try:
                    await interaction.message.edit(embed=emb2, view=self)  # type: ignore
                    await interaction.response.send_message('已刷新列表。', ephemeral=True)
                except Exception:
                    await interaction.response.send_message('刷新失敗。', ephemeral=True)

            @discord.ui.button(label='分享派對 ID', style=discord.ButtonStyle.secondary, disabled=not bool(party))
            async def share_btn(self, interaction: discord.Interaction, button: discord.ui.Button):  # type: ignore
                p = cog._get_party(interaction.user.id)
                if not p:
                    await interaction.response.send_message('尚未在派對中。', ephemeral=True)
                    return
                try:
                    await interaction.channel.send(f"{interaction.user.mention} 的一起聽派對 ID：**{p['id']}** (使用 /sp_party_join 加入)")  # type: ignore
                    await interaction.response.send_message('已分享。', ephemeral=True)
                except Exception:
                    await interaction.response.send_message('分享失敗。', ephemeral=True)

            @discord.ui.button(label='退出派對', style=discord.ButtonStyle.danger, disabled=not bool(party))
            async def leave_btn(self, interaction: discord.Interaction, button: discord.ui.Button):  # type: ignore
                p = cog._get_party(interaction.user.id)
                if not p:
                    await interaction.response.send_message('不在派對中。', ephemeral=True)
                    return
                if p['host_id'] == interaction.user.id:
                    # Host 離開 => 解散
                    cog._stop_party(p['id'], reason='host_button')
                    await interaction.response.send_message('已解散派對。', ephemeral=True)
                else:
                    p['members'].discard(interaction.user.id)
                    cog.user_party.pop(interaction.user.id, None)
                    await interaction.response.send_message('已退出派對。', ephemeral=True)
                new_active = await cog._list_active_listeners(interaction.guild)
                emb2 = build_embed(cog._get_party(interaction.user.id), new_active)
                # 更新按鈕狀態
                for child in self.children:
                    if isinstance(child, discord.ui.Button) and child.label in ('退出派對','分享派對 ID'):
                        child.disabled = True
                    if isinstance(child, discord.ui.Button) and child.label == '建立派對':
                        child.disabled = False
                try:
                    await interaction.message.edit(embed=emb2, view=self)  # type: ignore
                except Exception:
                    pass

            @discord.ui.button(label='關閉', style=discord.ButtonStyle.danger)
            async def close_btn(self, interaction: discord.Interaction, button: discord.ui.Button):  # type: ignore
                for child in self.children:
                    child.disabled = True
                try:
                    await interaction.message.edit(view=self)  # type: ignore
                except Exception:
                    pass
                await interaction.response.send_message('已關閉。', ephemeral=True)

        view = PartyView(it.user.id)
        await it.followup.send(embed=embed, view=view, ephemeral=True)

    @app_commands.command(name='sp_party_join', description='加入「一起聽」派對')
    @app_commands.describe(party_id='派對 ID')
    async def sp_party_join(self, it: discord.Interaction, party_id: str):
        await it.response.defer(ephemeral=True)
        doc = self._ensure_linked(it)
        if not doc:
            await it.followup.send('尚未連結 Spotify。', ephemeral=True)
            return
        if self._get_party(it.user.id):
            await it.followup.send('您已在派對中。', ephemeral=True)
            return
        party = self.parties.get(party_id)
        if not party or party.get('closed'):
            await it.followup.send('派對不存在或已結束。', ephemeral=True)
            return
        if len(party['members']) >= 8:
            await it.followup.send('派對已滿 (最多 8 人)。', ephemeral=True)
            return
        party['members'].add(it.user.id)
        self.user_party[it.user.id] = party_id
        await it.followup.send(f"已加入派對 {party_id} (主持人: <@{party['host_id']}>)。稍後將同步歌曲。", ephemeral=True)
        # 嘗試立即同步一次
        await self._sync_party_once(party)

    # ---- 退出 / 解散 功能 ----

    def _stop_party(self, party_id: str, reason: str = None):
        party = self.parties.get(party_id)
        if not party:
            return
        party['closed'] = True
        # 移除所有成員映射
        for uid in list(self.user_party.keys()):
            if self.user_party.get(uid) == party_id:
                self.user_party.pop(uid, None)
        # 取消背景同步 task
        task = self.party_tasks.pop(party_id, None)
        if task:
            task.cancel()
        # 從主表刪除
        self.parties.pop(party_id, None)

    @app_commands.command(name='sp_party_leave', description='退出目前的一起聽派對')
    async def sp_party_leave(self, it: discord.Interaction):
        await it.response.defer(ephemeral=True)
        party = self._get_party(it.user.id)
        if not party:
            await it.followup.send('您目前不在任何一起聽派對中。', ephemeral=True)
            return
        pid = party['id']
        # 若為主持人 => 視同解散
        if party['host_id'] == it.user.id:
            self._stop_party(pid, reason='host_leave')
            await it.followup.send(f'已解散派對 {pid}（主持人離開）。', ephemeral=True)
            return
        # 一般成員離開
        party['members'].discard(it.user.id)
        self.user_party.pop(it.user.id, None)
        # 若派對沒人了也解散
        if not party['members'] or (party['members'] == {party['host_id']} and party['host_id'] not in self.user_party):
            self._stop_party(pid, reason='empty')
            await it.followup.send(f'已退出並自動解散空派對 {pid}。', ephemeral=True)
            return
        await it.followup.send(f'已退出派對 {pid}。', ephemeral=True)

    @app_commands.command(name='sp_party_disband', description='解散自己主持的派對')
    async def sp_party_disband(self, it: discord.Interaction):
        await it.response.defer(ephemeral=True)
        party = self._get_party(it.user.id)
        if not party:
            await it.followup.send('您不在派對中。', ephemeral=True)
            return
        if party['host_id'] != it.user.id:
            await it.followup.send('只有主持人可以解散派對。', ephemeral=True)
            return
        pid = party['id']
        self._stop_party(pid, reason='manual')
        await it.followup.send(f'已解散派對 {pid}。', ephemeral=True)


async def setup(bot):
    await bot.add_cog(SpotifyCog(bot))
