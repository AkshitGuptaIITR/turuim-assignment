"""Finds the saved chunks closest to a question (D5)."""

from dataclasses import dataclass

import numpy as np

from app.storage.items import Chunk, ItemStore


@dataclass(frozen=True)
class Match:
    chunk: Chunk
    score: float


def find_closest(
    items: ItemStore, chunk_ids: list[int], embeddings: np.ndarray, question_embedding: list[float], limit: int
) -> list[Match]:
    """Returns the best matches first. The caller decides which scores are good enough."""
    # Gemini returns vectors of length 1, so the dot product is the cosine similarity.
    scores = embeddings @ np.asarray(question_embedding, dtype=np.float32)
    best_rows = np.argsort(-scores, kind="stable")[:limit]
    chunks = items.get_chunks([chunk_ids[row] for row in best_rows])
    return [Match(chunk, round(float(scores[row]), 4)) for chunk, row in zip(chunks, best_rows, strict=True)]
