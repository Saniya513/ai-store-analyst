"""Embeddings: lists of numbers that capture what a piece of text means.

Texts with similar meaning get similar vectors, which is how "send it back"
can find a paragraph about "returns".
"""
import hashlib
import math
import re
from typing import Protocol

from huggingface_hub import InferenceClient

DIMENSIONS = 384  # all-MiniLM-L6-v2 makes vectors of 384 numbers


class Embedder(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]: ...


class HuggingFaceEmbedder:
    """A small sentence-embedding model served by Hugging Face."""

    def __init__(self, model: str, token: str, provider: str = "auto"):
        self.model = model
        self.client = InferenceClient(token=token, provider=provider, timeout=60)

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors = []
        for text in texts:
            v = self.client.feature_extraction(text, model=self.model)
            v = v.tolist() if hasattr(v, "tolist") else v
            if v and isinstance(v[0], list):  # some providers return one vector per token
                v = [sum(col) / len(v) for col in zip(*v)]
            vectors.append(_normalise(v))
        return vectors


class HashingEmbedder:
    """An offline stand-in: counts words into 384 buckets. No model or network needed.

    It only matches shared words (and word stems), not meaning, so it is used for
    tests and when no Hugging Face token is set.
    """

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._one(t) for t in texts]

    def _one(self, text: str) -> list[float]:
        v = [0.0] * DIMENSIONS
        for word in re.findall(r"[a-z0-9]+", text.lower()):
            for token in {word, word[:5]}:
                h = int(hashlib.md5(token.encode()).hexdigest(), 16)
                v[h % DIMENSIONS] += 1.0 if (h >> 9) % 2 else -1.0
        return _normalise(v)


def _normalise(v: list[float]) -> list[float]:
    length = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / length for x in v]


def default_embedder() -> Embedder:
    from app.config import get_settings

    s = get_settings()
    if s.hf_token:
        return HuggingFaceEmbedder(s.hf_embedding_model, s.hf_token, s.hf_provider)
    return HashingEmbedder()
