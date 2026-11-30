import os
from dotenv import load_dotenv

load_dotenv()
MODEL_NAME = os.getenv("LLM_MODEL", "not-configured")
API_KEY = os.getenv("LLM_API_KEY", "")
DB_PATH = os.getenv("TASKPILOT_DB", "data/tasks.db")
