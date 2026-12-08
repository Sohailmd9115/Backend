import time
from threading import Lock

from app.ai.document_intelligence.config import config


class KeyManager:
    def __init__(self, providers=None):
        self.providers = providers if providers is not None else {
            "gemini": config.GEMINI_API_KEYS,
            "groq": config.GROQ_API_KEYS,
            "cohere": config.COHERE_API_KEYS,
            "openrouter": config.OPENROUTER_API_KEYS,
            "cloudflare": config.CLOUDFLARE_API_TOKENS,
        }

        self.disabled_keys = set()
        self.cooldowns = {}
        self.lock = Lock()

    def get_available_keys(self, provider):
        with self.lock:
            now = time.monotonic()

            return [
                key
                for key in self.providers.get(provider, [])
                if (provider, key) not in self.disabled_keys
                and self.cooldowns.get((provider, key), 0) <= now
            ]

    def disable_key(self, provider, key):
        with self.lock:
            self.disabled_keys.add((provider, key))

    def cooldown_key(self, provider, key, seconds=None):
        if seconds is None:
            seconds = config.KEY_COOLDOWN_SECONDS

        with self.lock:
            self.cooldowns[(provider, key)] = (
                time.monotonic() + seconds
            )


key_manager = KeyManager()
