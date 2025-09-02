#!/usr/bin/env python3
"""Mongo 版用戶權限檢查 / 修復工具 (取代舊 SQLite 版本)

功能：
1. 列出管理員帳號 (is_admin=True)。
2. 檢查目標帳號 / Discord ID 是否存在與是否為管理員。
3. 可選擇升級（設定 is_admin=True）。
4. 檢視 config.Config.ADMIN_USER_IDS，提醒差異。

用法：
  python check_user_permissions.py --account shenlee377 --discord 541501260801769472 --promote
  python check_user_permissions.py --list-only
  python check_user_permissions.py --dry-run --promote --account someuser
"""

from __future__ import annotations
import argparse
from datetime import datetime
from typing import Optional

from Userfile.mongodb.db_mongo import users_col


def list_admins(limit: int | None = None):
    col = users_col()
    cursor = col.find({'is_admin': True}, projection={'account': 1, 'discord.id': 1, 'updated_at': 1}).sort('updated_at', -1)
    if limit:
        cursor = cursor.limit(limit)
    admins = list(cursor)
    if not admins:
        print('  (無管理員)')
    else:
        for a in admins:
            print(f"  admin account={a.get('account')} discord_id={a.get('discord',{}).get('id')} updated_at={a.get('updated_at')}")
    return admins


def ensure_admin(account: Optional[str], discord_id: Optional[str], promote: bool, dry: bool):
    if not account and not discord_id:
        return
    col = users_col()
    query = {'$or': []}
    if account:
        query['$or'].append({'account': account})
    if discord_id:
        query['$or'].append({'discord.id': discord_id})
    if not query['$or']:
        return
    user = col.find_one(query)
    if not user:
        print('  ✗ 未找到指定使用者')
        return
    print(f"  找到使用者: account={user.get('account')} discord_id={(user.get('discord') or {}).get('id')} is_admin={user.get('is_admin')}")
    if user.get('is_admin'):
        print('  ✓ 已是管理員')
        return
    if promote:
        if dry:
            print('  [DRY] 將設定 is_admin=True')
        else:
            col.update_one({'_id': user['_id']}, {'$set': {'is_admin': True, 'updated_at': datetime.utcnow().isoformat()}})
            print('  ✓ 已升級為管理員')
    else:
        print('  (未升級，因未提供 --promote)')


def show_config_check(discord_id: Optional[str]):
    print('\n=== Config 設定檢查 ===')
    try:
        from config import Config
        admin_user_ids = getattr(Config, 'ADMIN_USER_IDS', [])
        print(f'  ADMIN_USER_IDS={admin_user_ids}')
        if discord_id:
            if discord_id in admin_user_ids:
                print('  ✓ 目標 Discord ID 已在 ADMIN_USER_IDS')
            else:
                print('  ✗ 目標 Discord ID 不在 ADMIN_USER_IDS (如需基於設定層面授權可加入)')
    except Exception as e:
        print(f'  無法讀取 Config: {e}')


def main():
    ap = argparse.ArgumentParser(description='檢查 / 修復 Mongo 用戶管理員權限')
    ap.add_argument('--account', help='指定帳號')
    ap.add_argument('--discord', help='指定 Discord 使用者 ID')
    ap.add_argument('--promote', action='store_true', help='若目標尚非管理員則升級')
    ap.add_argument('--dry-run', action='store_true', help='僅顯示將進行的變更')
    ap.add_argument('--list-only', action='store_true', help='僅列出管理員')
    ap.add_argument('--limit', type=int, help='列出管理員數量上限')
    args = ap.parse_args()

    print('=== 用戶權限檢查 (Mongo) ===')
    print('\n--- 管理員列表 ---')
    list_admins(limit=args.limit)

    if not args.list_only:
        print('\n--- 目標使用者檢查 ---')
        ensure_admin(args.account, args.discord, promote=args.promote, dry=args.dry_run)

    show_config_check(args.discord)
    print('\n=== 完成 ===')


if __name__ == '__main__':  # pragma: no cover
    main()
