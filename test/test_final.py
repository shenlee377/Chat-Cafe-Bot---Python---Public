#!/usr/bin/env python3
"""
最終測試腳本 - 驗證所有模組和路徑是否正確設置
"""
import sys
import os
import traceback

def test_imports():
    """測試所有主要模組的導入"""
    print("=" * 50)
    print("開始測試所有模組導入...")
    print("=" * 50)
    
    # 設置路徑
    current_dir = os.path.dirname(os.path.abspath(__file__))
    
    # 清理可能的模組衝突
    if 'bot' in sys.modules:
        del sys.modules['bot']
    
    tests = [
        ("config", "導入配置模組"),
        ("shared_config", "導入共享配置模組"),
        ("bot.cogs.user_info_cog", "導入用戶信息 cog"),
        ("bot.cogs.voice_room_management", "導入語音房間管理 cog"),
        ("bot.cogs.report_cog", "導入舉報 cog"),
        ("bot.cogs.chat_cog", "導入聊天 cog"),
        ("web.app", "導入 web 應用"),
    ]
    
    results = {}
    
    for module_name, description in tests:
        try:
            print(f"測試 {description}...")
            exec(f"import {module_name}")
            print(f"✓ {description} - 成功")
            results[module_name] = "成功"
        except Exception as e:
            print(f"✗ {description} - 失敗: {str(e)}")
            results[module_name] = f"失敗: {str(e)}"
    
    print("\n" + "=" * 50)
    print("測試結果摘要:")
    print("=" * 50)
    
    success_count = 0
    for module_name, result in results.items():
        if result == "成功":
            success_count += 1
            print(f"✓ {module_name}")
        else:
            print(f"✗ {module_name}: {result}")
    
    print(f"\n成功: {success_count}/{len(tests)}")
    
    if success_count == len(tests):
        print("\n🎉 所有模組測試通過！系統已準備就緒。")
        return True
    else:
        print(f"\n⚠️  有 {len(tests) - success_count} 個模組測試失敗。")
        return False

def test_database_paths():
    """測試資料庫路徑是否正確"""
    print("\n" + "=" * 50)
    print("測試資料庫路徑...")
    print("=" * 50)
    
    current_dir = os.path.dirname(os.path.abspath(__file__))
    userfile_dir = os.path.join(current_dir, 'Userfile')
    
    databases = [
        'userdata.db',
        'voice_channels.db',
        'voice_history.db',
        'Voiceroom.db',
        'report.db',
        'dc-dashboard-manager.db'
    ]
    
    print(f"Userfile 目錄: {userfile_dir}")
    print(f"目錄存在: {'是' if os.path.exists(userfile_dir) else '否'}")
    
    for db_name in databases:
        db_path = os.path.join(userfile_dir, db_name)
        exists = os.path.exists(db_path)
        print(f"  {db_name}: {'存在' if exists else '不存在'}")
    
    return True

def main():
    """主測試函數"""
    print("Chat-Cafe-Bot 最終系統測試")
    print("=" * 60)
    
    try:
        # 測試模組導入
        import_success = test_imports()
        
        # 測試資料庫路徑
        test_database_paths()
        
        if import_success:
            print("\n" + "=" * 60)
            print("🎉 系統測試完成！所有主要組件都已正確設置。")
            print("可以嘗試啟動以下服務：")
            print("1. Web 應用: python web/app.py")
            print("2. Discord Bot: python run.py")
            print("=" * 60)
        else:
            print("\n" + "=" * 60)
            print("⚠️  系統測試發現問題，請檢查上述錯誤訊息。")
            print("=" * 60)
            
    except Exception as e:
        print(f"\n❌ 測試過程中發生未預期的錯誤: {str(e)}")
        traceback.print_exc()

if __name__ == "__main__":
    main()
