import os
import sys
import sqlite3
import hashlib
from datetime import datetime

# 設定路徑
current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = current_dir  # 因為我們在根目錄執行
DATABASE = os.path.join(project_root, 'Userfile', 'userdata.db')

def get_db_connection():
    """獲取資料庫連接"""
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn

def hash_password(password):
    """使用 SHA256 雜湊密碼"""
    return hashlib.sha256(password.encode()).hexdigest()

def test_login(username, password):
    """測試登入過程"""
    print(f"測試登入: {username}")
    
    try:
        # 模擬 password_login 函數的邏輯
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # 使用與機器人相同的密碼雜湊方式
        hashed_password = hash_password(password)
        print(f"密碼雜湊值: {hashed_password}")
        
        # 查詢用戶（支援帳號或Email登入）
        cursor.execute("""
            SELECT * FROM users 
            WHERE (account = ? OR email = ?) AND password = ?
        """, (username, username, hashed_password))
        
        user = cursor.fetchone()
        
        if user:
            print(f"找到用戶: {user['account']}")
            print(f"Email: {user['email']}")
            print(f"Discord ID: {user['discord_id']}")
            print(f"管理員狀態: {user.get('is_admin', 0)}")
            return True
        else:
            print("未找到匹配的用戶")
            
            # 檢查是否存在此用戶名但密碼不匹配
            cursor.execute("""
                SELECT account, email FROM users 
                WHERE account = ? OR email = ?
            """, (username, username))
            
            existing_user = cursor.fetchone()
            if existing_user:
                print(f"找到用戶 {existing_user['account']} 但密碼不匹配")
                
                # 獲取該用戶的實際密碼雜湊值用於比較
                cursor.execute("SELECT password FROM users WHERE account = ? OR email = ?", (username, username))
                actual_hash = cursor.fetchone()
                if actual_hash:
                    print(f"資料庫中的雜湊值: {actual_hash['password']}")
                    print(f"輸入的雜湊值:     {hashed_password}")
                    print(f"雜湊值是否匹配:   {actual_hash['password'] == hashed_password}")
            else:
                print("找不到此用戶名或Email")
            
            return False
            
    except Exception as e:
        print(f"登入測試出錯: {e}")
        import traceback
        traceback.print_exc()
        return False
    finally:
        if 'conn' in locals():
            conn.close()

if __name__ == "__main__":
    print("=== 登入測試腳本 ===")
    print(f"資料庫路徑: {DATABASE}")
    print(f"資料庫存在: {os.path.exists(DATABASE)}")
    
    # 列出所有用戶
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT account, email FROM users")
        users = cursor.fetchall()
        print("\n可用的用戶帳號:")
        for user in users:
            print(f"  帳號: {user['account']}, Email: {user['email']}")
        conn.close()
    except Exception as e:
        print(f"獲取用戶列表出錯: {e}")
    
    print("\n請輸入測試帳號資訊:")
    test_username = input("用戶名或Email: ").strip()
    test_password = input("密碼: ").strip()
    
    if test_username and test_password:
        print(f"\n=== 測試登入 ===")
        result = test_login(test_username, test_password)
        print(f"登入結果: {'成功' if result else '失敗'}")
    else:
        print("請提供用戶名和密碼")
