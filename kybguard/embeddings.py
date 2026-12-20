"""Deterministic 384-dimensional semantic and phonetic embeddings for hybrid screening."""

from __future__ import annotations

import hashlib
import math

from kybguard.config import EMBEDDING_DIM
from kybguard.normalizer import normalize_entity_name


def _hash_feature(feature: str) -> tuple[int, float]:
    digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
    bucket = int.from_bytes(digest[:4], "little") % EMBEDDING_DIM
    sign = 1.0 if (digest[4] & 1) == 0 else -1.0
    return bucket, sign


def embed_entity_text(value: str) -> list[float]:
    """Generate a L2-normalized 384-dim feature-hashing vector for an entity or person name.

    Captures exact normalized tokens, sorted token pairs, character 3-grams and 4-grams,
    and European phonetic skeletons so Postgres pgvector and Python SQLite fallback produce
    identical cosine similarities without requiring external embedding API keys.
    """
    norm = normalize_entity_name(value)
    vec = [0.0] * EMBEDDING_DIM
    if not norm.normalized_core:
        return vec

    weighted_features: list[tuple[str, float]] = []

    for tok in norm.tokens:
        weighted_features.append((f"tok:{tok}", 2.2))
        padded = f"<{tok}>"
        for n in (3, 4):
            if len(padded) >= n:
                for i in range(len(padded) - n + 1):
                    weighted_features.append((f"ng{n}:{padded[i : i + n]}", 0.9 if n == 3 else 1.1))

    # Order-invariant full core + phonetic keys handle transliteration & name-order inversions.
    sorted_tokens = sorted(norm.tokens)
    weighted_features.append((f"core:{' '.join(sorted_tokens)}", 1.8))

    for ph in norm.phonetic_tokens:
        weighted_features.append((f"ph:{ph}", 2.0))

    for feature, weight in weighted_features:
        bucket, sign = _hash_feature(feature)
        vec[bucket] += sign * weight

    magnitude = math.sqrt(sum(v * v for v in vec))
    if magnitude > 0.0:
        inv = 1.0 / magnitude
        vec = [round(v * inv, 6) for v in vec]
    return vec


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    """Compute cosine similarity clamped to [0.0, 1.0] for two equal-length vectors."""
    if len(vec_a) != len(vec_b) or not vec_a:
        return 0.0
    dot = 0.0
    mag_a = 0.0
    mag_b = 0.0
    for a, b in zip(vec_a, vec_b, strict=True):
        dot += a * b
        mag_a += a * a
        mag_b += b * b
    if mag_a == 0.0 or mag_b == 0.0:
        return 0.0
    return round(max(0.0, min(1.0, dot / math.sqrt(mag_a * mag_b))), 4)


def format_pgvector(vec: list[float]) -> str:
    """Format a float vector into Postgres pgvector literal syntax."""
    return "[" + ",".join(f"{v:.6f}" for v in vec) + "]"
