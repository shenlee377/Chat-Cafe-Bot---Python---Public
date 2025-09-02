#!/usr/bin/env python3
import requests
import sys

def test_login(base_url, username, password):
    """測試登入功能"""
    print(f"測試登入到: {base_url}")
    print(f"用戶名: {username}")
    
    # 首先獲取登入頁面以建立session
    session = requests.Session()
    
    try:
        # 獲取登入頁面
        login_page = session.get(f"{base_url}/auth/login")
        print(f"登入頁面狀態: {login_page.status_code}")
        
        # 嘗試密碼登入
        login_data = {
            'username': username,
            'password': password,
            'remember': 'on'
        }
        
        login_response = session.post(
            f"{base_url}/auth/password_login", 
            data=login_data,
            allow_redirects=False
        )
        
        print(f"登入響應狀態: {login_response.status_code}")
        print(f"響應標頭: {dict(login_response.headers)}")
        
        if login_response.status_code in [302, 301]:
            redirect_location = login_response.headers.get('Location')
            print(f"重定向到: {redirect_location}")
            
            if 'error=' in redirect_location:
                # 解析錯誤信息
                from urllib.parse import urlparse, parse_qs
                parsed = urlparse(redirect_location)
                params = parse_qs(parsed.query)
                error = params.get('error', ['Unknown error'])[0]
                print(f"錯誤信息: {error}")
                return False
            else:
                print("登入成功！")
                return True
        else:
            print(f"非預期的響應狀態碼: {login_response.status_code}")
            print(f"響應內容: {login_response.text[:500]}")
            return False
            
    except Exception as e:
        print(f"測試過程中發生錯誤: {e}")
        import traceback
        traceback.print_exc()
        return False

if __name__ == "__main__":
    # 測試參數
    BASE_URL = "https://dashboard.coffeeshoptw.com"
    
    if len(sys.argv) >= 3:
        test_username = sys.argv[1]
        test_password = sys.argv[2]
    else:
        print("使用方法: python test_login.py <username> <password>")
        print("或者輸入測試憑據:")
        test_username = input("用戶名: ").strip()
        test_password = input("密碼: ").strip()
    
    if test_username and test_password:
        result = test_login(BASE_URL, test_username, test_password)
        if result:
            print("\n✅ 登入測試成功")
        else:
            print("\n❌ 登入測試失敗")
    else:
        print("請提供用戶名和密碼")
