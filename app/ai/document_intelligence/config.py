import os
from pathlib import Path

from dotenv import load_dotenv


# Locate the existing HireIQ backend .env file
BASE_DIR = Path(__file__).resolve().parents[3]
load_dotenv(BASE_DIR / ".env", override=False)


def get_keys(name: str) -> list[str]:
    return [
        key.strip()
        for key in os.getenv(name, "").split(",")
        if key.strip()
    ]


class DocumentAIConfig:
    GEMINI_API_KEYS = get_keys("GEMINI_API_KEYS")
    GROQ_API_KEYS = get_keys("GROQ_API_KEYS")
    COHERE_API_KEYS = get_keys("COHERE_API_KEYS")
    OPENROUTER_API_KEYS = get_keys("OPENROUTER_API_KEYS")
    CLOUDFLARE_API_TOKENS = get_keys("CLOUDFLARE_API_TOKENS")
    CLOUDFLARE_ACCOUNT_IDS = get_keys("CLOUDFLARE_ACCOUNT_IDS")

    MAX_RETRIES = max(0, int(os.getenv("MAX_RETRIES", "2")))
    REQUEST_TIMEOUT = max(1, int(os.getenv("REQUEST_TIMEOUT", "60")))
    KEY_COOLDOWN_SECONDS = max(
        1, int(os.getenv("KEY_COOLDOWN_SECONDS", "60"))
    )

    ENABLE_PROVIDER_FALLBACK = (
        os.getenv("ENABLE_PROVIDER_FALLBACK", "true").lower() == "true"
    )


config = DocumentAIConfig()
