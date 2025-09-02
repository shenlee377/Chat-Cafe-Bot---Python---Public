import os
import sqlite3
import hashlib

# 檢查資料庫路徑
current_dir = os.path.dirname(os.path.abspath(__file__))
DATABASE = os.path.join(current_dir, 'Userfile', 'userdata.db')
print(f'資料庫路徑: {DATABASE}')
print(f'資料庫是否存在: {os.path.exists(DATABASE)}')

if os.path.exists(DATABASE):
    try:
        conn = sqlite3.connect(DATABASE)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        # 檢查表格
        cursor.execute('SELECT name FROM sqlite_master WHERE type="table"')
        tables = cursor.fetchall()
        print(f'資料庫中的表格: {[table[0] for table in tables]}')
        
        # 檢查用戶數量
        cursor.execute('SELECT COUNT(*) as count FROM users')
        user_count = cursor.fetchone()['count']
        print(f'用戶數量: {user_count}')
        
        if user_count > 0:
            cursor.execute('SELECT account, email, discord_id FROM users LIMIT 5')
            users = cursor.fetchall()
            print('前5個用戶:')
            for user in users:
                print(f'  帳號: {user["account"]}, Email: {user["email"] if user["email"] else "無"}, Discord ID: {user["discord_id"] if user["discord_id"] else "無"}')
        
        # 測試密碼雜湊
        def hash_password(password):
            return hashlib.sha256(password.encode()).hexdigest()
        
        test_password = "testpassword"
        hashed = hash_password(test_password)
        print(f'\n測試密碼 "{test_password}" 的雜湊值: {hashed}')
        
        conn.close()
    except Exception as e:
        print(f'資料庫操作錯誤: {e}')
        import traceback
        traceback.print_exc()
