import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["CHATBOT_DISABLE_LLM"] = "1"  # tests never call the real API
