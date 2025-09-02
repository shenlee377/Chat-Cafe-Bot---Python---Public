#!/usr/bin/env python3
"""
測試 MCP Server 整合功能
"""

import asyncio
import json
import os
import sys

# Add project root to sys.path
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

async def test_mcp_server():
    """測試 MCP Server 基本功能"""
    try:
        from bot.mcp_server import get_mcp_server
        
        print("=== 測試 MCP Server 整合 ===")
        
        # 獲取 MCP server 實例
        mcp_server = get_mcp_server()
        print("✅ MCP Server 實例創建成功")
        
        # 測試各個功能
        print("\n1. 測試機器人基本資訊:")
        general_info = await mcp_server._get_bot_general_info()
        print(f"機器人名稱: {general_info['name']}")
        print(f"版本: {general_info['version']}")
        print(f"AI 模型: {general_info['ai_features']['model']}")
        
        print("\n2. 測試指令搜索功能:")
        search_result = await mcp_server._search_commands("語音")
        print(f"搜索 '語音' 找到 {search_result['total_found']} 個相關指令")
        for category, commands in search_result['results'].items():
            print(f"  {category}: {list(commands.keys())}")
            
        print("\n3. 測試社群資訊:")
        community_info = await mcp_server._get_community_info()
        print(f"Discord 伺服器: {community_info['Discord伺服器']['邀請連結']}")
        print(f"官方網站: {community_info['官方網站']['網址']}")
        
        print("\n4. 測試網站資訊:")
        website_info = await mcp_server._get_website_info()
        print(f"管理後台: {website_info['管理後台']['網址']}")
        print(f"支援支付平台: {website_info['支付整合']['支援平台']}")
        
        print("\n5. 測試機器人統計:")
        bot_stats = await mcp_server._get_bot_stats()
        print(f"機器人狀態: {bot_stats['status']}")
        
        print("\n✅ 所有 MCP Server 功能測試完成!")
        
    except ImportError as e:
        print(f"❌ 導入錯誤: {e}")
        return False
    except Exception as e:
        print(f"❌ 測試失敗: {e}")
        return False
    
    return True

async def test_ai_integration():
    """測試 AI 整合"""
    try:
        print("\n=== 測試 AI 整合 ===")
        
        # 測試 AI chat cog 是否可以載入 MCP 功能
        from bot.cogs.ai_chat_cog import AIChatCog
        
        # 創建一個虛擬的 bot 實例用於測試
        class MockBot:
            def __init__(self):
                self.latency = 0.05
                self.guilds = []
        
        mock_bot = MockBot()
        ai_cog = AIChatCog(mock_bot)
        
        print("✅ AI Chat Cog 實例創建成功")
        
        # 測試工具載入
        tools = ai_cog._tools()
        mcp_tools = [name for name in tools.keys() if name.startswith('mcp_')]
        
        if mcp_tools:
            print(f"✅ 找到 {len(mcp_tools)} 個 MCP 工具:")
            for tool in mcp_tools:
                print(f"  - {tool}")
        else:
            print("⚠️  未找到 MCP 工具 (可能是預期行為)")
        
        print("✅ AI 整合測試完成!")
        
    except Exception as e:
        print(f"❌ AI 整合測試失敗: {e}")
        return False
        
    return True

async def main():
    """主測試函數"""
    print("開始測試 MCP Server 整合功能...\n")
    
    # 測試 MCP server
    mcp_success = await test_mcp_server()
    
    # 測試 AI 整合
    ai_success = await test_ai_integration()
    
    print(f"\n=== 測試總結 ===")
    print(f"MCP Server 功能: {'✅ 通過' if mcp_success else '❌ 失敗'}")
    print(f"AI 整合功能: {'✅ 通過' if ai_success else '❌ 失敗'}")
    
    if mcp_success and ai_success:
        print("\n🎉 所有測試都通過了! MCP Server 整合功能正常運作。")
        print("\n現在 AI 可以通過以下方式獲取機器人資訊:")
        print("- mcp_get_server_status() - 獲取伺服器狀態")
        print("- mcp_get_bot_stats() - 獲取機器人統計") 
        print("- mcp_search_commands(query) - 搜索指令")
        print("- mcp_get_website_info() - 獲取網站資訊")
    else:
        print("\n⚠️  部分測試失敗，請檢查錯誤訊息。")

if __name__ == "__main__":
    asyncio.run(main())