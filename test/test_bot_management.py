#!/usr/bin/env python3
"""
測試機器人狀態管理功能
"""
import requests
import json
import time

def test_bot_management_api():
    """測試機器人管理 API"""
    base_url = "http://127.0.0.1:5000"
    
    print("=" * 60)
    print("測試機器人狀態管理 API")
    print("=" * 60)
    
    # 測試獲取機器人狀態
    print("\n1. 測試獲取機器人狀態...")
    try:
        response = requests.get(f"{base_url}/api/bot/status")
        print(f"狀態碼: {response.status_code}")
        if response.status_code == 200:
            data = response.json()
            print("機器人狀態數據:")
            print(json.dumps(data, indent=2, ensure_ascii=False))
        else:
            print(f"錯誤: {response.text}")
    except Exception as e:
        print(f"連接錯誤: {e}")
    
    # 測試啟動機器人 (需要登入)
    print("\n2. 測試啟動機器人 API...")
    try:
        response = requests.post(f"{base_url}/api/bot/start")
        print(f"狀態碼: {response.status_code}")
        if response.status_code == 401:
            print("預期結果: 需要登入")
        elif response.status_code == 403:
            print("預期結果: 需要管理員權限")
        else:
            data = response.json()
            print("回應數據:")
            print(json.dumps(data, indent=2, ensure_ascii=False))
    except Exception as e:
        print(f"連接錯誤: {e}")
    
    # 測試停止機器人 (需要登入)
    print("\n3. 測試停止機器人 API...")
    try:
        response = requests.post(f"{base_url}/api/bot/stop")
        print(f"狀態碼: {response.status_code}")
        if response.status_code == 401:
            print("預期結果: 需要登入")
        elif response.status_code == 403:
            print("預期結果: 需要管理員權限")
        else:
            data = response.json()
            print("回應數據:")
            print(json.dumps(data, indent=2, ensure_ascii=False))
    except Exception as e:
        print(f"連接錯誤: {e}")
    
    # 測試重啟機器人 (需要登入)
    print("\n4. 測試重啟機器人 API...")
    try:
        response = requests.post(f"{base_url}/api/bot/restart")
        print(f"狀態碼: {response.status_code}")
        if response.status_code == 401:
            print("預期結果: 需要登入")
        elif response.status_code == 403:
            print("預期結果: 需要管理員權限")
        else:
            data = response.json()
            print("回應數據:")
            print(json.dumps(data, indent=2, ensure_ascii=False))
    except Exception as e:
        print(f"連接錯誤: {e}")
    
    print("\n" + "=" * 60)
    print("測試完成")
    print("=" * 60)

if __name__ == "__main__":
    test_bot_management_api()
