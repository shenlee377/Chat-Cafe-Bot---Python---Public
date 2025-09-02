from flask import Blueprint, render_template, jsonify, request
from datetime import datetime, timedelta
import os, json, math, threading, traceback

try:
	from web.db_mongo import get_cache as mongo_get_cache, set_cache as mongo_set_cache
except Exception:  # fallback
	def mongo_get_cache(*a, **k): return None  # type: ignore
	def mongo_set_cache(*a, **k): return None  # type: ignore

# Optional Cloudflare R2 upload helpers
try:
	from Userfile.cloudflare.storage_cloudflare import upload_bytes, R2_ENDPOINT, R2_BUCKET  # type: ignore
except Exception:  # pragma: no cover
	def upload_bytes(*a, **k): return False  # type: ignore
	R2_ENDPOINT = None  # type: ignore
	R2_BUCKET = None  # type: ignore

# 公開伺服器洞察：此藍圖不需登入即可瀏覽
from shared_config import bot, is_bot_ready, get_bot
from config import Config

bp = Blueprint('server_insight', __name__, url_prefix='/server-insight')

HISTORY_PATH = os.path.join('Userfile', 'dashboard_stats.json')  # legacy (deprecated)

_DAILY_STATS_CACHE_KEY = 'dashboard_daily_stats'  # value shape: { 'dates': { 'YYYY-MM-DD': {user_count, voice_rooms, captured_at} } }
_daily_stats_lock = threading.Lock()

def _load_history():
	"""Backward compatibility: prefer Mongo cached daily stats; fallback to legacy file if exists."""
	data = mongo_get_cache(_DAILY_STATS_CACHE_KEY) or {}
	if isinstance(data, dict) and data.get('dates'):
		return data['dates']
	# legacy file fallback
	try:
		if os.path.exists(HISTORY_PATH):
			with open(HISTORY_PATH, 'r', encoding='utf-8') as f:
				file_data = json.load(f)
				if isinstance(file_data, dict):
					return file_data.get('dates', {})
	except Exception:
		pass
	return {}

def _save_history(dates: dict):
	"""Persist daily stats into Mongo cache (and keep a trimmed in-memory structure)."""
	try:
		mongo_set_cache(_DAILY_STATS_CACHE_KEY, {'dates': dates}, ttl_seconds=90*24*3600)
	except Exception:
		pass

def _ensure_today_stat():
	"""Ensure today's daily stat exists (store member_count & voice_rooms).
	- Prefer live guild snapshot when available.
	- Fallback to cached summaries (insights_guild_summary or guild_info_cache) when bot isn't live.
	- Triggered lazily by /api/growth.
	- Upload single-day JSON to R2 if configured.
	"""
	with _daily_stats_lock:
		dates = _load_history()
		today = datetime.utcnow().strftime('%Y-%m-%d')
		if today in dates and dates[today].get('user_count') is not None:
			return  # already have meaningful data
		# 1) Try live guild
		g = _guild()
		entry = None
		if g:
			try:
				voice_channels = [c for c in g.channels if str(c.type) == 'voice']
				entry = {
					'user_count': getattr(g, 'member_count', len(getattr(g, 'members', []) or [])) or 0,
					'voice_rooms': len(voice_channels),
					'captured_at': datetime.utcnow().isoformat()
				}
			except Exception:
				entry = None
		# 2) Fallback to cached summary (from metrics cog)
		if entry is None:
			try:
				cache_sum = mongo_get_cache('insights_guild_summary') or {}
				if isinstance(cache_sum, dict) and (cache_sum.get('member_count') is not None):
					entry = {
						'user_count': int(cache_sum.get('member_count') or 0),
						'voice_rooms': int(cache_sum.get('voice_channels') or 0),
						'captured_at': datetime.utcnow().isoformat(),
					}
			except Exception:
				entry = None
		# 3) Fallback to guild_info_cache snapshot (shared_config on_ready)
		if entry is None:
			try:
				info_cache = mongo_get_cache('guild_info_cache') or {}
				if isinstance(info_cache, dict) and info_cache:
					gid_pref = str(getattr(Config, 'GUILD_ID', '') or '')
					ginfo = info_cache.get(gid_pref) if gid_pref and gid_pref in info_cache else next(iter(info_cache.values()))
					if isinstance(ginfo, dict):
						entry = {
							'user_count': int(ginfo.get('member_count') or 0),
							'voice_rooms': int(ginfo.get('voice_channel_count') or 0),
							'captured_at': datetime.utcnow().isoformat(),
						}
			except Exception:
				entry = None
		if entry is None:
			return  # nothing to record today
		dates[today] = entry
		# trim keep last 120 days
		if len(dates) > 130:
			for k in sorted(dates.keys())[:-120]:
				del dates[k]
		_save_history(dates)
		# Optional R2 archival (one file per day) - best effort
		if R2_ENDPOINT and R2_BUCKET:
			try:
				payload = json.dumps(entry, ensure_ascii=False).encode('utf-8')
				key = f"insights/daily/{today}.json"
				upload_bytes(key, payload, content_type='application/json')
			except Exception:
				pass

def _date_range(days: int):
	"""Generate a list of UTC date keys YYYY-MM-DD for the past N days (inclusive)."""
	out = []
	now = datetime.utcnow()
	for i in range(days - 1, -1, -1):
		out.append((now - timedelta(days=i)).strftime('%Y-%m-%d'))
	return out

def _guild():
	"""嘗試取得即時 guild；若 Bot 尚未 ready 但已載入 guilds 仍回傳第一個。
	避免 is_bot_ready() 嚴格阻擋造成前端無資料。"""
	b = bot if bot else get_bot()
	if not b or not getattr(b, 'guilds', None):
		return None
	try:
		gid = int(getattr(Config, 'GUILD_ID', 0))
		if gid:
			g = b.get_guild(gid)
			if g:
				return g
		return b.guilds[0]
	except Exception:
		try:
			return b.guilds[0] if b.guilds else None
		except Exception:
			return None

def _latest_snapshot():
	"""從 guild_snapshots 或 guild_info_cache 取得最新可用快照，供 Bot 離線時回退。"""
	snap = None
	try:
		snaps = mongo_get_cache('guild_snapshots') or []
		if isinstance(snaps, list) and snaps:
			gid_pref = str(getattr(Config, 'GUILD_ID', '') or '')
			# 先找指定 guild，再取最後一筆
			if gid_pref:
				filtered = [s for s in snaps if str(s.get('guild_id')) == gid_pref]
				if filtered:
					snap = filtered[-1]
			if not snap:
				snap = snaps[-1]
	except Exception:
		pass
	if snap:
		return {'type': 'snapshot', 'data': snap}
	# 次要來源 guild_info_cache (較少欄位)
	try:
		info_cache = mongo_get_cache('guild_info_cache') or {}
		if isinstance(info_cache, dict) and info_cache:
			gid_pref = str(getattr(Config, 'GUILD_ID', '') or '')
			if gid_pref and gid_pref in info_cache:
				g = info_cache[gid_pref]
			else:
				# 任取一個
				g = next(iter(info_cache.values()))
			snap_like = {
				'guild_id': g.get('id'),
				'timestamp': g.get('updated_at') or g.get('created_at'),
				'member_count': g.get('member_count'),
				'online_members': None,
				'bot_count': None,
				'human_count': None,
				'voice_channels': g.get('voice_channel_count'),
				'text_channels': g.get('text_channel_count'),
				'roles': g.get('role_count')
			}
			return {'type': 'guild_info_cache', 'data': snap_like}
	except Exception:
		pass
	return None

@bp.route('/')
def insight_index():
	return render_template('server_insight/server_index.html')

@bp.route('/audience')
def insight_audience():
	return render_template('server_insight/Discord_masses.html')

@bp.route('/engagement')
def insight_engagement():
	return render_template('server_insight/Discord_engagement.html')

@bp.route('/announcements')
def insight_announcements():
	return render_template('server_insight/Discord_announcement.html')

@bp.route('/api/summary')
def api_summary():
	cache = mongo_get_cache('insights_guild_summary') or None
	if isinstance(cache, dict) and cache.get('status'):
		return jsonify(cache)
	g = _guild()
	if not g:
		fallback = _latest_snapshot()
		if fallback:
			d = fallback['data']
			return jsonify({
				'status': 'stale',
				'guild_name': None,
				'member_count': d.get('member_count'),
				'online_members': d.get('online_members'),
				'voice_channels': d.get('voice_channels'),
				'text_channels': d.get('text_channels'),
				'roles_count': d.get('roles'),
				'retrieved_at': d.get('timestamp'),
				'source': fallback['type'],
				'message': '使用快照資料（Bot 未就緒 & 無 realtime cache）'
			}), 200
		return jsonify({'status': 'unavailable', 'message': '無 realtime cache 且 Bot 未就緒'}), 200
	try:
		voice_channels = [c for c in g.channels if str(c.type) == 'voice']
		text_channels = [c for c in g.channels if str(c.type) == 'text']
		roles = [r for r in g.roles if r.name != '@everyone']
		online = sum(1 for m in g.members if str(getattr(m, 'status', 'offline')) != 'offline')
		return jsonify({
			'status': 'ok',
			'guild_name': g.name,
			'member_count': getattr(g, 'member_count', len(g.members)),
			'online_members': online,
			'voice_channels': len(voice_channels),
			'text_channels': len(text_channels),
			'roles_count': len(roles),
			'retrieved_at': datetime.utcnow().isoformat(),
			'source': 'live-fallback'
		})
	except Exception as e:
		return jsonify({'status': 'error', 'message': str(e)})

@bp.route('/api/growth')
def api_growth():
	days = max(7, min(60, int(request.args.get('days', 30))))
	# 確保今天統計（延遲生成）
	_ensure_today_stat()
	history = _load_history()  # dates -> {user_count, voice_rooms}
	labels = []
	member_series = []
	voice_series = []
	missing = False
	for d in _date_range(days):
		snap = history.get(d)
		if not snap:
			missing = True
			labels.append(d[5:])
			member_series.append(0)
			voice_series.append(0)
		else:
			labels.append(d[5:])
			member_series.append(snap.get('user_count', 0))
			voice_series.append(snap.get('voice_rooms', 0))
	# 資料稀疏處理：前值遞延 + 訊息量聚合回退
	nonzero = [v for v in member_series if v and v > 0]
	if not member_series or len(nonzero) <= max(1, days // 10):
		# 前值遞延
		last_seen = 0
		filled = []
		for v in member_series:
			if v and v > 0:
				last_seen = v
			filled.append(last_seen)
		if all(v == 0 for v in filled):
			try:
				metrics = mongo_get_cache('message_metrics') or {}
				by_hour = metrics.get('by_hour', {}) if isinstance(metrics, dict) else {}
				from datetime import datetime as _dt
				cutoff = _dt.utcnow() - timedelta(hours=24 * days)
				accum_per_day = {}
				for k, v in by_hour.items():
					try:
						kt = _dt.strptime(k, '%Y-%m-%dT%H')
					except Exception:
						continue
					if kt < cutoff:
						continue
					day_key = kt.strftime('%Y-%m-%d')
					accum_per_day[day_key] = accum_per_day.get(day_key, 0) + int(v or 0)
				if accum_per_day:
					labels = []
					member_series = []
					voice_series = []
					for d in _date_range(days):
						labels.append(d[5:])
						member_series.append(accum_per_day.get(d, 0))
						voice_series.append(0)
					missing = True
				else:
					member_series = filled
					missing = True
			except Exception:
				member_series = filled
				missing = True
		else:
			member_series = filled
			missing = True
	# 語音房: 若全為 0，嘗試以已知最後值遞延
	if voice_series and all(v == 0 for v in voice_series):
		last_v = 0
		new_voice = []
		for v in voice_series:
			if v and v > 0:
				last_v = v
			new_voice.append(last_v)
		voice_series = new_voice
		missing = True

	growth_pct = 0.0
	if len(member_series) >= 2 and member_series[0] > 0:
		growth_pct = round((member_series[-1] - member_series[0]) / max(member_series[0], 1) * 100, 2)
	return jsonify({
		'status': 'ok',
		'labels': labels,
		'members': member_series,
		'voice_rooms': voice_series,
		'member_growth_percent': growth_pct,
		'fallback': missing
	})

@bp.route('/api/audience')
def api_audience():
	cache = mongo_get_cache('insights_audience') or {}
	# 若已有即時快取，直接回傳（保留既有資料欄位）
	if isinstance(cache, dict) and cache.get('generated_at'):
		payload = {'status': 'ok', **cache}
		# 確保必要欄位存在（labels/data/total）
		if 'labels' not in payload or 'data' not in payload:
			payload.setdefault('labels', [])
			payload.setdefault('data', [])
			payload.setdefault('total', 0)
		return jsonify(payload)

	# fallback：即時計算（Bot 在線即可計算較完整指標）
	g = _guild()
	if not g:
		return jsonify({'status': 'unavailable'})

	now = datetime.utcnow()
	# 1) 依加入時間分桶
	join_buckets = {'7天內': 0, '8-30天': 0, '31-90天': 0, '90天以上': 0}
	# 2) 在線狀態分佈
	presence = {'online': 0, 'idle': 0, 'dnd': 0, 'offline': 0}
	# 3) 組成（機器人/人類）
	composition = {'bots': 0, 'humans': 0}

	try:
		members = list(getattr(g, 'members', []) or [])
	except Exception:
		members = []

	for m in members:
		# 加入時間
		try:
			ja = getattr(m, 'joined_at', None)
			if ja:
				d = (now - ja.replace(tzinfo=None)).days
				if d <= 7:
					join_buckets['7天內'] += 1
				elif d <= 30:
					join_buckets['8-30天'] += 1
				elif d <= 90:
					join_buckets['31-90天'] += 1
				else:
					join_buckets['90天以上'] += 1
		except Exception:
			pass

		# 在線狀態
		try:
			st = str(getattr(m, 'status', 'offline')).lower()
			if st in presence:
				presence[st] += 1
			else:
				presence['offline'] += 1
		except Exception:
			presence['offline'] += 1

		# 機器人/人類
		try:
			if getattr(m, 'bot', False):
				composition['bots'] += 1
			else:
				composition['humans'] += 1
		except Exception:
			composition['humans'] += 1

	labels = list(join_buckets.keys())
	data = [join_buckets[k] for k in labels]
	total = sum(data)

	# 4) 熱門角色 Top-N（依附屬成員數排序，排除 @everyone）
	roles_top = []
	try:
		roles = [r for r in getattr(g, 'roles', []) if getattr(r, 'name', '') != '@everyone']
		# 有些版本的 discord.py role.members 可用；若不可用則以 0 計
		scored = []
		for r in roles:
			try:
				cnt = len(getattr(r, 'members', []) or [])
			except Exception:
				cnt = 0
			scored.append({'name': getattr(r, 'name', '未知角色'), 'count': int(cnt), 'color': getattr(getattr(r, 'color', None), 'value', None)})
		scored.sort(key=lambda x: x['count'], reverse=True)
		roles_top = scored[:6]
	except Exception:
		roles_top = []

	return jsonify({
		'status': 'ok',
		'labels': labels,
		'data': data,
		'total': total,
		'source': 'live-fallback',
		'generated_at': now.isoformat(),
		'presence': presence,
		'composition': composition,
		'roles_top': roles_top,
	})

@bp.route('/api/engagement')
def api_engagement():
	bundle = mongo_get_cache('insights_full_bundle') or {}
	if isinstance(bundle, dict) and bundle.get('guild_summary'):
		gs = bundle['guild_summary'] or {}
		meta = bundle.get('message_metrics_meta', {})
		member_count = gs.get('member_count') or 0
		online = gs.get('online_members') or 0
		return jsonify({
			'status': gs.get('status', 'ok'),
			'online_ratio': round(online / max(member_count, 1) * 100, 2) if member_count else 0,
			'voice_participants': gs.get('voice_channels'),
			'online_members': online,
			'member_count': member_count,
			'messages_last_60m': meta.get('recent_60m', 0),
			'avg_per_hour_24h': meta.get('avg_per_hour_24h', 0),
			'generated_at': bundle.get('generated_at')
		})
	return jsonify({'status': 'unavailable', 'message': 'no realtime engagement cache'})

@bp.route('/api/announcements')
def api_announcements():
	summary = mongo_get_cache('insights_announcements') or {}
	if isinstance(summary, dict) and summary.get('generated_at'):
		# 補齊前端所需欄位與合理預設
		payload = {'status': 'ok', **summary}
		try:
			# 1) 公告頻道數：優先使用 guild 的 news channel 計數，否則以最近 24h 出現的不同頻道數為準
			ann_count = None
			g = _guild()
			if g:
				try:
					news_channels = [c for c in getattr(g, 'channels', []) if str(getattr(c, 'type', '')) == 'news']
					ann_count = len(news_channels)
				except Exception:
					ann_count = None
			if ann_count is None:
				top_list = payload.get('top_channels_24h') or []
				if isinstance(top_list, list) and top_list:
					ann_count = len({str(it.get('channel_id')) for it in top_list})
				else:
					recent = payload.get('recent_events') or []
					ann_count = len({str(it.get('channel_id')) for it in (recent if isinstance(recent, list) else [])})
			payload['announcement_channels'] = int(ann_count or 0)

			# 2) 平均字數欄位別名（與現有命名對齊）
			if 'avg_content_length_24h' not in payload:
				payload['avg_content_length_24h'] = payload.get('avg_len_24h', 0)

			# 3) 簡易活動分數：事件數 + 總反應數
			events_24h = int(payload.get('events_24h', 0) or 0)
			recent = payload.get('recent_events') or []
			total_reacts = 0
			if isinstance(recent, list):
				try:
					total_reacts = sum(int(ev.get('reactions', 0) or 0) for ev in recent)
				except Exception:
					total_reacts = 0
			payload['estimated_activity_score'] = int(events_24h + total_reacts)

			# 4) 保障結構存在
			if 'recent_events' not in payload or not isinstance(payload.get('recent_events'), list):
				payload['recent_events'] = []
			if 'top_channels_24h' not in payload or not isinstance(payload.get('top_channels_24h'), list):
				payload['top_channels_24h'] = []
		except Exception:
			# 若補齊流程出錯，仍回傳原始摘要
			payload = {'status': 'ok', **summary}
		return jsonify(payload)
	return jsonify({'status': 'unavailable', 'message': 'no announcement cache'})

# === 新增：Retention API ===
@bp.route('/api/retention')
def api_retention():
	cache = mongo_get_cache('insights_retention') or {}
	if isinstance(cache, dict) and cache.get('generated_at'):
		return jsonify({'status': 'ok', **cache})
	return jsonify({'status': 'unavailable', 'message': 'no retention cache'})

# === 新增：活動熱度 Heatmap API ===
@bp.route('/api/heatmap')
def api_heatmap():
	"""Return 7x24 heatmap matrix.

	Rules:
	- If cached insights_heatmap exists, use it. An empty dict is treated as valid (render zeros).
	- If cache is missing or empty, fallback to aggregate from message_metrics.by_hour for the last 7 days.
	"""
	cache = mongo_get_cache('insights_heatmap') or {}
	matrix = None
	generated = None
	if isinstance(cache, dict):
		generated = cache.get('generated_at')
		# Accept empty dict/list as a valid matrix input; don't require truthy value
		raw = cache.get('matrix') if 'matrix' in cache else None
		if isinstance(raw, list):
			# Already a 7x24 list
			matrix = raw
		elif isinstance(raw, dict):
			# Convert bucket dict like "weekday:hour" -> count into 7x24 list
			mtx = [[0 for _ in range(24)] for _ in range(7)]
			for key, val in raw.items():
				try:
					wd, hr = key.split(':')
					wd_i = int(wd); hr_i = int(hr)
					if 0 <= wd_i < 7 and 0 <= hr_i < 24:
						mtx[wd_i][hr_i] = int(val or 0)
				except Exception:
					continue
			matrix = mtx

	# Fallback: build from message_metrics.by_hour (recent 7 days)
	if matrix is None:
		try:
			metrics = mongo_get_cache('message_metrics') or {}
			by_hour = metrics.get('by_hour', {}) if isinstance(metrics, dict) else {}
			now = datetime.utcnow()
			cutoff = now - timedelta(days=7)
			mtx = [[0 for _ in range(24)] for _ in range(7)]
			for k, v in by_hour.items():
				try:
					ts = datetime.strptime(k, '%Y-%m-%dT%H')
					if ts >= cutoff:
						wd = ts.weekday()
						hr = ts.hour
						mtx[wd][hr] += int(v or 0)
				except Exception:
					continue
			matrix = mtx
			if not generated and isinstance(metrics, dict):
				generated = metrics.get('updated_at')
		except Exception:
			matrix = None

	if matrix is not None:
		return jsonify({'status': 'ok', 'matrix': matrix, 'generated_at': generated}), 200
	return jsonify({'status': 'unavailable', 'message': 'no heatmap data'}), 200

# === 新增：Guild Snapshots API (每日/定期快照) ===
@bp.route('/api/snapshots')
def api_snapshots():
	snaps = mongo_get_cache('guild_snapshots') or []
	if not isinstance(snaps, list):
		snaps = []
	# 最新 30
	snaps = snaps[-30:]
	return jsonify({'status':'ok','snapshots':snaps})

@bp.route('/api/realtime')
def api_realtime():
	bundle = mongo_get_cache('insights_full_bundle') or {}
	if isinstance(bundle, dict) and bundle.get('generated_at'):
		return jsonify({'status': 'ok', **bundle})
	return jsonify({'status': 'unavailable', 'message': 'no realtime bundle cache'})

