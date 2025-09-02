"""
Mongo 遷移腳本：回填 / 標準化 users 文件中的 Discord global_name 與 display_name。

原用途：在 SQLite `users` 表新增欄位；現已改用 MongoDB，改為對 `users` 集合做欄位補齊。

行為：
1. 尋找擁有 `discord` 子文件但缺少 `discord.global_name` 而有 `discord.username` 的使用者，將 global_name 設為 username（或既有 display_name）。
2. 若全局名稱存在但 `display_name` 缺失，補上。
3. 提供 `--dry-run` 只顯示將更新的數量，不實際寫入。

可重複執行；僅更新缺失欄位，不會覆寫既有值。
"""
from __future__ import annotations
import argparse
from datetime import datetime
from typing import Any, Dict

try:
    from Userfile.mongodb.db_mongo import users_col  # 專案內部封裝
except Exception:  # pragma: no cover - fallback for relative run
    from mongodb.db_mongo import users_col  # 若直接於目錄中執行


def build_updates(user: Dict[str, Any]):
    discord = user.get('discord') or {}
    updates = {}
    # 補 global_name
    if 'global_name' not in discord or not discord.get('global_name'):
        candidate = user.get('display_name') or discord.get('username')
        if candidate:
            updates.setdefault('discord', discord).update({'global_name': candidate})
    # 補 display_name
    if not user.get('display_name'):
        g = (updates.get('discord') or discord).get('global_name')
        if g:
            updates['display_name'] = g
    if updates:
        updates['updated_at'] = datetime.utcnow().isoformat()
    return updates


def migrate(dry_run: bool = False, limit: int | None = None):
    col = users_col()
    query = {  # 有 discord 子文件
        'discord': { '$exists': True }
    }
    cursor = col.find(query, projection={'discord': 1, 'display_name': 1})
    if limit:
        cursor = cursor.limit(limit)
    total = 0
    changed = 0
    for user in cursor:
        total += 1
        updates = build_updates(user)
        if updates:
            changed += 1
            if not dry_run:
                col.update_one({'_id': user['_id']}, {'$set': updates})
    return total, changed


def main():
    parser = argparse.ArgumentParser(description='回填 users.discord.global_name 與 display_name')
    parser.add_argument('--dry-run', action='store_true', help='僅顯示將更新的數量，不寫入資料庫')
    parser.add_argument('--limit', type=int, help='限制掃描文件數量（測試用）')
    args = parser.parse_args()
    total, changed = migrate(dry_run=args.dry_run, limit=args.limit)
    mode = 'DRY-RUN' if args.dry_run else 'EXEC'
    print(f'[add_discord_column] {mode} scanned={total} to_update={changed}')
    if args.dry_run:
        print('未進行實際寫入。')


if __name__ == '__main__':  # pragma: no cover
    main()