"""
Mongo 遷移腳本：回填 users.discord.avatar_url 欄位

原 SQLite 腳本職責：對 users 表新增 `discord_avatar_url`。現改為：
根據 `discord.id` 與 `discord.avatar` 生成標準的 CDN avatar URL，若缺少 `discord.avatar_url` 則補寫。

支援 dry-run 與限制掃描數量。可安全重複執行（僅補缺）。
"""
from __future__ import annotations
import argparse
from datetime import datetime
from typing import Any, Dict

try:
    from Userfile.mongodb.db_mongo import users_col
except Exception:  # pragma: no cover
    from mongodb.db_mongo import users_col


def build_avatar_url(discord_id: str, avatar: str) -> str:
    # Discord CDN: https://cdn.discordapp.com/avatars/{user_id}/{avatar_hash}.png
    # hash 可能以 a_ 開頭代表動畫，可改為 .gif；若不想判斷，一律用 .png 亦可
    ext = 'gif' if avatar.startswith('a_') else 'png'
    return f'https://cdn.discordapp.com/avatars/{discord_id}/{avatar}.{ext}'


def process_user(user: Dict[str, Any]):
    discord = user.get('discord') or {}
    if not discord:
        return None
    if discord.get('avatar_url'):
        return None  # 已有 URL
    did = discord.get('id')
    avatar = discord.get('avatar')
    if not did or not avatar:
        return None
    url = build_avatar_url(str(did), avatar)
    patch = {
        'discord.avatar_url': url,
        'discord.last_avatar_refresh': datetime.utcnow().isoformat(),
        'updated_at': datetime.utcnow().isoformat()
    }
    return patch


def migrate(dry_run: bool = False, limit: int | None = None):
    col = users_col()
    query = { 'discord.id': { '$exists': True }, 'discord.avatar': { '$exists': True } }
    cursor = col.find(query, projection={'discord': 1}).batch_size(200)
    if limit:
        cursor = cursor.limit(limit)
    scanned = 0
    updated = 0
    for user in cursor:
        scanned += 1
        patch = process_user(user)
        if patch:
            updated += 1
            if not dry_run:
                col.update_one({'_id': user['_id']}, {'$set': patch})
    return scanned, updated


def main():
    ap = argparse.ArgumentParser(description='回填 users.discord.avatar_url')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--limit', type=int)
    args = ap.parse_args()
    scanned, updated = migrate(dry_run=args.dry_run, limit=args.limit)
    mode = 'DRY-RUN' if args.dry_run else 'EXEC'
    print(f'[add_discord_avatar_url] {mode} scanned={scanned} updated={updated}')
    if args.dry_run:
        print('未進行寫入。')


if __name__ == '__main__':  # pragma: no cover
    main()