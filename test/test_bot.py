#!/usr/bin/env python3
"""
Bot 測試腳本
用於檢查 bot.py 是否能正常啟動和加載所有 cogs
"""

import os
import sys
import asyncio
import logging

# 設置測試環境
def setup_test_environment():
    # 確保我們在正確的目錄
    script_dir = os.path.dirname(os.path.abspath(__file__))
    bot_dir = os.path.join(script_dir, 'bot')
    
    if not os.path.exists(bot_dir):
        print(f"錯誤: 找不到 bot 目錄 {bot_dir}")
        return False
        
    # 切換到 bot 目錄
    os.chdir(bot_dir)
    
    # 添加專案根目錄到 Python 路徑
    if script_dir not in sys.path:
        sys.path.insert(0, script_dir)
    
    return True

# 測試 imports
def test_imports():
    print("測試模組導入...")
    
    try:
        import discord
        print("✓ discord.py 導入成功")
    except ImportError as e:
        print(f"✗ discord.py 導入失敗: {e}")
        return False
    
    try:
        from config import Config
        print("✓ config 導入成功")
    except ImportError as e:
        print(f"✗ config 導入失敗: {e}")
        return False
    
    try:
        import shared_config
        print("✓ shared_config 導入成功")
    except ImportError as e:
        print(f"✗ shared_config 導入失敗: {e}")
        return False
    
    return True

# 測試路徑
def test_paths():
    print("\n測試路徑設置...")
    
    # 檢查專案根目錄
    script_dir = os.path.dirname(os.path.abspath(__file__))
    project_root = script_dir  # 腳本就在專案根目錄
    print(f"專案根目錄: {project_root}")
    
    # 檢查 Userfile 目錄
    userfile_dir = os.path.join(project_root, 'Userfile')
    if os.path.exists(userfile_dir):
        print("✓ Userfile 目錄存在")
    else:
        print(f"✗ Userfile 目錄不存在: {userfile_dir}")
        # 創建目錄
        os.makedirs(userfile_dir, exist_ok=True)
        print("✓ 已創建 Userfile 目錄")
    
    # 檢查 cogs 目錄
    cogs_dir = os.path.join(project_root, 'bot', 'cogs')
    if os.path.exists(cogs_dir):
        print("✓ bot/cogs 目錄存在")
        cog_files = [f for f in os.listdir(cogs_dir) if f.endswith('.py')]
        print(f"  找到 {len(cog_files)} 個 cog 檔案: {cog_files}")
    else:
        print(f"✗ bot/cogs 目錄不存在: {cogs_dir}")
    
    return True

# 測試 cogs 導入
def test_cog_imports():
    print("\n測試 cogs 導入...")
    
    # 測試根目錄的 cogs
    root_cogs = ['account_cog', 'voice_room_management']
    for cog in root_cogs:
        try:
            __import__(cog)
            print(f"✓ {cog} 導入成功")
        except ImportError as e:
            print(f"✗ {cog} 導入失敗: {e}")
        except Exception as e:
            print(f"⚠ {cog} 導入時有錯誤: {e}")
    
    # 測試 bot/cogs 目錄的 cogs
    bot_cogs = [
        'cogs.chat_cog',
        'cogs.user_info_cog', 
        'cogs.report_cog',
        'cogs.help_cog'
    ]
    
    for cog in bot_cogs:
        try:
            __import__(cog)
            print(f"✓ {cog} 導入成功")
        except ImportError as e:
            print(f"✗ {cog} 導入失敗: {e}")
        except Exception as e:
            print(f"⚠ {cog} 導入時有錯誤: {e}")

def main():
    print("=== Bot 測試腳本 ===")
    
    if not setup_test_environment():
        return 1
    
    if not test_imports():
        print("\n基本模組導入失敗，請檢查依賴項")
        return 1
    
    test_paths()
    test_cog_imports()
    
    print("\n=== 測試完成 ===")
    print("如果看到很多 ✓，說明大部分配置正確")
    print("如果有 ✗ 錯誤，請根據錯誤訊息修正問題")
    
    return 0

if __name__ == "__main__":
    sys.exit(main())
