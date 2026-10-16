"""MinHash near-duplicate detection over normalised method text (gap 11, D-166).

Word 3-shingles, 64 permutations of a 64-bit base hash (universal hashing modulo the Mersenne
prime 2^61 - 1). The estimated Jaccard similarity at or above 0.8 sends a recipe to review; it
never blocks it outright. Ingredient lists are not compared: they are treated as facts.
"""

import hashlib
import re
from collections.abc import Iterable

NUM_PERM = 64
SHINGLE = 3
THRESHOLD = 0.8
_PRIME = (1 << 61) - 1
_WORD = re.compile(r"[a-z0-9]+")


def _coefficients() -> list[tuple[int, int]]:
    out = []
    for i in range(NUM_PERM):
        digest = hashlib.blake2b(f"minhash:{i}".encode(), digest_size=16).digest()
        a = int.from_bytes(digest[:8], "big") % (_PRIME - 1) + 1
        b = int.from_bytes(digest[8:], "big") % _PRIME
        out.append((a, b))
    return out


_COEFFS = _coefficients()


def shingles(text: str) -> set[str]:
    words = _WORD.findall(text.lower())
    if not words:
        return set()
    if len(words) < SHINGLE:
        return {" ".join(words)}
    return {" ".join(words[i : i + SHINGLE]) for i in range(len(words) - SHINGLE + 1)}


def _base_hash(s: str) -> int:
    return int.from_bytes(hashlib.blake2b(s.encode(), digest_size=8).digest(), "big")


def signature(text: str) -> list[int] | None:
    hashes = [_base_hash(s) for s in shingles(text)]
    if not hashes:
        return None
    return [min((a * h + b) % _PRIME for h in hashes) for a, b in _COEFFS]


def similarity(a: list[int] | None, b: list[int] | None) -> float:
    if not a or not b:
        return 0.0
    return sum(1 for x, y in zip(a, b, strict=True) if x == y) / NUM_PERM


def method_text(steps: Iterable[str], extra: str | None = None) -> str:
    return " ".join([*steps, extra or ""])


def best_match(target: str, corpus: Iterable[tuple[str, str]]) -> tuple[str | None, float]:
    """Highest estimated similarity of `target` against (id, text) pairs."""
    sig = signature(target)
    best_id, best = None, 0.0
    for key, text in corpus:
        score = similarity(sig, signature(text))
        if score > best:
            best_id, best = key, score
    return best_id, best
