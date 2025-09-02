"""統一的 bot 日誌讀寫工具：支援 Mongo 儲存與 Cloudflare R2 歸檔。

環境變數：
  BOT_LOG_STORE_MONGO=1         啟用 Mongo 行級儲存 (collection: bot_logs)
  BOT_LOG_RETENTION_DAYS=7      Mongo 保留天數 (預設 7)
  BOT_LOG_ARCHIVE_R2=1          啟用 R2 歸檔 (需要 R2_* 環境變數)
  BOT_LOG_R2_FLUSH_LINES=500    累積多少行觸發一次 R2 歸檔 (預設 500)
  BOT_LOG_R2_FLUSH_SECONDS=60   最長多久強制 flush 一次 (預設 60sec)

介面：
  init_log_backends()  -> 建立（延遲）用於 bot 啟動時
  persist_log_line(level, message, raw) -> 寫入 Mongo / R2 buffer
  read_recent_logs(limit) -> 讀取最近 N 行（Mongo 優先）
  stream_incremental(position) -> 取得增量（僅 Mongo 模式模擬 position）
  export_all_text(limit) -> 產生供下載的純文字

說明：
  - R2 採用 chunk 方式：logs/bot/YYYY-MM-DD/HHMMSS_<uuid>.log
  - 讀取端目前僅實作 Mongo 讀；若僅啟用 R2 而未啟用 Mongo，仍回退舊的檔案方式。
"""
from __future__ import annotations
import os, time, threading, uuid, io
from datetime import datetime, timedelta
from typing import List, Tuple, Optional, Dict

_MONGO_ENABLED = os.getenv('BOT_LOG_STORE_MONGO', '0') == '1'
_R2_ENABLED = os.getenv('BOT_LOG_ARCHIVE_R2', '0') == '1'
_RETENTION_DAYS = int(os.getenv('BOT_LOG_RETENTION_DAYS', '7') or '7')
_R2_FLUSH_LINES = int(os.getenv('BOT_LOG_R2_FLUSH_LINES', '500') or '500')
_R2_FLUSH_SECONDS = int(os.getenv('BOT_LOG_R2_FLUSH_SECONDS', '60') or '60')

__all__ = [
    'init_log_backends','persist_log_line','read_recent_logs',
    'stream_incremental','export_all_text','is_mongo_enabled'
]

_db = None
_col = None
_r2_buffer: List[str] = []
_r2_last_flush = 0.0
_r2_lock = threading.Lock()
_position_counter = 0  # 模擬增量 position (Mongo)

# 為避免循環匯入，延遲載入 mongo 與 R2

def _get_mongo_col():
    global _db, _col
    if not _MONGO_ENABLED:
        return None
    if _col is None:
        try:
            from Userfile.mongodb.db_mongo import get_note_db
            _db = get_note_db()
            _col = _db['bot_logs']
            # 索引：時間 + 過期 (TTL 使用 background 清理邏輯)
            try:
                _col.create_index('ts')
                # 不用 TTL index（因 ts 為字串），改由清理任務
            except Exception:
                pass
        except Exception:
            return None
    return _col

def is_mongo_enabled() -> bool:
    return _MONGO_ENABLED

def _cleanup_old():
    if not _MONGO_ENABLED:
        return
    col = _get_mongo_col()
    if not col:
        return
    if _RETENTION_DAYS <= 0:
        return
    cutoff = datetime.utcnow() - timedelta(days=_RETENTION_DAYS)
    cutoff_iso = cutoff.isoformat()
    try:
        col.delete_many({'ts': {'$lt': cutoff_iso}})
    except Exception:
        pass

_last_cleanup = 0.0
_CLEANUP_INTERVAL = 3600  # 1 小時

# =============== R2 歸檔 ===============

def _flush_r2(force: bool = False):
    global _r2_buffer, _r2_last_flush
    if not _R2_ENABLED:
        return
    now = time.time()
    if (not force) and len(_r2_buffer) < _R2_FLUSH_LINES and (now - _r2_last_flush) < _R2_FLUSH_SECONDS:
        return
    if not _r2_buffer:
        return
    lines = _r2_buffer
    _r2_buffer = []
    _r2_last_flush = now
    try:
        from Userfile.cloudflare.storage_cloudflare import upload_bytes
        date_folder = datetime.utcnow().strftime('%Y-%m-%d')
        ts = datetime.utcnow().strftime('%H%M%S')
        key = f'logs/bot/{date_folder}/{ts}_{uuid.uuid4().hex}.log'
        content = ''.join(lines).encode('utf-8', errors='ignore')
        upload_bytes(key, content, content_type='text/plain')
    except Exception:
        # 失敗忽略，避免影響主流程
        pass

# 定期背景 flush 定時器（若有 R2）
_r2_timer_started = False

def _ensure_r2_timer():
    global _r2_timer_started
    if _r2_timer_started or not _R2_ENABLED:
        return
    _r2_timer_started = True
    def _loop():
        while True:
            try:
                _flush_r2(force=True)
            except Exception:
                pass
            time.sleep(max(5, min(_R2_FLUSH_SECONDS, 30)))
    t = threading.Thread(target=_loop, daemon=True)
    t.start()

# =============== 公開 API ===============

def init_log_backends():
    # 觸發初始化（延遲）
    if _MONGO_ENABLED:
        _get_mongo_col()
    if _R2_ENABLED:
        _ensure_r2_timer()


def persist_log_line(level: str, message: str, raw: str):
    global _position_counter
    ts_iso = datetime.utcnow().isoformat()
    if _MONGO_ENABLED:
        col = _get_mongo_col()
        if col:
            try:
                doc = {'ts': ts_iso, 'level': level, 'message': message, 'raw': raw, 'pos': _position_counter}
                col.insert_one(doc)
                _position_counter += 1
            except Exception:
                pass
    if _R2_ENABLED:
        with _r2_lock:
            _r2_buffer.append(raw if raw.endswith('\n') else raw + '\n')
            _flush_r2()
    # 週期性清理
    global _last_cleanup
    now = time.time()
    if now - _last_cleanup > _CLEANUP_INTERVAL:
        _last_cleanup = now
        _cleanup_old()


def read_recent_logs(limit: int = 300) -> List[str]:
    if _MONGO_ENABLED:
        col = _get_mongo_col()
        if col:
            try:
                cursor = col.find({}, projection={'_id': 0, 'raw': 1}).sort('pos', -1).limit(limit)
                lines = [d['raw'] for d in cursor]
                return list(reversed(lines))
            except Exception:
                pass
    # 回退：讀本地檔案
    log_path = os.path.join(os.path.dirname(__file__), 'Userfile', 'bot.log')
    if os.path.exists(log_path):
        try:
            with open(log_path, 'r', encoding='utf-8', errors='replace') as f:
                lines = f.readlines()
                return lines[-limit:]
        except Exception:
            return []
    return []


def stream_incremental(position: int, chunk: int = 2000) -> Dict[str, object]:
    """模擬增量讀取：Mongo 模式使用 pos；檔案模式回退檔案 seek 長度。"""
    if _MONGO_ENABLED:
        col = _get_mongo_col()
        if col:
            try:
                q = {'pos': {'$gte': position}}
                cursor = col.find(q, projection={'_id':0,'raw':1,'pos':1}).sort('pos', 1).limit(chunk)
                rows = list(cursor)
                if not rows:
                    return {'content': '', 'position': position}
                new_pos = rows[-1]['pos'] + 1
                content = ''.join(r['raw'] for r in rows)
                return {'content': content, 'position': new_pos}
            except Exception:
                return {'content': '', 'position': position}
    # 檔案回退： position 為位元組 offset
    log_path = os.path.join(os.path.dirname(__file__), 'Userfile', 'bot.log')
    if not os.path.exists(log_path):
        return {'content': '', 'position': 0}
    try:
        with open(log_path, 'rb') as f:
            f.seek(0, os.SEEK_END); end = f.tell()
            if position > end:
                position = 0
            f.seek(position)
            data = f.read(chunk).decode('utf-8', errors='ignore')
            return {'content': data, 'position': position + len(data.encode('utf-8'))}
    except Exception:
        return {'content': '', 'position': position}


def export_all_text(limit: int = 10_000) -> str:
    lines = read_recent_logs(limit)
    return ''.join(lines)
