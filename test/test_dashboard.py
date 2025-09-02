#!/usr/bin/env python3
"""
測試腳本：檢查儀表板功能是否正常
"""
import requests
import json
import sys

BASE_URL = "http://localhost:5000"

def test_api_endpoint(endpoint, description):
    """測試 API 端點"""
    try:
        url = f"{BASE_URL}{endpoint}"
        print(f"測試 {description}: {url}")
        
        response = requests.get(url, timeout=10)
        print(f"  狀態碼: {response.status_code}")
        
        if response.status_code == 200:
            try:
                data = response.json()
                print(f"  回應資料: {json.dumps(data, ensure_ascii=False, indent=2)}")
                return True
            except json.JSONDecodeError:
                print(f"  回應內容: {response.text[:200]}...")
                return True
        else:
            print(f"  錯誤: {response.text}")
            return False
            
    except Exception as e:
        print(f"  異常: {str(e)}")
        return False

def main():
    print("=== Discord Bot 管理系統儀表板測試 ===\n")
    
    # 測試各個 API 端點
    tests = [
        ("/api/server/stats", "伺服器統計資料 API"),
        ("/api/health", "機器人健康狀態 API"),
        ("/api/recent-activities", "最近活動 API"),
        ("/index", "首頁/儀表板"),
    ]
    
    passed = 0
    total = len(tests)
    
    for endpoint, description in tests:
        success = test_api_endpoint(endpoint, description)
        if success:
            passed += 1
        print()
    
    # 總結
    print("=== 測試結果 ===")
    print(f"通過: {passed}/{total}")
    
    if passed == total:
        print("✅ 所有測試都通過了！")
        print("\n🔧 修復建議:")
        print("1. 確保 Discord Bot 已啟動以獲取實際的伺服器資料")
        print("2. 檢查用戶登入狀態以顯示完整的儀表板功能")
        print("3. 驗證資料庫連接以獲取歷史統計資料")
    else:
        print("❌ 部分測試失敗")
        print("\n🔧 請檢查:")
        print("1. Flask 應用程式是否正在運行")
        print("2. 路由是否正確註冊")
        print("3. 資料庫連接是否正常")
    
    return 0 if passed == total else 1

if __name__ == "__main__":
    sys.exit(main())
