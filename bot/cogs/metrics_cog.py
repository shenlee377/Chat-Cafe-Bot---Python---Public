import discord
import asyncio
from datetime import datetime, timedelta
from discord.ext import commands, tasks
import json
import traceback

try:
    from web.db_mongo import get_cache as mongo_get_cache, set_cache as mongo_set_cache
except Exception:  # Fallback no-op for safety
    def mongo_get_cache(*a, **k): return None  # type: ignore
    def mongo_set_cache(*a, **k): return None  # type: ignore

# Optional Cloudflare R2 helpers（若不存在則靜默忽略）
try:
    from Userfile.cloudflare.storage_cloudflare import upload_bytes, R2_ENDPOINT, R2_BUCKET  # type: ignore
except Exception:  # pragma: no cover
    def upload_bytes(*a, **k): return False  # type: ignore
    R2_ENDPOINT = None  # type: ignore
    R2_BUCKET = None  # type: ignore

MESSAGE_CACHE_TTL = 7 * 24 * 3600  # 7 天
ANNOUNCEMENT_MAX_EVENTS = 200  # 最近保留公告事件數
REALTIME_UPLOAD_INTERVAL_SECS = 30  # 與 flush loop 同步（可視需要調整）

R2_REALTIME_PREFIX = "insights/realtime"  # R2 目錄：統一前端抓取路徑


def _safe_iso(dt: datetime | None) -> str | None:
    try:
        if not dt:
            return None
        return dt.replace(tzinfo=None).isoformat()
    except Exception:
        return None

class MetricsCog(commands.Cog):
    """收集訊息/公告/指令（指令計數已在 bot.py）輕量指標，供 server_insight API 使用。

    設計：
    1. 以記憶體暫存即時累加 (self._minute_counter / self._hour_counter)。
    2. 每 30 秒 flush 將資料合併進 Mongo 快取 key：
       - message_metrics: {
           'by_minute': { 'YYYY-MM-DDTHH:MM': count, ... (最近 1440 分鐘) },
           'by_hour':   { 'YYYY-MM-DDTHH': count, ... (最近 168 小時) },
           'updated_at': ISO
         }
       - announcement_events: [ {id, channel_id, channel_name, author_id, author, created_at, content_length, mentions_roles, mentions_users, has_embed, attachments, reactions} ... 最近 200 ]
    3. 讀取 engagement / announcements API 時即可匯總。
    """

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._minute_counter = 0
        self._hour_counter = 0
        self._lock = asyncio.Lock()
        # 追蹤活躍 (retention) 暫存：user_id => {first_join_at, last_active_at, msg_count, react_count}
        self._member_activity_cache = {}
        # 每小時語音 / 訊息熱度矩陣 (weekday 0-6, hour 0-23) -> count
        self._message_heatmap = {}  # key f"{weekday}:{hour}" => count
        # 最近 Thread 建立事件（簡化）
        self._recent_threads = []  # list[{id,name,owner_id,created_at}]
        # 最近一次已上傳 R2 時間戳（避免過度頻繁重複上傳，如需節流可用）
        self._last_r2_upload_ts = 0.0
        self._r2_enabled = bool(R2_ENDPOINT and R2_BUCKET)
        if not self.flush_metrics.is_running():  # type: ignore
            self.flush_metrics.start()

    def cog_unload(self):
        try:
            if self.flush_metrics.is_running():  # type: ignore
                self.flush_metrics.cancel()
        except Exception:
            pass

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        # 不統計機器人自身 + 系統訊息
        if not message or getattr(message, 'author', None) is None:
            return
        if message.author.bot:
            return
        async with self._lock:
            self._minute_counter += 1
            self._hour_counter += 1
        # 公告頻道事件記錄
        is_announcement = False
        try:
            ch = getattr(message, 'channel', None)
            if ch:
                if hasattr(ch, 'is_news') and callable(getattr(ch, 'is_news')):
                    is_announcement = ch.is_news()
                else:
                    t = getattr(ch, 'type', None)
                    is_announcement = (str(t) == 'news')
        except Exception:
            is_announcement = False
        if is_announcement:
            try:
                ev = {
                    'id': str(message.id),
                    'channel_id': str(message.channel.id),
                    'channel_name': getattr(message.channel, 'name', ''),
                    'author_id': str(message.author.id),
                    'author': f"{message.author.name}#{message.author.discriminator}",
                    'created_at': message.created_at.replace(tzinfo=None).isoformat(),
                    'content_length': len(message.content or ''),
                    'mentions_roles': len(getattr(message, 'role_mentions', []) or []),
                    'mentions_users': len(getattr(message, 'mentions', []) or []),
                    'has_embed': bool(message.embeds),
                    'attachments': len(message.attachments),
                    'reactions': sum(getattr(r, 'count', 0) for r in message.reactions) if message.reactions else 0
                }
                cache = mongo_get_cache('announcement_events') or []
                if not isinstance(cache, list):
                    cache = []
                cache.append(ev)
                cache = cache[-ANNOUNCEMENT_MAX_EVENTS:]
                mongo_set_cache('announcement_events', cache, ttl_seconds=MESSAGE_CACHE_TTL)
            except Exception:
                pass
        # Retention: 訊息等同活躍
        try:
            uid = str(message.author.id)
            now_iso = datetime.utcnow().isoformat()
            ma = self._member_activity_cache.get(uid) or {}
            if 'first_join_at' not in ma:
                # 若 guild 成員物件可取 joined_at
                try:
                    ja = getattr(message.author, 'joined_at', None)
                    if ja:
                        ma['first_join_at'] = ja.replace(tzinfo=None).isoformat()
                except Exception:
                    pass
            if 'first_join_at' not in ma:
                ma['first_join_at'] = now_iso
            ma['last_active_at'] = now_iso
            ma['msg_count'] = ma.get('msg_count', 0) + 1
            self._member_activity_cache[uid] = ma
            # 熱度矩陣
            now = datetime.utcnow()
            key = f"{now.weekday()}:{now.hour}"
            self._message_heatmap[key] = self._message_heatmap.get(key, 0) + 1
        except Exception:
            pass

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        try:
            uid = str(member.id)
            ja = getattr(member, 'joined_at', datetime.utcnow())
            self._member_activity_cache.setdefault(uid, {})['first_join_at'] = ja.replace(tzinfo=None).isoformat()
        except Exception:
            pass

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        # 標記移除時間（供留存計算可選）
        try:
            uid = str(member.id)
            ma = self._member_activity_cache.setdefault(uid, {})
            ma['removed_at'] = datetime.utcnow().isoformat()
        except Exception:
            pass

    @commands.Cog.listener()
    async def on_reaction_add(self, reaction: discord.Reaction, user: discord.User):
        try:
            if user.bot: return
            uid = str(user.id)
            ma = self._member_activity_cache.setdefault(uid, {})
            ma['last_active_at'] = datetime.utcnow().isoformat()
            ma['react_count'] = ma.get('react_count', 0) + 1
        except Exception:
            pass

    @commands.Cog.listener()
    async def on_reaction_remove(self, reaction: discord.Reaction, user: discord.User):
        try:
            if user.bot: return
            uid = str(user.id)
            ma = self._member_activity_cache.setdefault(uid, {})
            ma['last_active_at'] = datetime.utcnow().isoformat()
        except Exception:
            pass

    @commands.Cog.listener()
    async def on_thread_create(self, thread: discord.Thread):
        try:
            self._recent_threads.append({
                'id': str(thread.id),
                'name': thread.name,
                'owner_id': str(getattr(thread, 'owner_id', '') or ''),
                'created_at': thread.created_at.replace(tzinfo=None).isoformat() if thread.created_at else datetime.utcnow().isoformat()
            })
            self._recent_threads = self._recent_threads[-100:]
        except Exception:
            pass

    @commands.Cog.listener()
    async def on_thread_delete(self, thread: discord.Thread):
        # 無需特別處理；保留最近建立列表即可
        pass

    @tasks.loop(seconds=30)
    async def flush_metrics(self):
        # 將暫存計數寫入 Mongo 快取
        try:
            async with self._lock:
                minute_count = self._minute_counter
                hour_count = self._hour_counter
                self._minute_counter = 0  # Reset minute, hour 不在這裡 reset 留待下個小時自然匯總
            now = datetime.utcnow()
            minute_key = now.strftime('%Y-%m-%dT%H:%M')
            hour_key = now.strftime('%Y-%m-%dT%H')
            metrics = mongo_get_cache('message_metrics') or {}
            by_minute = metrics.get('by_minute', {})
            by_hour = metrics.get('by_hour', {})
            by_minute[minute_key] = by_minute.get(minute_key, 0) + minute_count
            by_hour[hour_key] = by_hour.get(hour_key, 0) + minute_count  # minute_count contributes to current hour
            # 修剪：分鐘保留 1440 (1 天)，小時保留 168 (一週)
            if len(by_minute) > 1500:
                for k in sorted(by_minute.keys())[:-1440]:
                    by_minute.pop(k, None)
            if len(by_hour) > 200:
                for k in sorted(by_hour.keys())[:-168]:
                    by_hour.pop(k, None)
            metrics['by_minute'] = by_minute
            metrics['by_hour'] = by_hour
            metrics['updated_at'] = datetime.utcnow().isoformat()
            mongo_set_cache('message_metrics', metrics, ttl_seconds=MESSAGE_CACHE_TTL)
            # Flush retention/member activity (每次 flush 全量覆寫精簡列表)
            try:
                # 只保留必要欄位避免過大
                trimmed = {}
                for uid, meta in list(self._member_activity_cache.items()):
                    trimmed[uid] = {
                        'first_join_at': meta.get('first_join_at'),
                        'last_active_at': meta.get('last_active_at'),
                        'msg_count': meta.get('msg_count', 0),
                        'react_count': meta.get('react_count', 0),
                        'removed_at': meta.get('removed_at')
                    }
                mongo_set_cache('member_activity_metrics', {
                    'updated_at': datetime.utcnow().isoformat(),
                    'members': trimmed
                }, ttl_seconds=7*24*3600)
            except Exception:
                pass
            # Flush heatmap
            try:
                mongo_set_cache('message_heatmap', {
                    'updated_at': datetime.utcnow().isoformat(),
                    'buckets': self._message_heatmap
                }, ttl_seconds=24*3600)
            except Exception:
                pass
            # Flush recent threads
            try:
                mongo_set_cache('recent_threads', self._recent_threads, ttl_seconds=24*3600)
            except Exception:
                pass
            # 即時彙總 & 上傳 (Mongo + R2)
            try:
                realtime = self._build_realtime_package(now)
                # 1) Mongo 分散快取 (細分方便不同 API 直接取用 / 或前端直接讀 Mongo)
                mongo_set_cache('insights_guild_summary', realtime.get('guild_summary'), ttl_seconds=300)
                mongo_set_cache('insights_retention', realtime.get('retention'), ttl_seconds=300)
                mongo_set_cache('insights_heatmap', realtime.get('heatmap'), ttl_seconds=300)
                mongo_set_cache('insights_announcements', realtime.get('announcements'), ttl_seconds=300)
                mongo_set_cache('insights_threads', realtime.get('threads'), ttl_seconds=300)
                mongo_set_cache('insights_audience', realtime.get('audience'), ttl_seconds=300)
                mongo_set_cache('insights_full_bundle', realtime, ttl_seconds=300)
                # 2) R2 上傳 (若啟用) - 單一打包與拆分檔案皆上傳，供前端直接透過 CDN/public URL 抓取
                if self._r2_enabled:
                    self._upload_r2_json(f"{R2_REALTIME_PREFIX}/summary.json", realtime.get('guild_summary'))
                    self._upload_r2_json(f"{R2_REALTIME_PREFIX}/retention.json", realtime.get('retention'))
                    self._upload_r2_json(f"{R2_REALTIME_PREFIX}/heatmap.json", realtime.get('heatmap'))
                    self._upload_r2_json(f"{R2_REALTIME_PREFIX}/announcements.json", realtime.get('announcements'))
                    self._upload_r2_json(f"{R2_REALTIME_PREFIX}/threads.json", realtime.get('threads'))
                    self._upload_r2_json(f"{R2_REALTIME_PREFIX}/audience.json", realtime.get('audience'))
                    # 全量 (方便一次載入)
                    self._upload_r2_json(f"{R2_REALTIME_PREFIX}/bundle.json", realtime)
            except Exception:
                # 保護主 flush 不被阻斷
                traceback.print_exc()
        except Exception:
            pass

    @flush_metrics.before_loop
    async def before_flush(self):
        await self.bot.wait_until_ready()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------
    def _guild_live(self):
        try:
            if not self.bot or not getattr(self.bot, 'guilds', None):
                return None
            # 若只有一個 guild 直接選取；多個可加上設定 GUILD_ID（避免 import config 交叉依賴，簡化）
            return self.bot.guilds[0]
        except Exception:
            return None

    def _calc_recent_60m(self, by_minute: dict) -> int:
        try:
            if not by_minute:
                return 0
            keys = sorted(by_minute.keys())[-60:]
            return sum(int(by_minute.get(k, 0)) for k in keys)
        except Exception:
            return 0

    def _calc_avg_hour_24h(self, by_hour: dict) -> float:
        try:
            if not by_hour:
                return 0.0
            keys = sorted(by_hour.keys())[-24:]
            if not keys:
                return 0.0
            return round(sum(int(by_hour.get(k, 0)) for k in keys)/len(keys), 2)
        except Exception:
            return 0.0

    def _build_guild_summary(self, now: datetime):
        g = self._guild_live()
        if not g:
            return {'status': 'unavailable', 'generated_at': now.isoformat()}
        try:
            voice_channels = [c for c in g.channels if str(getattr(c, 'type', '')) == 'voice']
            text_channels = [c for c in g.channels if str(getattr(c, 'type', '')) == 'text']
            roles = [r for r in g.roles if r.name != '@everyone']
            online = sum(1 for m in g.members if str(getattr(m, 'status', 'offline')) != 'offline')
            return {
                'status': 'ok',
                'guild_id': str(getattr(g, 'id', '')),
                'guild_name': g.name,
                'member_count': getattr(g, 'member_count', len(getattr(g, 'members', []) or [])),
                'online_members': online,
                'voice_channels': len(voice_channels),
                'text_channels': len(text_channels),
                'roles_count': len(roles),
                'generated_at': now.isoformat(),
                'source': 'live'
            }
        except Exception as e:
            return {'status': 'error', 'message': str(e), 'generated_at': now.isoformat()}

    def _build_retention_summary(self, now: datetime):
        members = self._member_activity_cache
        active_7d = 0
        active_30d = 0
        cohorts = {}
        for uid, meta in members.items():
            fj = meta.get('first_join_at')
            la = meta.get('last_active_at')
            try:
                cohort_key = None
                if fj:
                    fj_dt = datetime.fromisoformat(fj.replace('Z', ''))
                    iso = fj_dt.isocalendar()
                    cohort_key = f"{iso.year}-{iso.week:02d}"
                    cohorts.setdefault(cohort_key, {'new': 0, 'active_7d': 0, 'active_30d': 0})
                    cohorts[cohort_key]['new'] += 1
                if la:
                    la_dt = datetime.fromisoformat(la.replace('Z', ''))
                    delta_days = (now - la_dt).days
                    if delta_days <= 7:
                        active_7d += 1
                        if cohort_key:
                            cohorts.setdefault(cohort_key, {'new': 0, 'active_7d': 0, 'active_30d': 0})['active_7d'] += 1
                    if delta_days <= 30:
                        active_30d += 1
                        if cohort_key:
                            cohorts.setdefault(cohort_key, {'new': 0, 'active_7d': 0, 'active_30d': 0})['active_30d'] += 1
            except Exception:
                continue
        cohort_list = []
        for k in sorted(cohorts.keys()):
            v = cohorts[k]
            r7 = round(v['active_7d']/v['new']*100, 2) if v['new'] else 0
            r30 = round(v['active_30d']/v['new']*100, 2) if v['new'] else 0
            cohort_list.append({'cohort': k, 'new_users': v['new'], 'retention7_pct': r7, 'retention30_pct': r30})
        return {
            'generated_at': now.isoformat(),
            'active_7d': active_7d,
            'active_30d': active_30d,
            'cohorts': cohort_list
        }

    def _build_audience_summary(self, now: datetime):
        buckets = {'7天內': 0, '8-30天': 0, '31-90天': 0, '90天以上': 0}
        for meta in self._member_activity_cache.values():
            fj = meta.get('first_join_at')
            if not fj:
                continue
            try:
                fj_dt = datetime.fromisoformat(fj.replace('Z',''))
                days = (now - fj_dt).days
                if days <= 7:
                    buckets['7天內'] += 1
                elif days <= 30:
                    buckets['8-30天'] += 1
                elif days <= 90:
                    buckets['31-90天'] += 1
                else:
                    buckets['90天以上'] += 1
            except Exception:
                continue
        labels = list(buckets.keys())
        data = [buckets[k] for k in labels]
        return {'generated_at': now.isoformat(), 'labels': labels, 'data': data, 'total': sum(data)}

    def _build_announcements_summary(self, now: datetime):
        events = mongo_get_cache('announcement_events') or []
        if not isinstance(events, list):
            events = []
        # 最近 24h
        cutoff = now - timedelta(hours=24)
        recent = []
        for ev in events:
            try:
                ts = ev.get('created_at')
                if not ts:
                    continue
                cdt = datetime.fromisoformat(ts.replace('Z', ''))
                if cdt >= cutoff:
                    recent.append(ev)
            except Exception:
                continue
        count_24h = len(recent)
        avg_len = round(sum(ev.get('content_length', 0) for ev in recent)/count_24h, 2) if count_24h else 0
        # top channels
        ch_counter = {}
        for ev in recent:
            cid = ev.get('channel_id')
            if not cid:
                continue
            row = ch_counter.setdefault(cid, {'channel_id': cid, 'channel_name': ev.get('channel_name'), 'count': 0})
            row['count'] += 1
        top_channels = sorted(ch_counter.values(), key=lambda x: x['count'], reverse=True)[:5]
        recent_table = sorted(recent, key=lambda x: x.get('created_at'), reverse=True)[:10]
        return {
            'generated_at': now.isoformat(),
            'events_24h': count_24h,
            'avg_len_24h': avg_len,
            'top_channels_24h': top_channels,
            'recent_events': recent_table
        }

    def _build_heatmap_summary(self, now: datetime):
        return {
            'generated_at': now.isoformat(),
            'matrix': self._message_heatmap
        }

    def _build_threads_summary(self, now: datetime):
        return {
            'generated_at': now.isoformat(),
            'recent_threads': self._recent_threads[-50:]
        }

    def _build_realtime_package(self, now: datetime):
        metrics = mongo_get_cache('message_metrics') or {}
        by_minute = metrics.get('by_minute', {}) if isinstance(metrics, dict) else {}
        by_hour = metrics.get('by_hour', {}) if isinstance(metrics, dict) else {}
        recent_60 = self._calc_recent_60m(by_minute)
        avg_hour_24h = self._calc_avg_hour_24h(by_hour)
        guild_summary = self._build_guild_summary(now)
        retention = self._build_retention_summary(now)
        announcements = self._build_announcements_summary(now)
        heatmap = self._build_heatmap_summary(now)
        threads = self._build_threads_summary(now)
        audience = self._build_audience_summary(now)
        # 合併
        bundle = {
            'generated_at': now.isoformat(),
            'guild_summary': guild_summary,
            'retention': retention,
            'announcements': announcements,
            'heatmap': heatmap,
            'threads': threads,
            'audience': audience,
            'message_metrics_meta': {
                'recent_60m': recent_60,
                'avg_per_hour_24h': avg_hour_24h,
                'minute_points': len(by_minute),
                'hour_points': len(by_hour)
            }
        }
        # 供前端重建每小時熱度圖（過去 24 小時）所需的原始資料（注意：規模不大，直接附帶完整 by_hour/by_minute）
        try:
            bundle['message_metrics_meta_raw'] = {
                'by_hour': by_hour,
                'by_minute': by_minute
            }
        except Exception:
            pass
        return bundle

    def _upload_r2_json(self, key: str, obj):
        try:
            payload = json.dumps(obj or {}, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
            upload_bytes(key, payload, content_type='application/json')
        except Exception:
            # 不拋出以免中斷 flush；記錄於 traceback 由外層決定是否列印
            raise

async def setup(bot: commands.Bot):
    cog = MetricsCog(bot)
    await bot.add_cog(cog)
