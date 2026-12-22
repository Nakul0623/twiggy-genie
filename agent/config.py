
import os

from dotenv import load_dotenv

load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
MCP_URL = os.getenv(
    "MCP_URL",
    "http://127.0.0.1:8000/mcp/"
)

GEMINI_MODEL = "gemini-3.5-flash-lite"

# Cost controls
MAX_OUTPUT_TOKENS = 256
TEMPERATURE = 0.2
MAX_CONVERSATION_TURNS = 6

# Safety and ordering controls
CONFIRMATION_REQUIRED = True
HIGH_VALUE_LIMIT = 2000

if not GEMINI_API_KEY:
    raise RuntimeError(
        "GEMINI_API_KEY is missing. Check your root .env file."
    )
