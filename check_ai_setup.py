#!/usr/bin/env python3
"""AI 設定檢查（Cloudflare 專用）"""

import os
import sys


def main() -> None:
    print("=== AI 設定檢查 ===")
    account_id = os.environ.get("CLOUDFLARE_ACCOUNT_ID")
    api_token = os.environ.get("CLOUDFLARE_API_TOKEN")

    if not account_id or not api_token:
        print("Cloudflare 憑證: ❌ 未設定")
    else:
        print("Cloudflare 憑證: ✅ 已設定")

    try:
        from bot.ai import get_cf_ai_client
        from bot.ai.cloudflare_workers_ai import WorkersAIClient

        client = get_cf_ai_client()
        if isinstance(client, WorkersAIClient):
            print("AI 客戶端: ☁️ Cloudflare Workers AI")
        else:
            print(f"AI 客戶端: {type(client).__name__}")
    except Exception as e:
        print(f"AI 客戶端初始化失敗: {e}")
        if not account_id or not api_token:
            print("提示: 請設定 CLOUDFLARE_ACCOUNT_ID / CLOUDFLARE_API_TOKEN 後重試。")
        sys.exit(1)

    print("\n設定步驟（本地）：")
    print("  PowerShell（僅作用於目前視窗）:")
    print("    $env:CLOUDFLARE_ACCOUNT_ID='你的帳號'")
    print("    $env:CLOUDFLARE_API_TOKEN='你的Token'")
    print("\nRailway：請在專案變數頁面新增 CLOUDFLARE_ACCOUNT_ID / CLOUDFLARE_API_TOKEN")


if __name__ == "__main__":
    main()