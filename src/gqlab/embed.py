"""A deterministic feature-hashing embedder (no model download).

Each text maps to a signed bag of word unigrams and character n-grams, hashed into a fixed number of
dimensions and L2-normalised. Character n-grams give some tolerance to misspelt names, which word
matching does not have. This is a lexical stand-in for a learned embedding, not a semantic model.
"""

from __future__ import annotations

import hashlib
import re

import numpy as np

DIM = 512
_TOKEN = re.compile(r"[a-z0-9]+")


def _bucket(feature: str, dim: int) -> tuple[int, float]:
    h = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
    value = int.from_bytes(h, "little")
    return value % dim, (1.0 if (value >> 63) & 1 else -1.0)


def features(text: str) -> list[str]:
    tokens = _TOKEN.findall(text.lower())
    feats = [f"w:{t}" for t in tokens]
    for t in tokens:
        padded = f"#{t}#"
        for n in (3, 4):
            feats.extend(f"c{n}:{padded[i : i + n]}" for i in range(len(padded) - n + 1))
    return feats


def embed(text: str, dim: int = DIM) -> np.ndarray:
    v = np.zeros(dim, dtype=np.float64)
    for f in features(text):
        i, sign = _bucket(f, dim)
        v[i] += sign
    norm = np.linalg.norm(v)
    return v / norm if norm else v


def embed_many(texts: list[str], dim: int = DIM) -> np.ndarray:
    return np.vstack([embed(t, dim) for t in texts]) if texts else np.zeros((0, dim))
