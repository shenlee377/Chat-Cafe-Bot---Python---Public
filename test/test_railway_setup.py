#!/usr/bin/env python3
"""
測試 Railway 環境檢測和機器人啟動
"""

import os
import sys

# 添加專案根目錄到 Python 路徑
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

def test_environment_detection():
    """測試環境檢測"""
    print("=== 環境檢測測試 ===")
    print(f"RAILWAY_ENVIRONMENT: {os.environ.get('RAILWAY_ENVIRONMENT')}")
    print(f"RAILWAY_PROJECT_ID: {os.environ.get('RAILWAY_PROJECT_ID')}")
    
    is_railway = os.environ.get('RAILWAY_ENVIRONMENT') is not None or os.environ.get('RAILWAY_PROJECT_ID') is not None
    print(f"檢測到 Railway 環境: {is_railway}")
    
    print(f"PORT: {os.environ.get('PORT', '未設置')}")
    print(f"當前工作目錄: {os.getcwd()}")
    print(f"Python 執行檔路徑: {sys.executable}")
    
    return is_railway

def test_bot_standalone_exists():
    """測試 bot_standalone.py 是否存在"""
    print("\n=== 機器人腳本檢測 ===")
    # bot_standalone.py 位於專案根目錄，非 test 目錄
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    bot_script = os.path.join(project_root, 'bot_standalone.py')
    exists = os.path.exists(bot_script)
    print(f"bot_standalone.py 路徑: {bot_script}")
    print(f"bot_standalone.py 存在: {exists}")
    return exists

def test_userfile_directory():
    """測試 Userfile 目錄（不再要求 bot_status.json）。"""
    print("\n=== Userfile 目錄檢測 ===")
    userfile_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'Userfile')
    os.makedirs(userfile_dir, exist_ok=True)
    print(f"Userfile 目錄: {userfile_dir}")
    print(f"Userfile 目錄存在: {os.path.exists(userfile_dir)}")
    return True

def main():
    """主測試函數"""
    print("開始環境和機器人啟動測試...")
    
    # 為了測試，設置 Railway 環境變數
    if len(sys.argv) > 1 and sys.argv[1] == '--simulate-railway':
        os.environ['RAILWAY_ENVIRONMENT'] = 'test'
        print("模擬 Railway 環境已啟用")
    
    is_railway = test_environment_detection()
    bot_exists = test_bot_standalone_exists()
    userfile_ok = test_userfile_directory()
    
    print(f"\n=== 測試結果 ===")
    print(f"Railway 環境檢測: {'✓' if is_railway else '✗'}")
    print(f"機器人腳本存在: {'✓' if bot_exists else '✗'}")
    print(f"Userfile 目錄正常: {'✓' if userfile_ok else '✗'}")
    
    if is_railway and bot_exists and userfile_ok:
        print("\n✓ 所有檢查通過！機器人應該可以在 Railway 環境中自動啟動。")
        return True
    else:
        print("\n✗ 某些檢查失敗，機器人可能無法正常啟動。")
        return False

if __name__ == '__main__':
    success = main()
    sys.exit(0 if success else 1)
