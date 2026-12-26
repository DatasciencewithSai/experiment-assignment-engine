"""Hash functions that turn (salt, unit id) into one of 10,000 buckets.

SHA-256 is the default. The others exist so the simulations can compare them.
Every function takes text, hashes its UTF-8 bytes and returns a non-negative int.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable

BUCKETS = 10_000


def sha256(text: str) -> int:
    """First 60 bits (15 hex digits) of SHA-256. Fits a signed BIGINT, so SQL can recompute it."""
    return int(hashlib.sha256(text.encode()).hexdigest()[:15], 16)


def md5(text: str) -> int:
    """First 60 bits of MD5."""
    return int(hashlib.md5(text.encode(), usedforsecurity=False).hexdigest()[:15], 16)


def fnv1a(text: str) -> int:
    """32-bit FNV-1a. Fast, but fails the independence tests in sims/. Don't use for assignment."""
    h = 0x811C9DC5
    for byte in text.encode():
        h = ((h ^ byte) * 0x01000193) & 0xFFFFFFFF
    return h


def murmur3(text: str, seed: int = 0) -> int:
    """MurmurHash3 x86 32-bit."""
    data = text.encode()
    mask = 0xFFFFFFFF

    def mix(k: int) -> int:
        k = (k * 0xCC9E2D51) & mask
        k = ((k << 15) | (k >> 17)) & mask
        return (k * 0x1B873593) & mask

    h = seed
    whole = len(data) // 4 * 4
    for i in range(0, whole, 4):
        h ^= mix(int.from_bytes(data[i : i + 4], "little"))
        h = ((h << 13) | (h >> 19)) & mask
        h = (h * 5 + 0xE6546B64) & mask
    if whole < len(data):
        h ^= mix(int.from_bytes(data[whole:], "little"))
    h ^= len(data)
    h ^= h >> 16
    h = (h * 0x85EBCA6B) & mask
    h ^= h >> 13
    h = (h * 0xC2B2AE35) & mask
    return h ^ (h >> 16)


HASHERS: dict[str, Callable[[str], int]] = {
    "sha256": sha256,
    "md5": md5,
    "murmur3": murmur3,
    "fnv1a": fnv1a,
}


def bucket(salt: str, unit_id: str, hasher: str = "sha256") -> int:
    """Bucket 0-9999 for a unit. The same salt and unit id always give the same bucket."""
    if not salt or ":" in salt:
        raise ValueError("salt must be non-empty and must not contain ':'")
    if not isinstance(unit_id, str) or not unit_id:
        raise ValueError("unit_id must be a non-empty string")
    return HASHERS[hasher](f"{salt}:{unit_id}") % BUCKETS
