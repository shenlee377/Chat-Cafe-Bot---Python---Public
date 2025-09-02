#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Mongo / Session 偵錯工具

用途：
1. 檢視 Mongo `users` 集合結構概況（抽樣）與管理員帳號。
2. 檢查 Flask-Session 檔案內容（僅 file-based session 模式時）。
3. 產生範例 session 欄位並驗證是否具有管理員權限。

已移除舊 SQLite 依賴。若未設定 Mongo 連線將拋出例外。
"""

import os
import sys
import pickle
from datetime import datetime
from typing import Any, Dict

from Userfile.mongodb.db_mongo import users_col


def check_users_collection(sample: int = 10):
    print("=== Mongo users 集合抽樣 ===")
    col = users_col()
    total = col.estimated_document_count()
    print(f"總文件數: {total}")
    cursor = col.find({}, projection={'account': 1, 'discord.id': 1, 'is_admin': 1, 'display_name': 1}).limit(sample)
    for doc in cursor:
        print(f"  {doc}")
    print("=== 管理員帳號 ===")
    admins = list(col.find({'is_admin': True}, projection={'account': 1, 'discord.id': 1}))
    if not admins:
        print("  (無)")
    else:
        for a in admins:
            print(f"  admin: {a}")

def check_session_files():
    """檢查 session 文件內容"""
    print("\n=== 檢查 Session 文件 ===")
    
    session_dir = os.path.join('Userfile', 'flask_session')  # 與 web.app 設定一致
    if not os.path.exists(session_dir):
        print(f"Session 目錄不存在: {session_dir}")
        return
    
    try:
        session_files = os.listdir(session_dir)
        print(f"找到 {len(session_files)} 個 session 文件")
        
        # 按修改時間排序，取最新的 3 個
        session_files_with_time = []
        for filename in session_files:
            filepath = os.path.join(session_dir, filename)
            try:
                stat = os.stat(filepath)
                session_files_with_time.append((filepath, stat.st_mtime, filename))
            except:
                continue
        
        # 按時間排序（最新的在前）
        session_files_with_time.sort(key=lambda x: x[1], reverse=True)
        
        print("\n最新的 session 文件內容:")
        for i, (filepath, mtime, filename) in enumerate(session_files_with_time[:3]):
            print(f"\n{i+1}. {filename}")
            print(f"   修改時間: {datetime.fromtimestamp(mtime)}")
            
            try:
                with open(filepath, 'rb') as f:
                    session_data = pickle.load(f)
                print(f"   Session 內容:")
                for key, value in session_data.items():
                    if key.startswith('_'):  # 略過內部欄位
                        continue
                    print(f"     {key}: {value}")
            except Exception as e:
                print(f"   無法以 pickle 解析: {e}")
                try:
                    with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
                        content = f.read()[:300]
                    print(f"   （fallback 純文字前300字）: {content}")
                except Exception as e2:
                    print(f"   仍無法讀取: {e2}")
                    
    except Exception as e:
        print(f"檢查 session 文件時發生錯誤: {e}")

def create_test_session():
    """示範 session 欄位並用 Mongo `users` 集合驗證管理員權限。"""
    print("\n=== 測試 Session 欄位建議 ===")
    test_session_data = {
        'user_id': 'shenlee377',
        'discord_id': '541501260801769472',
        'is_admin': True,
        'username': 'shenlee377',
        'logged_in': True,
        'login_time': datetime.now().isoformat()
    }
    for k, v in test_session_data.items():
        print(f"  {k}: {v}")
    print("\n=== 驗證管理員 (Mongo) ===")
    try:
        col = users_col()
        user = col.find_one({'$or': [
            {'account': test_session_data['user_id']},
            {'discord.id': test_session_data['discord_id']}
        ]}, projection={'account': 1, 'discord.id': 1, 'is_admin': 1})
        if user and user.get('is_admin'):
            print('  ✓ Mongo: 使用者具 is_admin=True')
        else:
            print('  ✗ Mongo: 未找到 is_admin 使用者 (或欄位為 False)')
    except Exception as e:
        print(f'  (Mongo 驗證失敗: {e})')

if __name__ == '__main__':  # pragma: no cover
    check_users_collection()
    check_session_files()
    create_test_session()
