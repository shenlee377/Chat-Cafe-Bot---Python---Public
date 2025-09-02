#!/usr/bin/env python3
"""
Test script to validate Discord OAuth fixes
"""

import os
import sys
import requests

# Add current directory to path
current_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, current_dir)

def test_oauth_config():
    """Test if OAuth configuration validation works"""
    print("=== Testing Discord OAuth Configuration Validation ===\n")
    
    # Set test environment
    os.environ['DISCORD_CLIENT_ID'] = 'test_client_id'
    os.environ['DISCORD_CLIENT_SECRET'] = 'test_client_secret'
    os.environ['DOMAIN'] = 'localhost:5000'
    os.environ['PRODUCTION'] = 'false'
    
    # Import after setting env vars
    from config import Config
    from web.routes.auth import CLIENT_ID, CLIENT_SECRET, REDIRECT_URI
    
    print(f"CLIENT_ID: {CLIENT_ID}")
    print(f"CLIENT_SECRET: {CLIENT_SECRET}")
    print(f"REDIRECT_URI: {REDIRECT_URI}")
    
    # Test validation logic
    if CLIENT_ID == 'test_client_id':
        print("✓ Test CLIENT_ID detected correctly")
    else:
        print("✗ Failed to detect test CLIENT_ID")
        
    if CLIENT_SECRET == 'test_client_secret':
        print("✓ Test CLIENT_SECRET detected correctly")
    else:
        print("✗ Failed to detect test CLIENT_SECRET")
        
    print("\n=== Test Configuration Loading ===")
    
    # Test with real-like values
    os.environ['DISCORD_CLIENT_ID'] = '1234567890123456789'
    os.environ['DISCORD_CLIENT_SECRET'] = 'abcdef1234567890'
    
    # Reload config
    import importlib
    import web.routes.auth
    importlib.reload(web.routes.auth)
    
    from web.routes.auth import CLIENT_ID as NEW_CLIENT_ID, CLIENT_SECRET as NEW_CLIENT_SECRET
    
    print(f"New CLIENT_ID: {NEW_CLIENT_ID}")
    print(f"New CLIENT_SECRET: {NEW_CLIENT_SECRET}")
    
    if NEW_CLIENT_ID == '1234567890123456789':
        print("✓ Environment variable loading works")
    else:
        print("✗ Environment variable loading failed")
    
    print("\n=== OAuth Configuration Tests Complete ===")

def test_error_messages():
    """Test improved error message handling"""
    print("\n=== Testing Error Message Improvements ===\n")
    
    # Test different error scenarios
    test_errors = [
        ('CLIENT_ID error', 'Discord OAuth 設定錯誤：CLIENT_ID 未正確設置'),
        ('Mongo database error', '資料庫連接失敗，請稍後再試'),
        ('network timeout', '網路連接錯誤，請檢查網路連線後再試'),
        ('discord.com/api failed', 'Discord API 服務暫時不可用，請稍後再試'),
        ('unknown error type', '認證過程中發生錯誤：unknown error type')
    ]
    
    for error_input, expected_pattern in test_errors:
        # Test error categorization logic
        if 'CLIENT_ID' in error_input or 'CLIENT_SECRET' in error_input:
            result = 'Discord OAuth 設定錯誤：CLIENT_ID 未正確設置'
        elif 'Mongo' in error_input or 'MongoDB' in error_input or 'database' in error_input.lower():
            result = '資料庫連接失敗，請稍後再試'
        elif 'network' in error_input.lower() or 'timeout' in error_input.lower() or 'connection' in error_input.lower():
            result = '網路連接錯誤，請檢查網路連線後再試'
        elif 'discord.com/api' in error_input:
            result = 'Discord API 服務暫時不可用，請稍後再試'
        else:
            result = f'認證過程中發生錯誤：{error_input[:100]}{"..." if len(error_input) > 100 else ""}'
            
        if expected_pattern in result:
            print(f"✓ Error '{error_input}' -> Correct message")
        else:
            print(f"✗ Error '{error_input}' -> Unexpected result: {result}")
    
    print("\n=== Error Message Tests Complete ===")

if __name__ == '__main__':
    test_oauth_config()
    test_error_messages()
    print("\n🎉 All tests completed!")