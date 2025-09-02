# Moved from web.db_mongo to Userfile.mongodb.db_mongo
# Original content preserved below.
import os
from datetime import datetime, timedelta
from pymongo import MongoClient, ASCENDING, DESCENDING, ReturnDocument
from pymongo.errors import OperationFailure

_mongo_client = None
_db_cache = None

MONGO_URI_ENV = 'MONGO_URL'
ALT_MONGO_URI_ENVS = ['MONGODB_URI', 'MONGODB_URL', 'MONGO_URI']
DB_NAME_ENV = 'NOTE_DB_NAME'
DEFAULT_DB_NAME = 'chatcafe'


def get_mongo_client():
    global _mongo_client
    if _mongo_client is None:
        uri = os.getenv(MONGO_URI_ENV)
        used_fallback = None
        if not uri:
            for alt in ALT_MONGO_URI_ENVS:
                if os.getenv(alt):
                    uri = os.getenv(alt)
                    used_fallback = alt
                    break
        if not uri:
            raise RuntimeError('Environment variable MONGO_URL not set (also tried: ' + ', '.join(ALT_MONGO_URI_ENVS) + ')')
        if uri.rstrip('/').count('/') == 2 and '@' in uri:
            uri = uri.rstrip('/') + '/' + DEFAULT_DB_NAME
        _mongo_client = MongoClient(uri, serverSelectionTimeoutMS=5000)
        if used_fallback:
            print(f'[Mongo] Notice: using fallback environment variable {used_fallback}; please standardize to {MONGO_URI_ENV}.')
        try:
            _mongo_client.admin.command('ping')
        except OperationFailure as oe:
            if getattr(oe, 'code', None) == 18 and 'authSource=' not in uri:
                try:
                    sep = '&' if '?' in uri else '?'
                    retry_uri = uri + f"{sep}authSource=admin"
                    print('[Mongo] Auth failed without authSource, retrying with authSource=admin')
                    _mongo_client = MongoClient(retry_uri, serverSelectionTimeoutMS=5000)
                    _mongo_client.admin.command('ping')
                except Exception:
                    raise
            else:
                raise
    return _mongo_client


def get_note_db():
    global _db_cache
    if _db_cache is None:
        client = get_mongo_client()
        db_name = os.getenv(DB_NAME_ENV, DEFAULT_DB_NAME)
        _db_cache = client[db_name]
        ensure_indexes(_db_cache)
    return _db_cache


def ensure_indexes(db):
    try:
        notes = db['notes']
        notes.create_index([('user_id', ASCENDING), ('created_at', DESCENDING)])
        notes.create_index([('is_public', ASCENDING), ('created_at', DESCENDING)])
        notes.create_index([('title', 'text'), ('content_html', 'text'), ('content_md', 'text')])

        users = db['users']
        users.create_index('account', unique=True)
        users.create_index('discord.id', unique=True, sparse=True)
        users.create_index([('created_at', DESCENDING)])

        vr = db['voice_rooms']
        vr.create_index([('guild_id', ASCENDING), ('channel_id', ASCENDING)], unique=True)
        vr.create_index('owner_id')

        caches = db['caches']
        caches.create_index('key', unique=True)
        caches.create_index('expires_at', expireAfterSeconds=0, sparse=True)

        courses = db['courses']
        courses.create_index('course_name')
        courses.create_index('semester')
        courses.create_index('course_id_sql', unique=True, sparse=True)
        user_courses = db['user_courses']
        user_courses.create_index([('user_id', ASCENDING), ('course_id', ASCENDING)], unique=True)
        course_files = db['course_files']
        course_files.create_index('note_id_sql')
        course_files.create_index('course_id')

        payments = db['payments']
        payments.create_index([('provider', ASCENDING), ('order_no', ASCENDING)], unique=True)
        payments.create_index('user_id')
        payments.create_index([('status', ASCENDING), ('updated_at', DESCENDING)])

        vh = db['voice_history']
        vh.create_index([('guild_id', ASCENDING), ('channel_id', ASCENDING)])
        vh.create_index('user_id')

        pending = db['pending_updates']
        pending.create_index([('status', ASCENDING), ('created_at', ASCENDING)])
    except Exception as e:
        try:
            print('[Mongo] 建立索引失敗:', e)
        except Exception:
            pass


def notes_col():
    return get_note_db()['notes']

def counters_col():
    return get_note_db()['counters']

def get_next_sequence(name: str):
    doc = counters_col().find_one_and_update(
        {'_id': name}, {'$inc': {'seq': 1}}, upsert=True, return_document=ReturnDocument.AFTER
    )
    return doc.get('seq', 1)

def create_note(title: str, user_id: str, username: str, content_html: str | None = None, content_md: str | None = None, **meta):
    if not title: raise ValueError('title required')
    if not user_id: raise ValueError('user_id required')
    now = datetime.utcnow().isoformat()
    note_id_sql = get_next_sequence('notes')
    doc = {'note_id_sql': note_id_sql,'title': title,'user_id': user_id,'username': username,'content_html': content_html,'content_md': content_md,'created_at': now,'updated_at': now}
    if meta: doc.update(meta)
    notes_col().insert_one(doc)
    return doc

def update_note(note_id_sql: int, user_id: str, **updates):
    if not note_id_sql: raise ValueError('note_id_sql required')
    if not user_id: raise ValueError('user_id required')
    updates = {k: v for k, v in updates.items() if v is not None or isinstance(v, bool)}
    updates['updated_at'] = datetime.utcnow().isoformat()
    return notes_col().find_one_and_update({'note_id_sql': note_id_sql, 'user_id': user_id},{'$set': updates},return_document=ReturnDocument.AFTER)

def delete_note(note_id_sql: int, user_id: str):
    if not note_id_sql or not user_id: return False
    res = notes_col().delete_one({'note_id_sql': note_id_sql, 'user_id': user_id})
    return res.deleted_count > 0

def mirror_note_sql_to_mongo(note_dict: dict):
    try:
        if os.getenv('MONGO_DUAL_WRITE', '1') != '1': return
        col = notes_col()
        doc = {'note_id_sql': note_dict.get('id'),'user_id': note_dict.get('user_id'),'username': note_dict.get('username'),'title': note_dict.get('title'),'content_html': note_dict.get('content'),'content_md': note_dict.get('markdown_content'),'is_public': note_dict.get('is_public'),'college': note_dict.get('college'),'department': note_dict.get('department'),'class_name': note_dict.get('class_name'),'course_id': note_dict.get('course_id'),'editor_type': note_dict.get('editor_type'),'created_via': note_dict.get('created_via'),'created_at': note_dict.get('created_at') or datetime.utcnow().isoformat(),'updated_at': note_dict.get('updated_at') or datetime.utcnow().isoformat()}
        col.update_one({'note_id_sql': doc['note_id_sql']}, {'$set': doc}, upsert=True)
    except Exception as e:
        print('[Mongo] mirror failed:', e)

def find_notes(filter_q: dict, page: int = 1, per_page: int = 10, sort_desc: bool = True):
    col = notes_col(); skip = (page - 1) * per_page; sort_dir = DESCENDING if sort_desc else ASCENDING
    cursor = col.find(filter_q).sort('created_at', sort_dir).skip(skip).limit(per_page)
    items = list(cursor); total = col.count_documents(filter_q)
    return items, total

def get_note_by_sql_id(note_id: int):
    return notes_col().find_one({'note_id_sql': note_id})

def caches_col():
    return get_note_db()['caches']

def set_cache(key: str, value, ttl_seconds: int | None = None):
    try:
        doc = {'key': key,'value': value,'updated_at': datetime.utcnow().isoformat()}
        if ttl_seconds: doc['expires_at'] = datetime.utcnow() + timedelta(seconds=ttl_seconds)
        caches_col().update_one({'key': key}, {'$set': doc}, upsert=True)
    except Exception as e:
        print('[Mongo] set_cache error:', e)

def get_cache(key: str):
    try:
        doc = caches_col().find_one({'key': key})
        if doc: return doc.get('value')
    except Exception as e:
        print('[Mongo] get_cache error:', e)
    return None

def get_bot_status_cache():
    return get_cache('bot_status') or {}

def courses_col(): return get_note_db()['courses']

def user_courses_col(): return get_note_db()['user_courses']

def course_files_col(): return get_note_db()['course_files']

def payments_col(): return get_note_db()['payments']

def voice_history_col(): return get_note_db()['voice_history']

def tokens_col(): return get_note_db()['user_tokens']

def event_logs_col(): return get_note_db()['event_logs']

def upsert_course(course_name: str, **meta):
    if not course_name: raise ValueError('course_name required')
    now = datetime.utcnow().isoformat(); meta.update({'course_name': course_name, 'updated_at': now})
    existing = courses_col().find_one({'course_name': course_name}); set_on_insert = {'created_at': now}
    if not existing or 'course_id_sql' not in existing: set_on_insert['course_id_sql'] = get_next_sequence('courses')
    doc = courses_col().find_one_and_update({'course_name': course_name},{'$setOnInsert': set_on_insert, '$set': meta},upsert=True,return_document=ReturnDocument.AFTER)
    return doc

def enroll_user_in_course(user_id: str, course_id):
    if not user_id or course_id is None: return
    now = datetime.utcnow().isoformat()
    user_courses_col().update_one({'user_id': user_id, 'course_id': course_id},{'$setOnInsert': {'joined_at': now}}, upsert=True)

def add_course_file(note_id_sql: int, original: str, stored: str, **meta):
    now = datetime.utcnow().isoformat(); doc = {'note_id_sql': note_id_sql,'original_filename': original,'stored_filename': stored,'uploaded_at': now}
    if meta: doc.update(meta)
    res = course_files_col().insert_one(doc); doc['_id'] = res.inserted_id; return doc

def record_payment(provider: str, user_id: str | None, amount: float, status: str, order_no: str | None = None, **meta):
    now = datetime.utcnow().isoformat()
    if order_no:
        update_doc = {'provider': provider,'user_id': user_id,'amount': amount,'status': status,'updated_at': now}
        if meta: update_doc['meta'] = meta
        doc = payments_col().find_one_and_update({'provider': provider, 'order_no': order_no},{'$setOnInsert': {'created_at': now, 'order_no': order_no},'$set': update_doc},upsert=True,return_document=ReturnDocument.AFTER)
        try: log_event('payment_record', user_id, provider=provider, order_no=order_no, status=status, amount=amount)
        except Exception: pass
        return doc
    else:
        doc = {'provider': provider,'user_id': user_id,'amount': amount,'status': status,'meta': meta,'created_at': now,'updated_at': now}
        payments_col().insert_one(doc)
        try: log_event('payment_record', user_id, provider=provider, order_no=order_no, status=status, amount=amount)
        except Exception: pass
        return doc

def update_payment_status(provider: str, order_no: str, status: str, replace_meta: bool = False, **meta):
    now = datetime.utcnow().isoformat(); base_filter = {'provider': provider, 'order_no': order_no}
    existing = payments_col().find_one(base_filter); merged_meta = None
    if meta:
        if replace_meta or not existing or not isinstance(existing.get('meta'), dict): merged_meta = meta
        else: merged_meta = {**existing.get('meta'), **meta}
    update_ops = {'status': status, 'updated_at': now}
    if merged_meta is not None: update_ops['meta'] = merged_meta
    doc = payments_col().find_one_and_update(base_filter,{'$set': update_ops},return_document=ReturnDocument.AFTER)
    try: log_event('payment_status_update', doc.get('user_id') if doc else None, provider=provider, order_no=order_no, status=status)
    except Exception: pass
    return doc

def mirror_voice_history(event: dict):
    try:
        if not event: return
        event['ingested_at'] = datetime.utcnow().isoformat(); voice_history_col().insert_one(event)
    except Exception as e: print('[Mongo] mirror voice history error', e)

def upsert_user_token(user_id: str, token_hash: str, purpose: str, expires_at: str | None = None):
    now = datetime.utcnow().isoformat(); payload = {'user_id': user_id,'token_hash': token_hash,'purpose': purpose,'updated_at': now}
    if expires_at: payload['expires_at'] = expires_at
    return tokens_col().find_one_and_update({'user_id': user_id, 'purpose': purpose},{'$set': payload, '$setOnInsert': {'created_at': now}},upsert=True,return_document=ReturnDocument.AFTER)

def log_event(event_type: str, user_id: str | None = None, **details):
    try: event_logs_col().insert_one({'type': event_type,'user_id': user_id,'details': details,'ts': datetime.utcnow().isoformat()})
    except Exception as e: print('[Mongo] log_event error', e)

def pending_updates_col(): return get_note_db()['pending_updates']

def enqueue_update(update: dict):
    if not isinstance(update, dict): raise ValueError('update must be dict')
    now = datetime.utcnow().isoformat(); update = {**update}
    update.setdefault('status', 'pending'); update.setdefault('created_at', now); update.setdefault('updated_at', now)
    pending_updates_col().insert_one(update); return update

def pull_pending_updates(limit: int = 50, allowed_types: list[str] | None = None):
    col = pending_updates_col(); query = {'status': 'pending'}
    if allowed_types: query['type'] = {'$in': allowed_types}
    docs = list(col.find(query).sort('created_at', ASCENDING).limit(limit)); ids = [d['_id'] for d in docs]
    if ids: col.update_many({'_id': {'$in': ids}}, {'$set': {'status': 'processing', 'updated_at': datetime.utcnow().isoformat()}})
    return docs

def mark_update_done(doc_id, success: bool = True, error: str | None = None):
    col = pending_updates_col(); set_ops = {'status': 'done' if success else 'failed', 'updated_at': datetime.utcnow().isoformat()}
    if error: set_ops['error'] = error
    col.update_one({'_id': doc_id}, {'$set': set_ops})

def users_col(): return get_note_db()['users']

# ===== Blacklist / User moderation helpers =====
def user_blacklist_col():
    return get_note_db()['user_blacklist']

def add_blacklist_entry(discord_id: str | None, account: str | None, reason: str, banned_by: str):
    if not (discord_id or account):
        return None
    now = datetime.utcnow().isoformat()
    # 注意: 不能同時在 $set 與 $setOnInsert 更新同一路徑 (created_at)，否則會觸發 Mongo 衝突錯誤 code 40
    doc = {
        'discord_id': str(discord_id) if discord_id else None,
        'account': account,
        'reason': reason,
        'banned_by': banned_by,
        'updated_at': now,
        'active': True
    }
    q = {'discord_id': doc['discord_id']} if doc['discord_id'] else {'account': account}
    user_blacklist_col().update_one(q, {'$set': doc, '$setOnInsert': {'created_at': now}}, upsert=True)
    # 回傳物件補上 created_at 以供呼叫端使用（若為既有紀錄則原 created_at 未被覆寫）
    doc['created_at'] = now
    log_event('blacklist_add', account or discord_id, reason=reason)
    return doc

def remove_blacklist_entry(discord_id: str | None = None, account: str | None = None):
    if not discord_id and not account:
        return 0
    q = {}
    if discord_id: q['discord_id'] = str(discord_id)
    if account: q['account'] = account
    res = user_blacklist_col().update_many(q, {'$set': {'active': False, 'updated_at': datetime.utcnow().isoformat()}})
    log_event('blacklist_remove', account or discord_id)
    return res.modified_count

def is_blacklisted(discord_id: str | None = None, account: str | None = None) -> bool:
    if not discord_id and not account:
        return False
    q = {'active': True}
    if discord_id: q['discord_id'] = str(discord_id)
    if account: q['account'] = account
    return user_blacklist_col().find_one(q) is not None

def get_user_by_account(account: str):
    if not account: return None
    return users_col().find_one({'account': account})

def get_user_by_discord_id(discord_id: str):
    if not discord_id: return None
    return users_col().find_one({'discord.id': discord_id})

def upsert_user_account(account: str, password_hash: str = None, **extra):
    if not account: raise ValueError('account required')
    now = datetime.utcnow().isoformat(); payload = {'account': account, 'updated_at': now}
    if password_hash: payload['password_hash'] = password_hash
    if 'is_admin' in extra: payload['is_admin'] = bool(extra['is_admin'])
    for k in ('email','roles'):
        if k in extra and extra[k] is not None: payload[k] = extra[k]
    return users_col().find_one_and_update({'account': account},{'$setOnInsert': {'created_at': now}, '$set': payload},upsert=True,return_document=ReturnDocument.AFTER)

def update_user_discord_link(account: str, discord_profile: dict):
    if not account: raise ValueError('account required for discord link')
    now = datetime.utcnow().isoformat(); update_doc = {'discord': {'id': discord_profile.get('id'),'username': discord_profile.get('username'),'global_name': discord_profile.get('global_name'),'avatar': discord_profile.get('avatar'),'avatar_url': discord_profile.get('avatar_url'),'last_sync': now},'display_name': discord_profile.get('global_name') or discord_profile.get('username'),'updated_at': now}
    return users_col().find_one_and_update({'account': account}, {'$set': update_doc}, upsert=True, return_document=ReturnDocument.AFTER)

def verify_user_password(account_or_email: str, sha256_hex: str):
    if not account_or_email or not sha256_hex: return None
    q = {'$or': [{'account': account_or_email}, {'email': account_or_email}]}; user = users_col().find_one(q)
    if not user: return None
    if user.get('password_hash') == sha256_hex: return user
    return None

def voice_rooms_col(): return get_note_db()['voice_rooms']

def upsert_voice_room(guild_id: str, channel_id: str, owner_id: str, **meta):
    now = datetime.utcnow().isoformat(); doc = {'guild_id': guild_id,'channel_id': channel_id,'owner_id': owner_id,'updated_at': now}
    if meta: doc.update(meta)
    return voice_rooms_col().find_one_and_update({'guild_id': guild_id, 'channel_id': channel_id},{'$setOnInsert': {'created_at': now}, '$set': doc},upsert=True,return_document=ReturnDocument.AFTER)

def append_voice_participant(guild_id: str, channel_id: str, user_id: str):
    voice_rooms_col().update_one({'guild_id': guild_id, 'channel_id': channel_id},{'$addToSet': {'participants': user_id}, '$set': {'updated_at': datetime.utcnow().isoformat()}},upsert=True)

def remove_voice_participant(guild_id: str, channel_id: str, user_id: str):
    voice_rooms_col().update_one({'guild_id': guild_id, 'channel_id': channel_id},{'$pull': {'participants': user_id}, '$set': {'updated_at': datetime.utcnow().isoformat()}})

def close_voice_room(guild_id: str, channel_id: str):
    voice_rooms_col().update_one({'guild_id': guild_id, 'channel_id': channel_id},{'$set': {'closed_at': datetime.utcnow().isoformat(), 'active': False}})
