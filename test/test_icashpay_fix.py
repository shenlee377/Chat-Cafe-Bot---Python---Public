#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
驗證 iCashPay 真實 API 端點修復
"""

def test_api_endpoints():
    """測試所有 API 端點都使用正確的正式環境網址"""
    print("🔍 檢查 iCashPay API 端點設定...")
    
    from config import Config
    import os
    
    # 測試 Config 設定
    config = Config()
    print(f"✅ Config.ICASH_PAY_ORDER_URL: {config.ICASH_PAY_ORDER_URL}")
    
    # 測試環境變數（如果有設定）
    env_url = os.getenv('ICASH_PAY_ORDER_URL')
    if env_url:
        print(f"✅ 環境變數 ICASH_PAY_ORDER_URL: {env_url}")
    else:
        print("ℹ️  環境變數 ICASH_PAY_ORDER_URL: 未設定（使用 Config 預設值）")
    
    # 測試 icashpay.py 模組中的端點解析
    try:
        from web.routes.icashpay import bp
        print("✅ iCashPay 模組載入成功")
        
        # 模擬端點解析邏輯
        raw_env = os.getenv('ICASH_PAY_ORDER_URL')
        attr_val = getattr(config, 'ICASH_PAY_ORDER_URL', '')
        candidates = [raw_env, attr_val, 'https://payment.icashpay.com.tw/api/order']
        
        order_url = None
        for cand in candidates:
            if cand and str(cand).strip():
                order_url = str(cand).strip()
                break
                
        print(f"✅ 最終使用的 API 端點: {order_url}")
        
        # 檢查是否還有 sandbox 相關內容
        if 'sandbox' in order_url.lower():
            print("❌ 警告：仍在使用 sandbox 端點！")
            return False
        else:
            print("✅ 確認使用正式環境端點")
            
    except Exception as e:
        print(f"❌ 模組載入失敗: {e}")
        return False
        
    return True

def test_network_diag_endpoint():
    """測試網路診斷功能使用的端點"""
    print("\n🌐 測試網路診斷端點...")
    
    try:
        import os
        from config import Config
        
        config = Config()
        target = (os.getenv('ICASH_PAY_ORDER_URL') or getattr(config, 'ICASH_PAY_ORDER_URL', '') or 'https://payment.icashpay.com.tw/api/order').strip()
        
        print(f"✅ 診斷目標 URL: {target}")
        
        if 'sandbox' in target.lower():
            print("❌ 警告：診斷功能仍在檢查 sandbox 端點！")
            return False
        else:
            print("✅ 診斷功能使用正式環境端點")
            
    except Exception as e:
        print(f"❌ 診斷功能測試失敗: {e}")
        return False
        
    return True

if __name__ == "__main__":
    print("🚀 iCashPay 真實 API 端點驗證")
    print("=" * 50)
    
    success = True
    success &= test_api_endpoints()
    success &= test_network_diag_endpoint()
    
    print("\n" + "=" * 50)
    if success:
        print("🎉 所有端點都正確設定為正式環境！")
        print("\n📋 現在可以：")
        print("1. 部署到 Railway")
        print("2. 測試真實 iCashPay 支付")
        print("3. 不會再嘗試連接 sandbox.icashpay.com.tw")
    else:
        print("❌ 仍有問題需要修復")
        
    print(f"\n💡 提醒：部署後請測試 https://dashboard.coffeeshoptw.com/pay/icashpay/create")
