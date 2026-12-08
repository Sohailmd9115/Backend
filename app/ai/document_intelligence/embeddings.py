import numpy as np


def cosine_similarity(vector1, vector2):
    vector1 = np.asarray(vector1, dtype=float)
    vector2 = np.asarray(vector2, dtype=float)

    if vector1.shape != vector2.shape:
        raise ValueError("Embedding dimensions do not match")

    norm1 = np.linalg.norm(vector1)
    norm2 = np.linalg.norm(vector2)

    if norm1 == 0 or norm2 == 0:
        return 0.0

    return float(
        np.dot(vector1, vector2) / (norm1 * norm2)
    )


def calculate_semantic_similarity(
    text1,
    text2,
    embedding_function
):
    if not text1.strip() or not text2.strip():
        raise ValueError("Both texts are required for comparison")

    vectors = embedding_function([text1, text2])

    similarity = cosine_similarity(vectors[0], vectors[1])

    return {
        "similarity": round(similarity, 4),
        "similarity_score": round(
            max(0.0, min(1.0, similarity)) * 100, 2
        ),
    }
