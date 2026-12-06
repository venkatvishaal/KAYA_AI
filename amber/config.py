"""Settings from .env. Thresholds follow docs/DESIGN.md §4 and SECURITY.md §9."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _list(name: str, default: str = "") -> list[str]:
    return [x.strip() for x in os.getenv(name, default).split(",") if x.strip()]


LLM_PROVIDER = os.getenv("LLM_PROVIDER", "gemini")
LLM_FALLBACKS = _list("LLM_FALLBACKS", LLM_PROVIDER)
GEMINI_API_KEYS = _list("GEMINI_API_KEYS")
GEMINI_MODELS = _list("GEMINI_MODELS", "gemini-3.8-flash,gemini-3.5-flash,gemini-3.5-flash-lite")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
# The planner never falls back to these: a weaker model gives different plans for the same job (README #23).
PLANNER_SKIP_MODELS = _list("PLANNER_SKIP_MODELS", "gemini-3.5-flash-lite")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.1:8b")
DATABASE_URL = os.getenv("DATABASE_URL", "")

BASE_URLS = {
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/",
    "groq": "https://api.groq.com/openai/v1",
    "ollama": "http://localhost:11434/v1",
}

# Confidence policy (DESIGN.md §4); tuned in phase 8.
CONF_UNKNOWN_BELOW = 0.4
CONF_HUMAN_BELOW = 0.7

# Spending guards (SECURITY.md §9).
LLM_TIMEOUT_S = 120
LLM_MAX_TRIES_PER_ENDPOINT = 3
RATE_LIMIT_COOLDOWN_S = 60
JOB_MAX_STEPS = 50
JOB_MAX_LLM_CALLS = 100
ACTION_MAX_ATTEMPTS = 5  # after this many failed tries a side effect is escalated, not retried
