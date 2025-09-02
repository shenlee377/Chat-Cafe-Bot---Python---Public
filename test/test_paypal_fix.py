#!/usr/bin/env python3
"""
測試 PayPal 付款頁面修復
- 驗證 AJAX 請求返回 JSON 回應
- 驗證普通表單提交返回重導向
- 驗證錯誤處理邏輯
"""

import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

from web.app import app
import json

def test_paypal_ajax_request():
    """測試 AJAX 請求是否返回正確的 JSON 格式"""
    print("測試 PayPal AJAX 請求...")
    
    with app.test_client() as client:
        # 模擬 AJAX 請求
        response = client.post('/pay/paypal/create', 
                             data={'amount': '100'},
                             headers={
                                 'X-Requested-With': 'XMLHttpRequest',
                                 'Accept': 'application/json'
                             })
        
        print(f"回應狀態碼: {response.status_code}")
        print(f"內容類型: {response.content_type}")
        
        if response.content_type and 'application/json' in response.content_type:
            try:
                data = response.get_json()
                print(f"JSON 回應: {json.dumps(data, indent=2, ensure_ascii=False)}")
                
                # 檢查回應格式
                if data.get('ok') is False:
                    # PayPal 未啟用的情況
                    if 'PayPal 尚未設定' in data.get('message', ''):
                        print("✅ PayPal 未啟用時正確返回錯誤訊息")
                        return True
                elif data.get('ok') is True and data.get('approval_url'):
                    print("✅ PayPal 已啟用且返回了授權 URL")
                    return True
                else:
                    print("⚠️ 回應格式可能有問題")
                    return False
                    
            except Exception as e:
                print(f"❌ JSON 解析失敗: {e}")
                return False
        else:
            print("❌ 未返回 JSON 格式")
            return False

def test_paypal_form_request():
    """測試普通表單請求是否正確處理"""
    print("\n測試 PayPal 表單請求...")
    
    with app.test_client() as client:
        # 模擬普通表單請求
        response = client.post('/pay/paypal/create', 
                             data={'amount': '100'},
                             follow_redirects=False)
        
        print(f"回應狀態碼: {response.status_code}")
        print(f"內容類型: {response.content_type}")
        
        if response.status_code == 302:
            location = response.headers.get('Location')
            print(f"重導向到: {location}")
            
            if location and ('paypal.com' in location or '/pay/paypal' in location):
                print("✅ 正確處理表單請求")
                return True
            else:
                print("⚠️ 重導向位置可能不正確")
                return False
        elif response.status_code == 503:
            # PayPal 未啟用
            print("✅ PayPal 未啟用時正確返回 503")
            return True
        else:
            print("❌ 未正確處理表單請求")
            return False

def test_paypal_page_with_error():
    """測試錯誤參數是否正確顯示"""
    print("\n測試 PayPal 頁面錯誤顯示...")
    
    with app.test_client() as client:
        response = client.get('/pay/paypal?error=invalid_amount')
        
        print(f"回應狀態碼: {response.status_code}")
        
        if response.status_code == 503:
            # PayPal 未啟用時的處理
            try:
                data = response.get_json()
                if data and data.get('ok') is False and 'PayPal 尚未設定' in data.get('message', ''):
                    print("✅ PayPal 未啟用時正確返回錯誤")
                    return True
                else:
                    print("⚠️ PayPal 未啟用時回應格式不正確")
                    return False
            except:
                print("❌ 無法解析 PayPal 未啟用的回應")
                return False
        elif response.status_code == 200:
            html_content = response.get_data(as_text=True)
            if '請輸入有效的金額' in html_content:
                print("✅ 錯誤訊息正確顯示")
                return True
            else:
                print("⚠️ 錯誤訊息未找到")
                return False
        else:
            print("❌ 頁面載入失敗")
            return False

def main():
    """執行所有測試"""
    print("=== PayPal 修復測試 ===\n")
    
    tests = [
        test_paypal_ajax_request,
        test_paypal_form_request,
        test_paypal_page_with_error
    ]
    
    passed = 0
    total = len(tests)
    
    for test_func in tests:
        try:
            if test_func():
                passed += 1
        except Exception as e:
            print(f"❌ 測試 {test_func.__name__} 發生異常: {e}")
    
    print(f"\n=== 測試結果: {passed}/{total} 通過 ===")
    
    if passed == total:
        print("🎉 所有測試通過！PayPal 修復成功")
    else:
        print("⚠️ 部分測試未通過，請檢查相關功能")

if __name__ == '__main__':
    main()
