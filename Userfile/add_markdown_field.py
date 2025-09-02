"""
Mongo 遷移腳本：標準化 notes 內容欄位

背景：舊 SQLite 結構使用 content / markdown_content。現 Mongo 集合可能有：
 - content_html (或 content)
 - content_md / markdown_content

目標：
1. 若存在 `markdown_content` 但無 `content_md`，將其改寫到 `content_md` 並保留原欄位（或可選擇移除）。
2. 若僅有 `content` 且推測為純文字/HTML，則放入 `content_html`（若尚未存在）。
3. 不覆寫已存在的目標欄位。
4. 加 `schema_version` 欄位（值: 2）給已成功標準化之文件。

支援選項：
 --dry-run 只顯示影響數量
 --limit N 只處理前 N 筆
 --drop-legacy 於寫入後移除 legacy 欄位 (markdown_content / content)
"""
from __future__ import annotations
import argparse
from datetime import datetime
from typing import Any, Dict

try:
    from Userfile.mongodb.db_mongo import notes_col
except Exception:  # pragma: no cover
    from mongodb.db_mongo import notes_col


def classify_content(value: str | None):
    if not value:
        return None, None
    # 簡單判斷是否含 HTML tag
    if '<' in value and '>' in value and '</' in value:
        return value, None  # 視為 HTML
    return None, value  # 視為 markdown 或純文字


def build_updates(note: Dict[str, Any], drop_legacy: bool):
    updates = {}
    unset = {}
    legacy_md = note.get('markdown_content')
    legacy_content = note.get('content')

    # 1. markdown_content -> content_md
    if legacy_md and 'content_md' not in note:
        updates['content_md'] = legacy_md
        if drop_legacy:
            unset['markdown_content'] = ''

    # 2. content -> content_html 或 content_md (若需要判斷)
    if legacy_content:
        is_html_target_missing = 'content_html' not in note
        is_md_target_missing = 'content_md' not in note and 'content_md' not in updates
        if is_html_target_missing or is_md_target_missing:
            html_part, md_part = classify_content(legacy_content)
            if html_part and is_html_target_missing:
                updates['content_html'] = html_part
            elif md_part and is_md_target_missing and 'content_md' not in updates:
                updates['content_md'] = md_part
            if drop_legacy:
                unset['content'] = ''

    if updates:
        updates['updated_at'] = datetime.utcnow().isoformat()
        if note.get('schema_version', 1) < 2:
            updates['schema_version'] = 2
    return updates, unset


def migrate(dry_run: bool = False, limit: int | None = None, drop_legacy: bool = False):
    col = notes_col()
    # 只找可能需要升級的文件
    query = {
        '$or': [
            {'markdown_content': {'$exists': True}},
            {'content': {'$exists': True}},
            {'schema_version': {'$lt': 2}}
        ]
    }
    cursor = col.find(query).batch_size(200)
    if limit:
        cursor = cursor.limit(limit)
    scanned = 0
    updated = 0
    for note in cursor:
        scanned += 1
        updates, unset = build_updates(note, drop_legacy)
        if updates or unset:
            updated += 1
            if not dry_run:
                op = {}
                if updates:
                    op['$set'] = updates
                if unset:
                    op['$unset'] = unset
                col.update_one({'_id': note['_id']}, op)
    return scanned, updated


def main():
    ap = argparse.ArgumentParser(description='標準化 notes 內容欄位 (content / markdown_content -> content_html / content_md)')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--limit', type=int)
    ap.add_argument('--drop-legacy', action='store_true', help='升級後移除舊欄位 content / markdown_content')
    args = ap.parse_args()
    scanned, updated = migrate(dry_run=args.dry_run, limit=args.limit, drop_legacy=args.drop_legacy)
    mode = 'DRY-RUN' if args.dry_run else 'EXEC'
    print(f'[add_markdown_field] {mode} scanned={scanned} updated={updated} drop_legacy={args.drop_legacy}')
    if args.dry_run:
        print('未進行寫入。')


if __name__ == '__main__':  # pragma: no cover
    main()