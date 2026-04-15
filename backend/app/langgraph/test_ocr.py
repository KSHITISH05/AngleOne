# test_ocr.py - Simple test script for _ocr_fallback function
import sys
import os

# Add parent directory to path so we can import handlers
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.app.langgraph.handlers import _ocr_fallback

# Test with hotel_bill.txt
test_file = os.path.join(os.path.dirname(os.path.dirname(__file__)), "test_bill", "hotel_bill.txt")

print("=" * 60)
print("Testing _ocr_fallback with hotel_bill.txt")
print("=" * 60)
print(f"File path: {test_file}")
print(f"File exists: {os.path.exists(test_file)}")
print("\n" + "-" * 60)
print("Extracted text:")
print("-" * 60)

try:
    result = _ocr_fallback(test_file)
    print(result)
    print("\n" + "-" * 60)
    print(f"Text length: {len(result)} characters")
    print("=" * 60)
except Exception as e:
    print(f"Error: {e}")
    import traceback
    traceback.print_exc()

