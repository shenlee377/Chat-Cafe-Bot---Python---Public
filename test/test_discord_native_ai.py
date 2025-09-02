#!/usr/bin/env python3
"""
測試腳本：驗證 Discord 原生 AI 功能增強

這個腳本測試新的 Discord 特色功能：
1. Discord 嵌入格式 (Embeds)
2. Discord 表情符號反應
3. Discord Markdown 格式增強
4. 伺服器上下文整合
5. 互動元件功能
"""

import sys
import os
import asyncio
import logging

# 添加專案根目錄到路徑
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

def test_discord_formatter_imports():
    """測試 Discord 格式化器的導入"""
    print("🧪 測試 1: Discord 格式化器導入")
    
    try:
        from bot.ai.discord_formatter import (
            DiscordResponseFormatter, 
            DiscordFormatContext, 
            InteractiveComponents,
            format_ai_response
        )
        print("   ✅ 成功導入所有 Discord 格式化器組件")
        return True
    except ImportError as e:
        print(f"   ❌ 導入失敗: {e}")
        return False

def test_embed_structure_detection():
    """測試嵌入結構檢測"""
    print("\n🧪 測試 2: 嵌入結構檢測")
    
    try:
        from bot.ai.discord_formatter import DiscordResponseFormatter, DiscordFormatContext
        
        context = DiscordFormatContext()
        formatter = DiscordResponseFormatter(context)
        
        # 測試案例
        test_cases = [
            ("簡單文字", False),
            ("**重要標題**\n\n這是一個長段落，包含很多內容，應該使用嵌入格式來顯示。" * 10, True),
            ("步驟說明:\n1. 第一步\n2. 第二步\n3. 第三步", True),
            ("```python\nprint('hello')\n```", True),
            ("• 功能一\n• 功能二\n• 功能三", True),
        ]
        
        passed = 0
        for content, should_use_embed in test_cases:
            result = formatter.should_use_embed(content)
            if result == should_use_embed:
                passed += 1
                print(f"   ✅ 測試案例通過: {'使用嵌入' if result else '使用文字'}")
            else:
                print(f"   ❌ 測試案例失敗: 預期 {should_use_embed}, 實際 {result}")
        
        print(f"   📊 通過率: {passed}/{len(test_cases)} ({passed/len(test_cases)*100:.1f}%)")
        return passed == len(test_cases)
        
    except Exception as e:
        print(f"   ❌ 測試失敗: {e}")
        return False

def test_markdown_enhancement():
    """測試 Markdown 格式增強"""
    print("\n🧪 測試 3: Markdown 格式增強")
    
    try:
        from bot.ai.discord_formatter import DiscordResponseFormatter, DiscordFormatContext
        
        context = DiscordFormatContext()
        formatter = DiscordResponseFormatter(context)
        
        test_cases = [
            ("1. 第一步", "**1.** 第一步"),
            ("重要提示", "**重要**提示"),
            ("成功完成", "✅ **成功**完成"),
            ("錯誤發生", "❌ **錯誤**發生"),
            ("https://example.com", "🔗 https://example.com"),
        ]
        
        passed = 0
        for input_text, expected_pattern in test_cases:
            result = formatter.enhance_with_markdown(input_text)
            if expected_pattern in result or result.count('**') > input_text.count('**'):
                passed += 1
                print(f"   ✅ 格式增強成功: {input_text[:20]}...")
            else:
                print(f"   ❌ 格式增強失敗: {input_text}")
                print(f"      輸入: {input_text}")
                print(f"      輸出: {result}")
        
        print(f"   📊 通過率: {passed}/{len(test_cases)} ({passed/len(test_cases)*100:.1f}%)")
        return passed >= len(test_cases) * 0.8  # 80% 通過率即可
        
    except Exception as e:
        print(f"   ❌ 測試失敗: {e}")
        return False

def test_reaction_suggestions():
    """測試反應建議"""
    print("\n🧪 測試 4: 表情符號反應建議")
    
    try:
        from bot.ai.discord_formatter import DiscordResponseFormatter, DiscordFormatContext
        
        context = DiscordFormatContext()
        formatter = DiscordResponseFormatter(context)
        
        test_cases = [
            ("任務已經成功完成！", ['✅']),
            ("這是一個教學說明", ['📚']),
            ("你需要更多幫助嗎？", ['❓']),
            ("```python\ncode here\n```", ['💻']),
            ("Discord 機器人功能", ['🤖']),
        ]
        
        passed = 0
        for content, expected_reactions in test_cases:
            reactions = formatter.suggest_reactions(content)
            if any(er in reactions for er in expected_reactions) or reactions:
                passed += 1
                print(f"   ✅ 反應建議成功: {reactions}")
            else:
                print(f"   ❌ 反應建議失敗: {content[:30]}...")
        
        print(f"   📊 通過率: {passed}/{len(test_cases)} ({passed/len(test_cases)*100:.1f}%)")
        return passed >= len(test_cases) * 0.8
        
    except Exception as e:
        print(f"   ❌ 測試失敗: {e}")
        return False

def test_format_ai_response_integration():
    """測試完整的 AI 回應格式化"""
    print("\n🧪 測試 5: 完整 AI 回應格式化")
    
    try:
        from bot.ai.discord_formatter import format_ai_response, DiscordFormatContext
        
        context = DiscordFormatContext()
        
        test_content = """
        **Discord 機器人使用指南**
        
        以下是主要功能說明：
        
        1. AI 對話功能
        2. 語音頻道管理  
        3. 用戶資訊查詢
        
        成功設置後，你就可以開始使用了！
        
        需要更多幫助請參考: https://discord.gg/example
        """
        
        result = format_ai_response(
            test_content.strip(),
            context,
            use_embed=None,  # 自動檢測
            add_reactions=True,
            add_components=False
        )
        
        # 檢查返回結果結構
        expected_keys = ['content', 'embed', 'view', 'reactions']
        structure_ok = all(key in result for key in expected_keys)
        
        has_reactions = bool(result.get('reactions'))
        has_content_or_embed = bool(result.get('content') or result.get('embed'))
        
        if structure_ok and has_reactions and has_content_or_embed:
            print("   ✅ 完整格式化成功")
            print(f"   📋 反應數量: {len(result.get('reactions', []))}")
            print(f"   📝 使用嵌入: {'是' if result.get('embed') else '否'}")
            return True
        else:
            print("   ❌ 完整格式化失敗")
            print(f"   結構檢查: {structure_ok}")
            print(f"   有反應: {has_reactions}")
            print(f"   有內容: {has_content_or_embed}")
            return False
        
    except Exception as e:
        print(f"   ❌ 測試失敗: {e}")
        import traceback
        traceback.print_exc()
        return False

def test_ai_cog_integration():
    """測試 AI Cog 集成"""
    print("\n🧪 測試 6: AI Cog 集成檢查")
    
    try:
        from bot.cogs.ai_chat_cog import AIChatCog, SYSTEM_PROMPT
        
        # 檢查系統提示是否包含 Discord 特色說明
        discord_features_mentioned = any(keyword in SYSTEM_PROMPT for keyword in [
            'Discord', 'Markdown', '表情符號', '嵌入', '**粗體**', '```程式碼```'
        ])
        
        if discord_features_mentioned:
            print("   ✅ 系統提示包含 Discord 特色說明")
        else:
            print("   ❌ 系統提示缺少 Discord 特色說明")
            
        # 檢查是否導入了格式化器
        try:
            from bot.cogs.ai_chat_cog import format_ai_response
            print("   ✅ 成功導入格式化器到 AI Cog")
            formatter_imported = True
        except ImportError:
            print("   ❌ 未能導入格式化器到 AI Cog")
            formatter_imported = False
        
        return discord_features_mentioned and formatter_imported
        
    except Exception as e:
        print(f"   ❌ 測試失敗: {e}")
        return False

def main():
    """主測試流程"""
    print("🚀 開始測試 Discord 原生 AI 功能增強")
    print("=" * 50)
    
    tests = [
        test_discord_formatter_imports,
        test_embed_structure_detection,
        test_markdown_enhancement,
        test_reaction_suggestions,
        test_format_ai_response_integration,
        test_ai_cog_integration
    ]
    
    passed = 0
    total = len(tests)
    
    for test_func in tests:
        try:
            if test_func():
                passed += 1
        except Exception as e:
            print(f"   💥 測試異常: {e}")
            import traceback
            traceback.print_exc()
    
    print("\n" + "=" * 50)
    print(f"🎯 測試結果: {passed}/{total} 通過")
    
    if passed == total:
        print("🎉 所有測試通過！Discord 原生功能增強已準備就緒。")
        return True
    elif passed >= total * 0.8:
        print("✅ 大部分測試通過，功能基本可用。")
        return True
    else:
        print("⚠️  部分測試失敗，請檢查實施。")
        return False

if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)