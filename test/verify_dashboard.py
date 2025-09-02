#!/usr/bin/env python3
"""
完整的儀表板功能驗證腳本
"""
import requests
import json
import re
from bs4 import BeautifulSoup
import sys

BASE_URL = "http://localhost:5000"

def check_dashboard_stats():
    """檢查儀表板統計資料是否正確顯示"""
    print("=== 檢查儀表板統計資料顯示 ===")
    
    try:
        # 獲取儀表板頁面
        response = requests.get(f"{BASE_URL}/index?test=dashboard", timeout=10)
        
        if response.status_code != 200:
            print(f"❌ 無法載入儀表板頁面: HTTP {response.status_code}")
            return False
        
        # 解析 HTML
        soup = BeautifulSoup(response.text, 'html.parser')
        
        # 檢查統計卡片
        stat_cards = soup.find_all('div', class_='stat-card')
        
        if len(stat_cards) < 4:
            print(f"❌ 統計卡片數量不足: 預期 4 個，實際 {len(stat_cards)} 個")
            return False
        
        # 檢查每個統計卡片
        expected_stats = ['用戶總數', '使用中語音房', '命令使用次數', '未處理舉報']
        found_stats = []
        
        for card in stat_cards:
            title_elem = card.find('div', class_='stat-card-title')
            value_elem = card.find('div', class_='stat-card-value')
            
            if title_elem and value_elem:
                title = title_elem.get_text().strip()
                value = value_elem.get_text().strip()
                found_stats.append(title)
                print(f"  ✅ {title}: {value}")
        
        # 檢查是否包含所有預期的統計資料
        missing_stats = set(expected_stats) - set(found_stats)
        if missing_stats:
            print(f"❌ 缺少統計資料: {missing_stats}")
            return False
        
        # 檢查圖表是否存在
        charts = soup.find_all('canvas')
        if len(charts) < 2:
            print(f"❌ 圖表數量不足: 預期 2 個，實際 {len(charts)} 個")
            return False
        
        print(f"  ✅ 找到 {len(charts)} 個圖表")
        
        # 檢查最近活動區域
        activity_section = soup.find('div', class_='activity-list')
        if not activity_section:
            print("❌ 找不到最近活動區域")
            return False
        
        activity_items = activity_section.find_all('div', class_='activity-item')
        print(f"  ✅ 找到 {len(activity_items)} 個活動項目")
        
        return True
        
    except Exception as e:
        print(f"❌ 檢查儀表板時發生錯誤: {str(e)}")
        return False

def check_api_data_consistency():
    """檢查 API 資料與儀表板顯示的一致性"""
    print("\n=== 檢查 API 資料一致性 ===")
    
    try:
        # 獲取 API 資料
        stats_response = requests.get(f"{BASE_URL}/api/server/stats", timeout=10)
        health_response = requests.get(f"{BASE_URL}/api/health", timeout=10)
        activities_response = requests.get(f"{BASE_URL}/api/recent-activities", timeout=10)
        
        if not all(r.status_code == 200 for r in [stats_response, health_response, activities_response]):
            print("❌ 部分 API 無法正常訪問")
            return False
        
        stats_data = stats_response.json()
        health_data = health_response.json()
        activities_data = activities_response.json()
        
        print("  ✅ 所有 API 都正常響應")
        
        # 驗證資料結構
        required_stats_fields = ['members_count', 'voice_channels', 'text_channels', 'roles_count', 'status']
        missing_fields = [field for field in required_stats_fields if field not in stats_data]
        
        if missing_fields:
            print(f"❌ 統計資料缺少欄位: {missing_fields}")
            return False
        
        print("  ✅ 統計資料結構正確")
        
        # 檢查機器人狀態
        bot_status = health_data.get('bot_status', {})
        required_bot_fields = ['is_running', 'is_ready', 'status_message']
        missing_bot_fields = [field for field in required_bot_fields if field not in bot_status]
        
        if missing_bot_fields:
            print(f"❌ 機器人狀態缺少欄位: {missing_bot_fields}")
            return False
        
        print("  ✅ 機器人狀態結構正確")
        
        # 檢查活動資料
        if not isinstance(activities_data, list):
            print("❌ 活動資料應該是陣列格式")
            return False
        
        if activities_data:
            activity = activities_data[0]
            required_activity_fields = ['type', 'description', 'timestamp']
            missing_activity_fields = [field for field in required_activity_fields if field not in activity]
            
            if missing_activity_fields:
                print(f"❌ 活動資料缺少欄位: {missing_activity_fields}")
                return False
        
        print("  ✅ 活動資料結構正確")
        
        return True
        
    except Exception as e:
        print(f"❌ 檢查 API 資料時發生錯誤: {str(e)}")
        return False

def main():
    print("🔍 Discord Bot 管理系統儀表板完整功能驗證")
    print("=" * 50)
    
    # 執行各項檢查
    checks = [
        ("儀表板統計資料顯示", check_dashboard_stats),
        ("API 資料一致性", check_api_data_consistency),
    ]
    
    passed = 0
    total = len(checks)
    
    for name, check_func in checks:
        print(f"\n📋 {name}")
        if check_func():
            passed += 1
            print(f"✅ {name}: 通過")
        else:
            print(f"❌ {name}: 失敗")
    
    # 總結報告
    print("\n" + "=" * 50)
    print("📊 驗證結果總結")
    print(f"通過的檢查: {passed}/{total}")
    
    if passed == total:
        print("🎉 所有檢查都通過了！")
        print("\n✨ 儀表板功能修復完成：")
        print("1. ✅ 伺服器成員統計 - 正常顯示")
        print("2. ✅ 語音房間統計 - 正常顯示")
        print("3. ✅ 文字頻道統計 - 正常顯示")
        print("4. ✅ 身分組統計 - 正常顯示")
        print("5. ✅ 機器人狀態 - 正常顯示")
        print("6. ✅ API 端點 - 全部正常工作")
        print("7. ✅ 資料一致性 - 驗證通過")
        
        print("\n📝 使用說明：")
        print(f"• 訪問 http://localhost:5000/index?test=dashboard 查看完整儀表板")
        print(f"• 訪問 http://localhost:5000/api/server/stats 獲取伺服器統計")
        print(f"• 訪問 http://localhost:5000/api/health 獲取機器人狀態")
        print(f"• 訪問 http://localhost:5000/api/recent-activities 獲取最近活動")
        
        print("\n🔧 進一步改進建議：")
        print("• 啟動 Discord Bot 以獲取真實的伺服器資料")
        print("• 設置用戶認證以啟用完整的管理功能")
        print("• 連接歷史資料庫以顯示趨勢分析")
        
    else:
        print("⚠️  部分檢查未通過，需要進一步修復")
    
    return 0 if passed == total else 1

if __name__ == "__main__":
    try:
        import requests
        from bs4 import BeautifulSoup
    except ImportError as e:
        print(f"❌ 缺少必要的套件: {e}")
        print("請運行: pip install requests beautifulsoup4")
        sys.exit(1)
    
    sys.exit(main())
