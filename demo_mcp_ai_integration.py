#!/usr/bin/env python3
"""
展示 MCP Server 與 AI 系統整合的範例
這個腳本展示了 AI 如何使用 MCP Server 來回答關於機器人、網站和社群的問題
"""

import asyncio
import json
import os
import sys

# Add project root to sys.path
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

async def demonstrate_ai_mcp_integration():
    """展示 AI 與 MCP Server 的整合"""
    
    print("=== 聊天咖啡廳 MCP Server 整合展示 ===")
    print("這個展示說明了 AI 如何使用 MCP Server 來回答用戶關於機器人、網站和社群的問題。")
    print()
    
    try:
        from bot.mcp_server import get_mcp_server
        mcp_server = get_mcp_server()
        print("✅ MCP Server 已啟動並準備就緒")
        
        # 模擬 AI 處理不同類型的用戶問題
        scenarios = [
            {
                "user_question": "這個機器人有什麼功能？",
                "mcp_tool": "mcp_get_bot_stats",
                "description": "用戶詢問機器人功能時，AI 會調用 MCP 工具獲取最新的機器人資訊"
            },
            {
                "user_question": "怎麼使用語音頻道相關的指令？",
                "mcp_tool": "mcp_search_commands", 
                "mcp_args": {"query": "語音"},
                "description": "用戶詢問特定功能指令時，AI 會搜索相關指令"
            },
            {
                "user_question": "聊天咖啡廳的官方網站在哪裡？",
                "mcp_tool": "mcp_get_website_info",
                "description": "用戶詢問網站資訊時，AI 會獲取最新的網站和社群資訊"
            },
            {
                "user_question": "這個 Discord 伺服器有多少人？",
                "mcp_tool": "mcp_get_server_status",
                "description": "用戶詢問伺服器狀態時，AI 會獲取即時的伺服器統計資料"
            }
        ]
        
        print("\n=== AI 回答用戶問題的流程展示 ===")
        
        for i, scenario in enumerate(scenarios, 1):
            print(f"\n{i}. 場景: 用戶問題")
            print(f"   用戶: 「{scenario['user_question']}」")
            print(f"   AI 思考: {scenario['description']}")
            print(f"   AI 調用: {scenario['mcp_tool']}({scenario.get('mcp_args', {})})")
            
            # 實際調用 MCP 工具
            try:
                if scenario['mcp_tool'] == 'mcp_get_bot_stats':
                    result = await mcp_server._get_bot_stats()
                    print(f"   MCP 返回: 機器人狀態 = {result['status']}")
                    
                elif scenario['mcp_tool'] == 'mcp_search_commands':
                    result = await mcp_server._search_commands(scenario['mcp_args']['query'])
                    print(f"   MCP 返回: 找到 {result['total_found']} 個相關指令")
                    
                elif scenario['mcp_tool'] == 'mcp_get_website_info':
                    result = await mcp_server._get_website_info()
                    website_url = result['官方網站']['網址']
                    print(f"   MCP 返回: 官方網站 = {website_url}")
                    
                elif scenario['mcp_tool'] == 'mcp_get_server_status':
                    result = await mcp_server._get_server_status("541557358048837654")
                    print(f"   MCP 返回: 伺服器狀態 = {result['status']}")
                    
                print("   AI 回覆: 基於 MCP 資料生成自然語言回應給用戶")
                
            except Exception as e:
                print(f"   ❌ MCP 調用失敗: {e}")
        
        print("\n=== 實際整合效果 ===")
        print("當用戶在 Discord 中 @ 機器人並提問時：")
        print("1. AI Chat Cog 接收用戶訊息")
        print("2. AI 分析問題類型，決定是否需要調用 MCP 工具")
        print("3. AI 使用工具語法調用 MCP 工具：[[call: mcp_get_server_status {}]]")
        print("4. MCP Server 返回結構化資料")
        print("5. AI 將資料整合成自然的中文回應")
        print("6. 機器人發送格式化的回應給用戶")
        
        print("\n=== 新增的 AI 工具能力 ===")
        available_tools = [
            "mcp_get_server_status() - 獲取 Discord 伺服器即時狀態和統計",
            "mcp_get_bot_stats() - 獲取機器人運行狀態和性能指標", 
            "mcp_search_commands(query) - 根據關鍵字搜索相關指令",
            "mcp_get_website_info() - 獲取官網、後台、API 等完整資訊"
        ]
        
        for tool in available_tools:
            print(f"  ✅ {tool}")
            
        print("\n🎉 MCP Server 整合完成！")
        print("AI 現在可以提供關於機器人、網站和社群的即時、準確資訊了。")
        
    except ImportError as e:
        print(f"❌ 模組載入失敗: {e}")
        print("請確保已安裝 mcp 套件：pip install mcp")
        
    except Exception as e:
        print(f"❌ 展示過程發生錯誤: {e}")

async def show_mcp_resources():
    """展示 MCP Server 提供的資源"""
    print("\n=== MCP Server 提供的資源 ===")
    
    try:
        from bot.mcp_server import get_mcp_server
        mcp_server = get_mcp_server()
        
        resources = [
            {
                "uri": "coffee-bot://info/general",
                "name": "機器人基本資訊",
                "content_preview": await mcp_server._get_bot_general_info()
            },
            {
                "uri": "coffee-bot://info/commands", 
                "name": "機器人指令列表",
                "content_preview": {"command_categories": len(await mcp_server._get_bot_commands())}
            },
            {
                "uri": "coffee-bot://info/community",
                "name": "社群資訊",
                "content_preview": await mcp_server._get_community_info()
            },
            {
                "uri": "coffee-bot://info/features",
                "name": "功能特色", 
                "content_preview": await mcp_server._get_features_info()
            }
        ]
        
        for resource in resources:
            print(f"\n📋 資源: {resource['name']}")
            print(f"   URI: {resource['uri']}")
            if isinstance(resource['content_preview'], dict):
                if 'name' in resource['content_preview']:
                    print(f"   內容: {resource['content_preview']['name']}")
                elif 'command_categories' in resource['content_preview']:
                    print(f"   內容: {resource['content_preview']['command_categories']} 個指令分類")
                elif '社群名稱' in resource['content_preview']:
                    print(f"   內容: {resource['content_preview']['社群名稱']} 社群資訊")
                else:
                    print(f"   內容: 結構化資料 ({len(resource['content_preview'])} 項目)")
        
        print(f"\n✅ 總共提供 {len(resources)} 個資源供 AI 查詢使用")
        
    except Exception as e:
        print(f"❌ 資源展示失敗: {e}")

async def main():
    """主展示函數"""
    await demonstrate_ai_mcp_integration()
    await show_mcp_resources()

if __name__ == "__main__":
    asyncio.run(main())