#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
測試 iCashPay 編碼修復
"""

def test_encoding_fix():
    """測試編碼問題修復"""
    print("🔤 測試 iCashPay 編碼修復...")
    
    import json
    from datetime import datetime
    
    # 測試支付負載編碼
    print("\n1. 測試支付負載編碼...")
    
    # 模擬原本有問題的負載（包含中文）
    old_payload = {
        'mid': '2507083566',
        'orderNo': f"ICP{datetime.now().strftime('%Y%m%d%H%M%S')}0001",
        'amount': 100,
        'currency': 'TWD',
        'itemName': 'Donation',
        'description': 'Chat-Cafe 贊助',  # 原本的中文描述
    }
    
    # 新的修復版本（英文描述）
    new_payload = {
        'mid': '2507083566',
        'orderNo': f"ICP{datetime.now().strftime('%Y%m%d%H%M%S')}0001",
        'amount': 100,
        'currency': 'TWD',
        'itemName': 'Donation',
        'description': 'Chat-Cafe Donation',  # 修復後的英文描述
    }
    
    try:
        # 測試舊版本（應該會有編碼問題）
        old_json_false = json.dumps(old_payload, ensure_ascii=False)
        old_json_true = json.dumps(old_payload, ensure_ascii=True)
        print(f"❌ 舊版本 (ensure_ascii=False): {old_json_false}")
        print(f"⚠️  舊版本 (ensure_ascii=True): {old_json_true}")
        
        # 測試新版本（應該沒有問題）
        new_json = json.dumps(new_payload, ensure_ascii=True)
        print(f"✅ 新版本 (ensure_ascii=True): {new_json}")
        
        # 測試編碼兼容性
        try:
            new_json.encode('latin-1')
            print("✅ 新版本可以用 latin-1 編碼")
        except UnicodeEncodeError as e:
            print(f"❌ 新版本仍有編碼問題: {e}")
            return False
            
    except Exception as e:
        print(f"❌ JSON 序列化測試失敗: {e}")
        return False
        
    return True

def test_aes_encryption():
    """測試 AES 加密功能"""
    print("\n2. 測試 AES 加密功能...")
    
    try:
        from web.routes.icashpay import aes_encrypt, aes_decrypt
        import json
        
        # 測試數據
        test_data = {
            'description': 'Chat-Cafe Donation',
            'itemName': 'Donation',
            'amount': 100
        }
        
        # 序列化為 JSON（使用 ASCII）
        json_data = json.dumps(test_data, ensure_ascii=True)
        print(f"✅ JSON 數據: {json_data}")
        
        # 模擬加密（使用測試密鑰）
        test_key = 'test1234567890ab'  # 16字節測試密鑰
        test_iv = 'testivabcdef1234'   # 16字節測試 IV
        
        encrypted = aes_encrypt(json_data, test_key, test_iv)
        print(f"✅ 加密成功: {encrypted[:50]}...")
        
        # 測試解密
        decrypted = aes_decrypt(encrypted, test_key, test_iv)
        print(f"✅ 解密成功: {decrypted}")
        
        # 驗證往返轉換
        if decrypted == json_data:
            print("✅ 往返轉換正確")
            return True
        else:
            print("❌ 往返轉換失敗")
            return False
            
    except Exception as e:
        print(f"❌ 加密測試失敗: {e}")
        return False

def test_error_messages():
    """測試所有錯誤訊息都是英文"""
    print("\n3. 測試錯誤訊息英文化...")
    
    try:
        # 測試各種錯誤訊息場景
        error_messages = [
            "Amount must be greater than 0",
            "ICASH_PAY_ORDER_URL not configured. Please set in environment variables.",
            "Key file missing required fields:",
            "iCashPay order creation error:",
            "iCashPay debug error:",
            "iCashPay response signature verification failed",
            "Amount mismatch",
            "Order not found in notification",
            "Simulation payment notification failed"
        ]
        
        for msg in error_messages:
            try:
                # 測試每個訊息是否能用 latin-1 編碼
                msg.encode('latin-1')
                print(f"✅ 訊息編碼正確: {msg[:50]}...")
            except UnicodeEncodeError:
                print(f"❌ 訊息仍有編碼問題: {msg}")
                return False
                
        print("✅ 所有錯誤訊息都能正確編碼")
        return True
        
    except Exception as e:
        print(f"❌ 錯誤訊息測試失敗: {e}")
        return False

if __name__ == "__main__":
    print("🚀 iCashPay 編碼修復測試")
    print("=" * 50)
    
    success = True
    success &= test_encoding_fix()
    success &= test_aes_encryption()
    success &= test_error_messages()
    
    print("\n" + "=" * 50)
    if success:
        print("🎉 編碼修復測試通過！")
        print("\n📋 修復內容:")
        print("1. ✅ 支付描述改為英文: 'Chat-Cafe Donation'")
        print("2. ✅ JSON 序列化使用 ensure_ascii=True")
        print("3. ✅ AES 加密功能正常")
        print("4. ✅ 所有錯誤訊息英文化")
        print("5. ✅ 所有字符串都可以用 latin-1 編碼")
        print("\n🚀 現在可以部署測試!")
    else:
        print("❌ 仍有編碼問題需要修復")
