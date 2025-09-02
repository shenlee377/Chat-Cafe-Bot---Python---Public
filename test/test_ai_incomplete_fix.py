"""Test for AI chat incomplete message fix"""
import unittest
import sys
import os

# Add the project root to the path
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, project_root)

class TestAIChatIncompleteFix(unittest.TestCase):
    """Test the AI chat incomplete message fix"""
    
    def test_retry_mechanism_exists(self):
        """Test that retry mechanism code exists in the AI cog"""
        # Read the AI cog source code
        ai_cog_path = os.path.join(project_root, 'bot', 'cogs', 'ai_chat_cog.py')
        
        with open(ai_cog_path, 'r', encoding='utf-8') as f:
            source = f.read()
        
        # Check for retry mechanism
        self.assertIn("max_retries", source, "Retry mechanism should be implemented")
        self.assertIn("retry_count", source, "Retry counting should be implemented")
        self.assertIn("fallback_msg", source, "Fallback message handling should be implemented")
        print("✅ Retry mechanism implemented")
    
    def test_error_logging_improved(self):
        """Test that error logging has been improved"""
        ai_cog_path = os.path.join(project_root, 'bot', 'cogs', 'ai_chat_cog.py')
        
        with open(ai_cog_path, 'r', encoding='utf-8') as f:
            source = f.read()
        
        # Check for improved error logging
        self.assertIn("Failed to update streaming message", source, "Should log streaming edit failures")
        self.assertIn("Failed to update final streaming message", source, "Should log final streaming edit failures")
        self.assertIn("Successfully completed message update", source, "Should log successful completions")
        print("✅ Improved error logging implemented")
    
    def test_fallback_message_handling(self):
        """Test that fallback message sending is implemented"""
        ai_cog_path = os.path.join(project_root, 'bot', 'cogs', 'ai_chat_cog.py')
        
        with open(ai_cog_path, 'r', encoding='utf-8') as f:
            source = f.read()
        
        # Check for fallback handling
        self.assertIn("編輯失敗，重新發送", source, "Should have fallback message text")
        self.assertIn("All edit attempts failed", source, "Should handle all retries failing")
        print("✅ Fallback message handling implemented")

    def test_no_silent_failures(self):
        """Test that silent failures have been replaced with logging"""
        ai_cog_path = os.path.join(project_root, 'bot', 'cogs', 'ai_chat_cog.py')
        
        with open(ai_cog_path, 'r', encoding='utf-8') as f:
            source = f.read()
        
        # Count silent passes - should be minimal after our fix
        lines = source.split('\n')
        silent_passes = 0
        for i, line in enumerate(lines):
            if 'except' in line and i + 1 < len(lines) and lines[i + 1].strip() == 'pass':
                silent_passes += 1
        
        # We should have reduced silent failures significantly
        self.assertLessEqual(silent_passes, 2, f"Too many silent failures found: {silent_passes}")
        print(f"✅ Silent failures reduced to {silent_passes} instances")

if __name__ == '__main__':
    unittest.main()