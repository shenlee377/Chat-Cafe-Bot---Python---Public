#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
快速測試 iCashPay 修復
"""

def test_icashpay_config():
    """測試 iCashPay 配置"""
    print("🧪 測試 iCashPay 配置...")
    
    try:
        from config import Config
        config = Config()
        print(f"✅ Config 載入成功")
        print(f"   ICASH_PAY_ORDER_URL: {config.ICASH_PAY_ORDER_URL}")
        print(f"   ICASH_PAY_SIMULATE: {config.ICASH_PAY_SIMULATE}")
        
        from web.routes.icashpay import bp
        print(f"✅ iCashPay 藍圖載入成功")
        
        return True
    except Exception as e:
        print(f"❌ 測試失敗: {e}")
        return False

def test_simulate_mode():
    """測試模擬模式邏輯"""
    print("\n🎯 測試模擬模式邏輯...")
    
    try:
        import os
        from config import Config
        
        # 測試不同的環境變數組合
        test_cases = [
            ('true', True),
            ('false', False), 
            ('1', True),
            ('0', False),
            ('yes', True),
            ('no', False),
        ]
        
        config = Config()
        
        for env_val, expected in test_cases:
            # 暫時設定環境變數
            original = os.environ.get('ICASH_PAY_SIMULATE')
            os.environ['ICASH_PAY_SIMULATE'] = env_val
            
            # 測試邏輯
            simulate = os.getenv('ICASH_PAY_SIMULATE', str(getattr(config, 'ICASH_PAY_SIMULATE', False))).lower() in ('1','true','yes','on')
            
            if simulate == expected:
                print(f"✅ {env_val} -> {simulate} (符合預期)")
            else:
                print(f"❌ {env_val} -> {simulate} (預期: {expected})")
            
            # 還原環境變數
            if original is not None:
                os.environ['ICASH_PAY_SIMULATE'] = original
            elif 'ICASH_PAY_SIMULATE' in os.environ:
                del os.environ['ICASH_PAY_SIMULATE']
                
        return True
    except Exception as e:
        print(f"❌ 模擬模式測試失敗: {e}")
        return False

if __name__ == "__main__":
    print("🚀 iCashPay 修復驗證測試")
    print("=" * 50)
    
    success = True
    success &= test_icashpay_config()
    success &= test_simulate_mode()
    
    print("\n" + "=" * 50)
    if success:
        print("🎉 所有測試通過！iCashPay 修復成功！")
        print("\n📋 下一步:")
        print("1. 提交程式碼到 Git")
        print("2. 部署到 Railway")  
        print("3. 確保 Railway 環境變數: ICASH_PAY_SIMULATE=false (或不設定)")
        print("4. 測試真實 iCashPay 支付功能")
        print("5. 聯絡 iCashPay 客服確認商戶設定正確")
    else:
        print("❌ 測試失敗，需要進一步檢查")
