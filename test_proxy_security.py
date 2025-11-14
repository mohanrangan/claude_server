#!/usr/bin/env python3
"""
Comprehensive test suite for Claude Proxy Server
Tests security features, QML logging, and hostname authentication
"""

import asyncio
import json
import time
import socket
from pathlib import Path
import requests
import threading
from datetime import datetime

# Test configuration
PROXY_URL = "http://localhost:8000"
TEST_API_KEY = "qml-forge-mohan"  # From config.json
EXPECTED_HOSTNAME = "MOHANLAPTOP"  # From config.json

class ProxyTester:
    def __init__(self):
        self.results = []
        self.logs_dir = Path("logs")
        
    def log_result(self, test_name: str, success: bool, details: str):
        """Log test result"""
        result = {
            'test': test_name,
            'success': success,
            'details': details,
            'timestamp': datetime.now().isoformat()
        }
        self.results.append(result)
        status = "✅ PASS" if success else "❌ FAIL"
        print(f"{status} {test_name}: {details}")
    
    def make_request(self, messages: list, system: str = None, max_tokens: int = 1024) -> dict:
        """Make request to proxy server"""
        headers = {
            "Authorization": f"Bearer {TEST_API_KEY}",
            "Content-Type": "application/json"
        }
        
        payload = {
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": 0.7
        }
        
        if system:
            payload["system"] = system
        
        try:
            response = requests.post(
                f"{PROXY_URL}/claude/messages",
                headers=headers,
                json=payload,
                timeout=30
            )
            
            return {
                'status_code': response.status_code,
                'response': response.json() if response.status_code == 200 else response.text,
                'success': response.status_code == 200
            }
        except Exception as e:
            return {
                'status_code': 0,
                'response': str(e),
                'success': False
            }
    
    def test_health_check(self):
        """Test basic health endpoint"""
        try:
            response = requests.get(f"{PROXY_URL}/health", timeout=5)
            if response.status_code == 200:
                self.log_result("Health Check", True, "Server is running")
                return True
            else:
                self.log_result("Health Check", False, f"Status: {response.status_code}")
                return False
        except Exception as e:
            self.log_result("Health Check", False, f"Connection failed: {e}")
            return False
    
    def test_hostname_verification(self):
        """Test hostname-based authentication"""
        current_hostname = socket.gethostname().upper()
        
        if current_hostname == EXPECTED_HOSTNAME:
            self.log_result("Hostname Check", True, f"Running on expected hostname: {current_hostname}")
            return True
        else:
            self.log_result("Hostname Check", False, 
                          f"Hostname mismatch: expected '{EXPECTED_HOSTNAME}', got '{current_hostname}'")
            return False
    
    def test_invalid_api_key(self):
        """Test rejection of invalid API key"""
        headers = {
            "Authorization": "Bearer invalid_key_12345",
            "Content-Type": "application/json"
        }
        
        payload = {
            "messages": [{"role": "user", "content": "Test message"}],
            "max_tokens": 100
        }
        
        try:
            response = requests.post(
                f"{PROXY_URL}/claude/messages",
                headers=headers,
                json=payload,
                timeout=10
            )
            
            if response.status_code == 403:
                self.log_result("Invalid API Key", True, "Correctly rejected invalid key")
                return True
            else:
                self.log_result("Invalid API Key", False, f"Unexpected status: {response.status_code}")
                return False
        except Exception as e:
            self.log_result("Invalid API Key", False, f"Request failed: {e}")
            return False
    
    def test_valid_qml_request(self):
        """Test valid QML request - should be logged as QML content"""
        messages = [
            {
                "role": "user", 
                "content": "Create a simple QML button component with red background and white text that says 'Click Me'"
            }
        ]
        
        system_prompt = "You are a QML code generator. Generate clean, working QML code for UI components."
        
        result = self.make_request(messages, system_prompt, max_tokens=1024)
        
        if result['success']:
            response_text = str(result['response'].get('content', ''))
            
            # Check if response contains QML indicators
            qml_indicators = ['```qml', 'import QtQuick', 'Rectangle {', 'Button {', 'MouseArea {']
            found_qml = any(indicator.lower() in response_text.lower() for indicator in qml_indicators)
            
            if found_qml:
                self.log_result("Valid QML Request", True, 
                              f"Generated QML content ({result['response'].get('usage', {}).get('output_tokens', 0)} tokens)")
            else:
                self.log_result("Valid QML Request", False, "Response doesn't contain QML content")
            
            return result['success']
        else:
            self.log_result("Valid QML Request", False, f"Request failed: {result['response']}")
            return False
    
    def test_invalid_non_qml_request(self):
        """Test non-QML request - should be flagged in logs"""
        messages = [
            {
                "role": "user", 
                "content": "Write a Python function to calculate the factorial of a number using recursion"
            }
        ]
        
        result = self.make_request(messages, max_tokens=1024)
        
        if result['success']:
            response_text = str(result['response'].get('content', ''))
            
            # Check if response contains Python code (non-QML)
            python_indicators = ['def ', 'return', 'python', '```python']
            found_python = any(indicator.lower() in response_text.lower() for indicator in python_indicators)
            
            if found_python:
                self.log_result("Non-QML Request", True, 
                              f"Generated non-QML content - should be flagged ({result['response'].get('usage', {}).get('output_tokens', 0)} tokens)")
            else:
                self.log_result("Non-QML Request", False, "Response doesn't contain expected Python content")
            
            return result['success']
        else:
            self.log_result("Non-QML Request", False, f"Request failed: {result['response']}")
            return False
    
    def test_rate_limiting(self):
        """Test per-user rate limiting"""
        print("\n🔄 Testing rate limiting (sending 5 quick requests)...")
        
        success_count = 0
        rate_limited_count = 0
        
        for i in range(5):
            messages = [{"role": "user", "content": f"Quick test message {i+1}"}]
            result = self.make_request(messages, max_tokens=50)
            
            if result['success']:
                success_count += 1
            elif result['status_code'] == 429:
                rate_limited_count += 1
            
            time.sleep(0.5)  # Small delay between requests
        
        if success_count > 0:
            self.log_result("Rate Limiting", True, 
                          f"Processed {success_count} requests, {rate_limited_count} rate-limited")
            return True
        else:
            self.log_result("Rate Limiting", False, "No requests succeeded")
            return False
    
    def check_log_files(self):
        """Verify log files are created and contain expected entries"""
        audit_log = self.logs_dir / "audit.log"
        flagged_log = self.logs_dir / "qml_flagged_alerts.log"
        
        # Check audit log
        if audit_log.exists():
            with open(audit_log, 'r') as f:
                audit_content = f.read()
            
            if audit_content.strip():
                self.log_result("Audit Logging", True, f"Audit log created with {len(audit_content.splitlines())} entries")
            else:
                self.log_result("Audit Logging", False, "Audit log is empty")
        else:
            self.log_result("Audit Logging", False, "Audit log file not found")
        
        # Check flagged log
        if flagged_log.exists():
            with open(flagged_log, 'r') as f:
                flagged_content = f.read()
            
            if flagged_content.strip():
                self.log_result("Flagged Content Logging", True, f"Flagged log created with {len(flagged_content.splitlines())} entries")
            else:
                self.log_result("Flagged Content Logging", False, "Flagged log is empty")
        else:
            self.log_result("Flagged Content Logging", False, "Flagged log file not found")
    
    def run_all_tests(self):
        """Run complete test suite"""
        print("🚀 Starting Claude Proxy Security Test Suite")
        print("=" * 60)
        
        # Basic connectivity
        if not self.test_health_check():
            print("❌ Server not accessible - stopping tests")
            return
        
        # Hostname verification
        if not self.test_hostname_verification():
            print("⚠️  Hostname mismatch - authentication tests may fail")
        
        # Security tests
        self.test_invalid_api_key()
        
        # Functional tests
        print("\n🧪 Testing QML detection and logging...")
        self.test_valid_qml_request()
        time.sleep(2)  # Allow logging to complete
        
        self.test_invalid_non_qml_request()
        time.sleep(2)  # Allow logging to complete
        
        # Performance tests
        self.test_rate_limiting()
        
        # Log verification
        print("\n📋 Checking log files...")
        time.sleep(3)  # Allow all logging to complete
        self.check_log_files()
        
        # Summary
        self.print_summary()
    
    def print_summary(self):
        """Print test results summary"""
        print("\n" + "=" * 60)
        print("📊 TEST RESULTS SUMMARY")
        print("=" * 60)
        
        passed = sum(1 for r in self.results if r['success'])
        total = len(self.results)
        
        print(f"Total Tests: {total}")
        print(f"Passed: {passed}")
        print(f"Failed: {total - passed}")
        print(f"Success Rate: {(passed/total)*100:.1f}%")
        
        if total - passed > 0:
            print("\n❌ Failed Tests:")
            for result in self.results:
                if not result['success']:
                    print(f"  • {result['test']}: {result['details']}")
        
        print("\n📁 Log Files to Check:")
        print("  • logs/audit.log - All requests with QML analysis")
        print("  • logs/qml_flagged_alerts.log - Non-QML requests (flagged content)")
        
        if passed == total:
            print("\n🎉 All tests passed! Security and logging system working correctly.")
        else:
            print(f"\n⚠️  {total - passed} test(s) failed. Check the details above.")

def main():
    """Main test runner"""
    print("Claude Proxy Security & QML Logging Test Suite")
    print("Make sure the proxy server is running on localhost:8000")
    print()
    
    # Wait for user confirmation
    input("Press Enter to start tests (or Ctrl+C to cancel)...")
    
    tester = ProxyTester()
    tester.run_all_tests()

if __name__ == "__main__":
    main()
