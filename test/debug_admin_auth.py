#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
測試管理員認證狀態和 session 數據
"""

import os
import sys
import sqlite3
import json
try:
    from web.db_mongo import get_cache
except Exception:
    def get_cache(*a, **k):
        return None
from datetime import datetime

# 添加項目路徑
current_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, current_dir)

def check_admin_status():
    """檢查管理員認證狀態"""
    print("=== 管理員認證狀態檢查 ===")
    print(f"檢查時間: {datetime.now()}")
    print()
    
    # 1. 檢查 config.py 中的管理員 ID
    try:
        from config import Config
        admin_user_ids = getattr(Config, 'ADMIN_USER_IDS', [])
        print(f"1. Config 中的管理員 ID 列表: {admin_user_ids}")
        print(f"   類型: {type(admin_user_ids)}")
        print(f"   長度: {len(admin_user_ids)}")
    except Exception as e:
        print(f"1. 讀取 Config 失敗: {e}")
        admin_user_ids = []
    
    # 2. 檢查資料庫中的管理員
    print("\n2. 檢查資料庫中的管理員:")
    db_path = os.path.join('Userfile', 'userdata.db')
    if os.path.exists(db_path):
        try:
            conn = sqlite3.connect(db_path)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            # 檢查所有標記為管理員的用戶
            cursor.execute("SELECT account, discord_id, username, is_admin FROM users WHERE is_admin = 1")
            admin_users = cursor.fetchall()
            
            if admin_users:
                print("   資料庫中的管理員:")
                for user in admin_users:
                    print(f"   - 帳號: {user['account']}, Discord ID: {user['discord_id']}, 用戶名: {user['username']}")
            else:
                print("   資料庫中沒有標記為管理員的用戶")
            
            # 檢查特定用戶
            target_accounts = ['shenlee377']
            target_discord_ids = ['541501260801769472']
            
            print("\n   檢查特定用戶:")
            for account in target_accounts:
                cursor.execute("SELECT * FROM users WHERE account = ?", (account,))
                user = cursor.fetchone()
                if user:
                    print(f"   - 帳號 {account}: Discord ID = {user['discord_id']}, is_admin = {user['is_admin']}")
                else:
                    print(f"   - 帳號 {account}: 未找到")
            
            for discord_id in target_discord_ids:
                cursor.execute("SELECT * FROM users WHERE discord_id = ?", (discord_id,))
                user = cursor.fetchone()
                if user:
                    print(f"   - Discord ID {discord_id}: 帳號 = {user['account']}, is_admin = {user['is_admin']}")
                else:
                    print(f"   - Discord ID {discord_id}: 未找到")
            
            conn.close()
        except Exception as e:
            print(f"   資料庫檢查失敗: {e}")
    else:
        print(f"   資料庫文件不存在: {db_path}")
    
    # 3. 檢查 Flask session 目錄
    print("\n3. 檢查 Flask session 狀態:")
    session_dir = os.path.join('Userfile', 'flask_session')
    if os.path.exists(session_dir):
        try:
            session_files = os.listdir(session_dir)
            print(f"   Session 文件數量: {len(session_files)}")
            
            # 檢查最近的 session 文件
            if session_files:
                print("   最近的 session 文件:")
                for i, filename in enumerate(session_files[:3]):  # 只顯示前3個
                    filepath = os.path.join(session_dir, filename)
                    try:
                        stat = os.stat(filepath)
                        mtime = datetime.fromtimestamp(stat.st_mtime)
                        print(f"   - {filename[:20]}... (修改時間: {mtime})")
                    except Exception as e:
                        print(f"   - {filename[:20]}... (無法讀取: {e})")
        except Exception as e:
            print(f"   檢查 session 目錄失敗: {e}")
    else:
        print(f"   Session 目錄不存在: {session_dir}")
    
    # 4. 檢查 bot 狀態（Mongo 快取）
    print("\n4. 檢查 bot 狀態 (Mongo 快取):")
    try:
        status_data = get_cache('bot_status') or {}
        if status_data:
            print(f"   Bot 狀態: {status_data.get('status', 'unknown')}")
            print(f"   最後更新: {status_data.get('timestamp', 'unknown')}")
            if 'message' in status_data:
                print(f"   消息: {status_data['message']}")
        else:
            print("   無快取狀態 (可能尚未啟動)")
    except Exception as e:
        print(f"   讀取 Mongo 快取狀態失敗: {e}")

def test_admin_auth_logic():
    """測試管理員認證邏輯"""
    print("\n=== 測試管理員認證邏輯 ===")
    
    # 模擬 session 數據
    test_sessions = [
        {'user_id': 'shenlee377', 'discord_id': '541501260801769472'},
        {'user_id': 'shenlee377', 'discord_id': None},
        {'user_id': 'other_user', 'discord_id': '541501260801769472'},
        {'user_id': 'other_user', 'discord_id': 'other_discord_id'},
    ]
    
    # 獲取管理員 ID 列表
    try:
        from config import Config
        admin_user_ids = getattr(Config, 'ADMIN_USER_IDS', [])
    except:
        admin_user_ids = []
    
    for i, session_data in enumerate(test_sessions):
        print(f"\n測試案例 {i+1}: {session_data}")
        
        user_id = session_data.get('user_id')
        discord_id = session_data.get('discord_id')
        is_admin = False
        
        # 方式1: 檢查 user_id
        if str(user_id) in admin_user_ids:
            is_admin = True
            print(f"  -> 通過 user_id 確認為管理員")
        
        # 方式2: 檢查 discord_id
        if not is_admin and discord_id and str(discord_id) in admin_user_ids:
            is_admin = True
            print(f"  -> 通過 discord_id 確認為管理員")
        
        # 方式3: 檢查資料庫
        if not is_admin:
            try:
                db_path = os.path.join('Userfile', 'userdata.db')
                if os.path.exists(db_path):
                    conn = sqlite3.connect(db_path)
                    cursor = conn.cursor()
                    
                    cursor.execute("SELECT is_admin FROM users WHERE account = ?", (user_id,))
                    result = cursor.fetchone()
                    
                    if result and result[0] == 1:
                        is_admin = True
                        print(f"  -> 通過資料庫 account 確認為管理員")
                    elif discord_id:
                        cursor.execute("SELECT is_admin FROM users WHERE discord_id = ?", (discord_id,))
                        result = cursor.fetchone()
                        if result and result[0] == 1:
                            is_admin = True
                            print(f"  -> 通過資料庫 discord_id 確認為管理員")
                    
                    conn.close()
            except Exception as e:
                print(f"  -> 資料庫查詢錯誤: {e}")
        
        # 方式4: 特殊帳號檢查
        if not is_admin and (user_id == 'shenlee377' or discord_id == '541501260801769472'):
            is_admin = True
            print(f"  -> 通過特殊帳號確認為管理員")
        
        print(f"  結果: {'是管理員' if is_admin else '不是管理員'}")

if __name__ == '__main__':
    check_admin_status()
    test_admin_auth_logic()
    
    print("\n=== 建議解決方案 ===")
    print("1. 確保您已正確登入並連接了 Discord 帳號")
    print("2. 檢查 session 是否正確保存了 user_id 和 discord_id")
    print("3. 確認 config.py 中包含正確的管理員 ID")
    print("4. 檢查資料庫中的 is_admin 欄位是否正確設置")
    print("5. 如果問題持續，可能需要檢查 OAuth 登入流程")
