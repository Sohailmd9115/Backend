from threading import Lock

from app.ai.document_intelligence.core.key_manager import key_manager


class RoundRobin:
    def __init__(self, manager=key_manager):
        self.manager = manager
        self.indices = {}
        self.lock = Lock()

    def get_next_key(self, provider):
        with self.lock:
            keys = self.manager.get_available_keys(provider)

            if not keys:
                return None

            index = self.indices.get(provider, 0)
            key = keys[index % len(keys)]

            self.indices[provider] = index + 1

            return key


round_robin = RoundRobin()
