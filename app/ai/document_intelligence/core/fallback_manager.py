import time

from app.ai.document_intelligence.config import config
from app.ai.document_intelligence.core.key_manager import key_manager
from app.ai.document_intelligence.core.round_robin import round_robin


class ProviderError(Exception):
    def __init__(self, status_code):
        self.status_code = status_code
        super().__init__(f"AI provider error: {status_code}")


class FallbackManager:
    def __init__(self, router=round_robin, manager=key_manager):
        self.router = router
        self.manager = manager

    def execute(self, providers, api_function, **kwargs):
        for provider in providers:

            for attempt in range(config.MAX_RETRIES + 1):
                key = self.router.get_next_key(provider)

                if not key:
                    break

                try:
                    return api_function(provider, key, **kwargs)

                except ProviderError as error:
                    status = error.status_code

                    if status in (401, 403):
                        self.manager.disable_key(provider, key)
                        continue

                    if status == 429:
                        self.manager.cooldown_key(
                            provider,
                            key,
                            config.KEY_COOLDOWN_SECONDS
                        )
                        break

                    if status in (500, 502, 503, 504):
                        if attempt < config.MAX_RETRIES:
                            time.sleep(2 ** attempt)
                        continue

                    raise

                except TimeoutError:
                    if attempt < config.MAX_RETRIES:
                        time.sleep(2 ** attempt)

            if not config.ENABLE_PROVIDER_FALLBACK:
                break

        raise RuntimeError(
            "All configured AI providers are unavailable"
        )


fallback_manager = FallbackManager()
