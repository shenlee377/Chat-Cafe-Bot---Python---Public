#!/usr/bin/env python3
"""Simple test script for the reorganized AI Discord input logic."""

import sys
import os

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

def test_input_handler():
    """Test basic input handler functionality."""
    try:
        from bot.utils.input_handler import InputHandler, StepByStepInput, validate_email, validate_discord_id
        print("✅ Input handler imports successfully")
        
        # Test validation functions
        assert validate_email("test@example.com") == True
        assert validate_email("invalid-email") == False
        print("✅ Email validation works")
        
        assert validate_discord_id("123456789012345678") == True
        assert validate_discord_id("invalid") == False
        print("✅ Discord ID validation works")
        
        return True
    except Exception as e:
        print(f"❌ Input handler test failed: {e}")
        return False

def test_ai_input():
    """Test AI input utilities."""
    try:
        from bot.utils.ai_input import AIInputProcessor, is_valid_email, is_valid_discord_id, sanitize_text_input
        print("✅ AI input utilities import successfully")
        
        # Test intent detection
        intent = AIInputProcessor.detect_intent("取消")
        assert intent['intent'] == 'cancel'
        print("✅ Intent detection works")
        
        # Test validation
        assert is_valid_email("user@example.com") == True
        assert is_valid_email("invalid") == False
        print("✅ Enhanced email validation works")
        
        assert is_valid_discord_id("123456789012345678") == True
        assert is_valid_discord_id("123") == False
        print("✅ Enhanced Discord ID validation works")
        
        # Test sanitization
        cleaned = sanitize_text_input("  test input  \n")
        assert cleaned == "test input"
        print("✅ Text sanitization works")
        
        return True
    except Exception as e:
        print(f"❌ AI input test failed: {e}")
        return False

def test_modular_design():
    """Test that the modular design works with fallbacks."""
    try:
        # Test that components can work independently
        from bot.utils.input_handler import validate_email as simple_validate_email
        from bot.utils.ai_input import is_valid_email as enhanced_validate_email
        
        # Both should work
        assert simple_validate_email("test@example.com") == True
        assert enhanced_validate_email("test@example.com") == True
        print("✅ Modular design with fallbacks works")
        
        return True
    except Exception as e:
        print(f"❌ Modular design test failed: {e}")
        return False

def main():
    """Run all tests."""
    print("🧪 Testing reorganized Discord AI input logic...")
    print()
    
    tests = [
        test_input_handler,
        test_ai_input,
        test_modular_design
    ]
    
    passed = 0
    failed = 0
    
    for test in tests:
        try:
            if test():
                passed += 1
            else:
                failed += 1
        except Exception as e:
            print(f"❌ Test {test.__name__} crashed: {e}")
            failed += 1
        print()
    
    print(f"📊 Test Results: {passed} passed, {failed} failed")
    
    if failed == 0:
        print("🎉 All tests passed! The reorganized input logic is working correctly.")
        return 0
    else:
        print("⚠️ Some tests failed. Please check the implementation.")
        return 1

if __name__ == "__main__":
    sys.exit(main())