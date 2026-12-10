"""Deterministic local embedder (specs.md S6.2): token-hashing vectorizer.

Lexical similarity only - honestly documented, no semantic claims. Same input
text always produces byte-identical vectors. No dependencies, no network.
"""
import hashlib
import math
import re

DIMENSIONS = 256

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def embed(text, dimensions=DIMENSIONS):
    tokens = _TOKEN_RE.findall((text or "").lower())
    vec = [0.0] * dimensions
    for token in tokens:
        digest = hashlib.sha256(token.encode()).digest()
        slot = int.from_bytes(digest[:4], "big") % dimensions
        sign = 1.0 if digest[4] % 2 == 0 else -1.0
        vec[slot] += sign
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    # quantize to float16-representable steps (1/1024 grid) for stable storage
    return [round(v / norm * 1024) / 1024 for v in vec]


def span_text(span):
    parts = [span.get("name"), span.get("op"), span.get("tool_name"),
             span.get("error_type"), span.get("kind")]
    return " ".join(p for p in parts if p)
