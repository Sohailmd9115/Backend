import os

import httpx
import numpy as np

from app.ai.document_intelligence.config import config
from app.ai.document_intelligence.core.fallback_manager import (
    fallback_manager,
    ProviderError,
)


def post_request(url, headers, payload):
    try:
        response = httpx.post(
            url,
            headers=headers,
            json=payload,
            timeout=config.REQUEST_TIMEOUT,
        )
    except httpx.TimeoutException:
        raise TimeoutError("AI provider request timed out") from None
    except httpx.RequestError:
        raise ProviderError(503) from None

    if response.status_code >= 400:
        raise ProviderError(response.status_code)

    try:
        return response.json()
    except ValueError:
        raise ProviderError(502) from None


def call_llm(provider, key, prompt):
    if provider == "gemini":
        model = os.getenv("GEMINI_MODEL")

        if not model:
            raise ProviderError(503)

        url = (
            "https://generativelanguage.googleapis.com"
            f"/v1beta/models/{model}:generateContent"
        )

        result = post_request(
            url,
            {"x-goog-api-key": key},
            {
                "contents": [
                    {"parts": [{"text": prompt}]}
                ],
                "generationConfig": {
                    "responseMimeType": "application/json"
                },
            },
        )

        try:
            return result["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError, TypeError):
            raise ProviderError(502) from None

    elif provider == "groq":
        model = os.getenv("GROQ_MODEL")

        if not model:
            raise ProviderError(503)

        result = post_request(
            "https://api.groq.com/openai/v1/chat/completions",
            {"Authorization": f"Bearer {key}"},
            {
                "model": model,
                "messages": [
                    {"role": "user", "content": prompt}
                ],
                "response_format": {"type": "json_object"},
            },
        )

        try:
            return result["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise ProviderError(502) from None

    raise ValueError("Unsupported LLM provider")


def resume_ai(prompt):
    return fallback_manager.execute(
        ["gemini", "groq"],
        call_llm,
        prompt=prompt,
    )


def jd_ai(prompt):
    return fallback_manager.execute(
        ["groq", "gemini"],
        call_llm,
        prompt=prompt,
    )


def call_embeddings(provider, key, texts):
    if provider == "cohere":
        result = post_request(
            "https://api.cohere.com/v2/embed",
            {"Authorization": f"Bearer {key}"},
            {
                "model": os.getenv(
                    "COHERE_EMBEDDING_MODEL",
                    "embed-multilingual-v3.0",
                ),
                "texts": texts,
                "input_type": "clustering",
                "embedding_types": ["float"],
            },
        )

        try:
            vectors = result["embeddings"]["float"]
            return np.asarray(vectors, dtype=float)
        except (KeyError, TypeError, ValueError):
            raise ProviderError(502) from None

    elif provider == "gemini":
        model = os.getenv("GEMINI_EMBEDDING_MODEL")

        if not model:
            raise ProviderError(503)

        url = (
            "https://generativelanguage.googleapis.com"
            f"/v1beta/models/{model}:embedContent"
        )

        vectors = []

        for text in texts:
            result = post_request(
                url,
                {"x-goog-api-key": key},
                {
                    "content": {
                        "parts": [{"text": text}]
                    }
                },
            )

            try:
                vectors.append(result["embedding"]["values"])
            except (KeyError, TypeError):
                raise ProviderError(502) from None

        return np.asarray(vectors, dtype=float)

    raise ValueError("Unsupported embedding provider")


def cloud_embeddings(texts):
    return fallback_manager.execute(
        ["cohere", "gemini"],
        call_embeddings,
        texts=texts,
    )
