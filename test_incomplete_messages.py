#!/usr/bin/env python3
"""Test incomplete message detection functionality."""

import re
import sys
import os

# Add the project root to the path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def check_incomplete_response(text: str) -> bool:
    """Check if a response appears to be incomplete with improved detection."""
    if not text or len(text.strip()) < 5:
        return True
    
    text = text.strip()
    import re
    
    # Special case: very short messages - be more selective
    if len(text) < 20:
        # Flag specific incomplete patterns
        if re.search(r'我可以使用以下[^\n]*$', text) or re.search(r'以下是[^\n]*$', text):
            return True
        if re.search(r'Discord API.*工具[^\n]*$', text) and not re.search(r'[。！？；：]$', text):
            return True
        
        # Short complete responses that should not be flagged as incomplete
        if re.search(r'[。！？；：]$', text):
            return False
        
        # Common complete short responses
        complete_short_responses = [
            '好的', '了解', '沒問題', '謝謝', '不客氣', '是的', '當然', 
            '收到', '明白', '清楚', '沒有', '可以', '好', '是', '對', '很好'
        ]
        if text in complete_short_responses:
            return False
        
        # Very short messages (< 5 chars) without punctuation are likely incomplete
        return len(text) < 5
    
    # Common patterns that indicate incomplete responses
    incomplete_patterns = [
        # Specific incomplete patterns from user's example
        r'我可以使用以下[^\n]*$',
        r'以下是[^\n]*$',
        r'Discord API.*工具[^\n]*我可以使用以下[^\n]*$',
        
        # Incomplete lists or markdown at end of message (more precise)
        r'\n-\s*$',
        r'\n\*\s+$',  # Only empty bullet points
        r'\n\d+\.\s*$',
        
        # Incomplete code blocks - only if truly incomplete
        r'```[a-zA-Z]*\s*$',  # Code block start without content or closing
        r'```[^`]*[^`\n][^`]*$',  # Code block that doesn't end with ```
        
        # Incomplete formatting - only if at very end without completion
        r'\*\*[^*\n]*[^*]$',  # Bold formatting not closed
        r'__[^_\n]*[^_]$',   # Underline formatting not closed
        
        # Incomplete tool calls (more specific)
        r'\[\[call:\s*\w+[^[\]]*$',  # Tool call that doesn't end with ]]
    ]
    
    for pattern in incomplete_patterns:
        if pattern and re.search(pattern, text, re.MULTILINE):
            return True
    
    # Check for complete code blocks (should not be flagged)
    complete_code_blocks = re.findall(r'```[\s\S]*?```', text)
    if complete_code_blocks:
        # Remove complete code blocks and check remaining content
        text_without_code = re.sub(r'```[\s\S]*?```', '', text).strip()
        if not text_without_code:
            return False  # Only complete code blocks, not incomplete
    
    # Additional checks for natural completeness
    # Check if ends with incomplete sentence structure
    lines = text.split('\n')
    for line in lines[-2:]:  # Check last two lines
        line = line.strip()
        if line and len(line) > 10:
            # If line ends abruptly without punctuation and looks like it was cut off
            if (re.search(r'[a-zA-Z\u4e00-\u9fff]+$', line) and 
                not re.search(r'[。！？；：,，]$', line)):
                return True
    
    return False


def smart_truncate(text: str, max_length: int) -> str:
    """Smart truncation that tries to preserve message completeness."""
    if len(text) <= max_length:
        return text
    
    # Reserve space for truncation indicator
    available_length = max_length - 50  # Reserve space for continuation message
    
    # Try to find a good breaking point
    truncate_at = available_length
    
    # Look for sentence endings near the limit
    sentence_endings = list(re.finditer(r'[。！？；：\n]', text[:available_length + 100]))
    if sentence_endings:
        last_sentence = sentence_endings[-1]
        if last_sentence.end() <= available_length:
            truncate_at = last_sentence.end()
    
    # If no good sentence break, look for paragraph breaks
    if truncate_at == available_length:
        paragraph_breaks = [m.end() for m in re.finditer(r'\n\n', text[:available_length + 50])]
        if paragraph_breaks:
            truncate_at = paragraph_breaks[-1]
    
    # Truncate and add continuation message
    truncated = text[:truncate_at].strip()
    return f"{truncated}\n\n⚠️ **訊息過長已截短，完整回應已分段發送** ⚠️"


def test_incomplete_detection():
    """Test cases for incomplete message detection."""
    test_cases = [
        # Should be detected as incomplete
        ("我可以使用以下Disc", True, "Discord API tools incomplete"),
        ("Discord API 工具\n我可以使用以下", True, "Cut off Discord API tools"),
        ("以下是", True, "Cut off after '以下是'"),
        ("這是一個測試\n- ", True, "Incomplete list"),
        ("```python\nprint('hello'", True, "Incomplete code block"),
        ("**這是粗體", True, "Incomplete markdown bold"),
        ("[[call: web_search", True, "Incomplete tool call"),
        ("", True, "Empty message"),
        ("短", True, "Too short"),
        ("這是不完整的句子", True, "Incomplete sentence without punctuation"),
        
        # Should NOT be detected as incomplete
        ("這是一個完整的訊息。", False, "Complete sentence"),
        ("這是多行訊息。\n這是第二行。", False, "Complete multiline"),
        ("列表項目：\n- 第一項\n- 第二項", False, "Complete list"),
        ("```python\nprint('hello')\n```", False, "Complete code block"),
        ("**這是粗體**的文字", False, "Complete markdown bold"),
        ("這是一個問題？", False, "Complete question"),
        ("很好！", False, "Complete exclamation"),
        ("這是較長的完整訊息，應該不被視為不完整。", False, "Long complete message"),
        ("好的", False, "Short but complete response"),
        ("了解", False, "Short confirmation"),
        ("謝謝", False, "Short polite response"),
    ]
    
    print("Testing incomplete message detection...")
    passed = 0
    failed = 0
    
    for text, expected, description in test_cases:
        result = check_incomplete_response(text)
        status = "✅" if result == expected else "❌"
        print(f"{status} {description}: '{text}' -> {result} (expected {expected})")
        
        if result == expected:
            passed += 1
        else:
            failed += 1
    
    print(f"\nResults: {passed} passed, {failed} failed")
    return failed == 0


def test_smart_truncate():
    """Test smart truncation functionality."""
    print("\nTesting smart truncation...")
    
    # Test case: Long text that should be truncated at sentence boundary
    long_text = (
        "這是第一句話。這是第二句話，比較長一點。\n\n"
        "這是新的段落。這裡有更多內容需要被截斷。"
        "這句話會超過限制長度，所以應該被適當截斷在句子邊界。"
        "如果沒有句子邊界，會在段落邊界截斷。"
    )
    
    truncated = smart_truncate(long_text, 100)
    print(f"Original length: {len(long_text)}")
    print(f"Truncated length: {len(truncated)}")
    print(f"Truncated text:\n{truncated}")
    
    # Verify it doesn't exceed limit
    success = len(truncated) <= 100
    print(f"{'✅' if success else '❌'} Length within limit: {success}")
    
    return success


if __name__ == "__main__":
    print("=" * 60)
    print("Testing Incomplete Message Detection and Smart Truncation")
    print("=" * 60)
    
    test1_success = test_incomplete_detection()
    test2_success = test_smart_truncate()
    
    overall_success = test1_success and test2_success
    print(f"\n{'=' * 60}")
    print(f"Overall result: {'✅ ALL TESTS PASSED' if overall_success else '❌ SOME TESTS FAILED'}")
    print("=" * 60)
    
    sys.exit(0 if overall_success else 1)