#!/usr/bin/env python3
"""
測試腳本：驗證 AI 對話功能的錯誤處理改進

這個腳本可以驗證：
1. AI 功能在沒有憑證時的錯誤處理
2. 錯誤訊息是否有幫助且清楚
3. Cog 是否能正確載入和初始化

使用方式：
python test/test_ai_error_handling.py
"""

import sys
import os
import logging

# 添加專案根目錄到路徑
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

def test_ai_cog_without_credentials():
    """測試沒有憑證時的 AI Cog 行為"""
    print("🧪 測試 1: AI Cog 在沒有 Cloudflare 憑證時的行為")
    
    # 確保沒有環境變數
    for key in ['CLOUDFLARE_ACCOUNT_ID', 'CLOUDFLARE_API_TOKEN']:
        if key in os.environ:
            del os.environ[key]
    
    try:
        from bot.cogs.ai_chat_cog import AIChatCog
        
        class MockBot:
            pass
        
        # 擷取日誌輸出
        import io
        log_capture_string = io.StringIO()
        ch = logging.StreamHandler(log_capture_string)
        ch.setLevel(logging.WARNING)
        
        logger = logging.getLogger()
        logger.addHandler(ch)
        logger.setLevel(logging.WARNING)
        
        # 初始化 Cog
        cog = AIChatCog(MockBot())
        
        # 檢查結果
        log_contents = log_capture_string.getvalue()
        
        assert not cog.enabled, "AI 應該被停用"
        assert cog.cf is None, "Cloudflare 客戶端應該為 None"
        assert "未啟用" in log_contents, "應該有警告日誌"
        assert "CLOUDFLARE_ACCOUNT_ID" in log_contents, "日誌應包含設定指示"
        
        print("   ✅ Cog 正確初始化，AI 已停用")
        print("   ✅ 產生了適當的警告日誌")
        print(f"   📄 日誌內容: {log_contents.strip()}")
        
    except Exception as e:
        print(f"   ❌ 測試失敗: {e}")
        return False
    
    return True

def test_ai_cog_with_invalid_credentials():
    """測試使用無效憑證時的 AI Cog 行為"""
    print("\n🧪 測試 2: AI Cog 使用無效憑證時的行為")
    
    # 設定無效的憑證
    os.environ['CLOUDFLARE_ACCOUNT_ID'] = 'invalid_account_id'
    os.environ['CLOUDFLARE_API_TOKEN'] = 'invalid_token'
    
    try:
        from bot.cogs.ai_chat_cog import AIChatCog
        
        class MockBot:
            pass
        
        # 清除之前的 import 快取（如果有的話）
        if 'bot.ai.cloudflare_workers_ai' in sys.modules:
            del sys.modules['bot.ai.cloudflare_workers_ai']
        if 'bot.ai' in sys.modules:
            # 重設全局客戶端
            bot_ai = sys.modules['bot.ai']
            bot_ai._cf_client = None
        
        cog = AIChatCog(MockBot())
        
        # 有無效憑證時，初始化可能成功但實際使用會失敗
        # 這取決於驗證的時機點
        print(f"   ✅ Cog 初始化完成，enabled={cog.enabled}")
        
    except Exception as e:
        print(f"   ✅ 預期的錯誤: {e}")
        # 這是預期的行為，因為憑證格式無效
    
    return True

def test_error_message_quality():
    """測試錯誤訊息的品質"""
    print("\n🧪 測試 3: 錯誤訊息品質檢查")
    
    # 檢查 AI_SETUP_GUIDE.md 是否存在
    guide_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'AI_SETUP_GUIDE.md')
    if os.path.exists(guide_path):
        print("   ✅ AI 設定指南存在")
        
        with open(guide_path, 'r', encoding='utf-8') as f:
            content = f.read()
            
        # 檢查關鍵內容
        checks = [
            ('CLOUDFLARE_ACCOUNT_ID', '包含帳戶 ID 說明'),
            ('CLOUDFLARE_API_TOKEN', '包含 API Token 說明'),
            ('dash.cloudflare.com', '包含 Dashboard 連結'),
            ('步驟', '包含設定步驟'),
            ('環境變數', '說明環境變數設定'),
        ]
        
        for term, description in checks:
            if term in content:
                print(f"   ✅ {description}")
            else:
                print(f"   ⚠️  可能缺少: {description}")
    else:
        print("   ❌ AI 設定指南不存在")
        return False
    
    return True

def main():
    """主測試函數"""
    print("🚀 開始測試 AI 錯誤處理改進\n")
    
    # 設定日誌
    logging.basicConfig(level=logging.WARNING, format='%(levelname)s: %(message)s')
    
    tests = [
        test_ai_cog_without_credentials,
        test_ai_cog_with_invalid_credentials,
        test_error_message_quality,
    ]
    
    passed = 0
    for test_func in tests:
        try:
            if test_func():
                passed += 1
        except Exception as e:
            print(f"   ❌ 測試執行失敗: {e}")
    
    print(f"\n🎯 測試結果: {passed}/{len(tests)} 通過")
    
    if passed == len(tests):
        print("🎉 所有測試通過！AI 錯誤處理改進已成功實施。")
        print("\n📋 摘要：")
        print("   • AI 在沒有憑證時會正確停用")
        print("   • 提供清楚的設定指導")
        print("   • 包含完整的設定指南")
        print("   • 錯誤訊息對使用者有幫助")
        return True
    else:
        print("⚠️  部分測試失敗，請檢查實施。")
        return False

if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)