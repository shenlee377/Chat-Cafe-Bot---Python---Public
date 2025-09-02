#!/usr/bin/env python3
"""測試機器人管理頁面認證的腳本"""

import requests
import json

def test_admin_bot_access():
    """測試 /admin/bot 頁面的認證"""
    
    base_url = "http://localhost:5000"
    
    print("=== 測試機器人管理頁面認證 ===\n")
    
    # 測試 1: 未登入狀態訪問 /admin/bot
    print("1. 測試未登入狀態訪問 /admin/bot")
    try:
        response = requests.get(f"{base_url}/admin/bot", allow_redirects=False)
        print(f"   狀態碼: {response.status_code}")
        if response.status_code == 302:
            print(f"   重定向到: {response.headers.get('Location', '未知')}")
        print()
    except Exception as e:
        print(f"   錯誤: {e}\n")
    
    # 測試 2: 檢查調試路由
    print("2. 測試調試路由 /debug/auth")
    try:
        response = requests.get(f"{base_url}/debug/auth")
        print(f"   狀態碼: {response.status_code}")
        if response.status_code == 200:
            data = response.json()
            print(f"   認證資訊: {json.dumps(data, indent=2, ensure_ascii=False)}")
        print()
    except Exception as e:
        print(f"   錯誤: {e}\n")
    
    # 測試 3: 檢查機器人狀態 API
    print("3. 測試機器人狀態 API")
    try:
        response = requests.get(f"{base_url}/api/bot/status")
        print(f"   狀態碼: {response.status_code}")
        if response.status_code == 200:
            data = response.json()
            print(f"   機器人狀態: {data.get('status', '未知')}")
            print(f"   是否運行: {data.get('is_running', False)}")
            print(f"   是否就緒: {data.get('is_ready', False)}")
        print()
    except Exception as e:
        print(f"   錯誤: {e}\n")
    
    # 測試 4: 檢查健康狀況
    print("4. 測試健康檢查 API")
    try:
        response = requests.get(f"{base_url}/api/health")
        print(f"   狀態碼: {response.status_code}")
        if response.status_code == 200:
            data = response.json()
            print(f"   健康狀況: {json.dumps(data, indent=2, ensure_ascii=False)}")
        print()
    except Exception as e:
        print(f"   錯誤: {e}\n")

if __name__ == "__main__":
    test_admin_bot_access()
