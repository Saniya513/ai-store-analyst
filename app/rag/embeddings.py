"""Embeddings: lists of numbers that capture what a piece of text means.

Texts with similar meaning get similar vectors, which is how "send it back"
can find a paragraph about "returns".
"""
import hashlib
import logging
import math
import re
from functools import lru_cache
from typing import Protocol

import httpx
from huggingface_hub import InferenceClient

log = logging.getLogger(__name__)
DIMENSIONS = 384  # all-MiniLM-L6-v2 makes vectors of 384 numbers


class Embedder(Protocol):
    name: str

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class HuggingFaceEmbedder:
    """A small sentence-embedding model served by Hugging Face."""

    def __init__(self, model: str, token: str, provider: str = "auto"):
        self.model = model
        self.name = f"hf:{model}"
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


class LocalEmbedder:
    """An embedding model on an OpenAI-compatible server, such as Ollama's all-minilm or Gemini's."""

    def __init__(self, model: str, base_url: str, timeout: float = 60, token: str = ""):
        self.model = model
        self.url = base_url.rstrip("/").removesuffix("/chat/completions") + "/embeddings"
        self.timeout = timeout
        self.headers = {"Authorization": f"Bearer {token}"} if token else {}
        self.name = f"local:{model}"

    def embed(self, texts: list[str]) -> list[list[float]]:
        # "dimensions" asks models that can shorten their vectors (like Gemini's) for 384 numbers.
        body = {"model": self.model, "input": texts, "dimensions": DIMENSIONS}
        res = httpx.post(self.url, json=body, headers=self.headers, timeout=self.timeout)
        res.raise_for_status()
        vectors = [item["embedding"] for item in sorted(res.json()["data"], key=lambda d: d["index"])]
        if vectors and len(vectors[0]) != DIMENSIONS:
            raise ValueError(f"{self.model} makes vectors of {len(vectors[0])} numbers; {DIMENSIONS} are needed")
        return [_normalise(v) for v in vectors]


class HashingEmbedder:
    """An offline stand-in: counts words into 384 buckets. No model or network needed.

    It only matches shared words (and word stems), not meaning, so it is used for
    tests and when Hugging Face can't be used.
    """

    name = "offline-hashing"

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


@lru_cache
def default_embedder() -> Embedder:
    """The Hugging Face embedder if it works with your token, otherwise the offline one."""
    from app.config import get_settings

    s = get_settings()
    if s.model_base_url:
        local = LocalEmbedder(s.local_embedding_model, s.model_base_url, token=s.hf_token)
        try:
            local.embed(["test"])
            return local
        except Exception as e:
            log.warning("Local embeddings unavailable (%s); run `ollama pull %s`. Using offline word matching.",
                        e, s.local_embedding_model)
    elif s.hf_token:
        hf = HuggingFaceEmbedder(s.hf_embedding_model, s.hf_token, s.hf_provider)
        try:
            hf.embed(["test"])
            return hf
        except Exception as e:  # no credits, wrong token, network down...
            log.warning("Hugging Face embeddings unavailable (%s); using offline word matching instead", e)
    return HashingEmbedder()
