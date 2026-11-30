"""Embedding model, product text builder and content hash."""
import hashlib
import os
import re

import numpy as np
from chromadb import Documents, EmbeddingFunction, Embeddings

MODEL_NAME = "all-MiniLM-L6-v2"  # sentence-transformers/all-MiniLM-L6-v2, 384 dims


class HashingEmbeddingFunction(EmbeddingFunction):
    """Bag-of-words hashing embedder. NOT semantic: only for offline smoke tests."""

    DIM = 384

    def __init__(self):
        pass

    def __call__(self, input: Documents) -> Embeddings:
        out = []
        for text in input:
            v = np.zeros(self.DIM, dtype="float32")
            for tok in re.findall(r"[a-z0-9]+", text.lower()):
                if len(tok) < 3:
                    continue
                v[int(hashlib.md5(tok.encode()).hexdigest(), 16) % self.DIM] += 1.0
            n = np.linalg.norm(v)
            out.append(v / n if n else v)
        return out

    @staticmethod
    def name() -> str:
        return "shopeasy_hash_test"

    def get_config(self):
        return {}

    @staticmethod
    def build_from_config(config):
        return HashingEmbeddingFunction()


def get_embedding_function():
    backend = os.getenv("EMBEDDING_BACKEND", "onnx").lower()
    if backend == "onnx":
        from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
        return DefaultEmbeddingFunction()  # ONNX build of all-MiniLM-L6-v2
    if backend == "sentence-transformers":
        from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction
        return SentenceTransformerEmbeddingFunction(
            model_name=os.getenv("EMBEDDING_MODEL", MODEL_NAME)
        )
    if backend == "hash":
        return HashingEmbeddingFunction()
    raise ValueError("EMBEDDING_BACKEND must be onnx, sentence-transformers or hash")


def build_product_text(product: dict) -> str:
    """One text per product: name + category + description + tags + attributes.

    Deterministic (sorted attributes) so content_hash is stable.
    Price and stock are NOT included: they change often and live in MongoDB.
    """
    parts = [str(product.get("name", "")).strip() + ".",
             f"Category: {product.get('category', '')}."]
    description = str(product.get("description", "") or "").strip()
    if description:
        parts.append(description if description.endswith(".") else description + ".")
    tags = product.get("tags") or []
    if tags:
        parts.append("Tags: " + ", ".join(str(t) for t in tags) + ".")
    attrs = product.get("attributes") or {}
    if attrs:
        parts.append("Attributes: " + ", ".join(
            f"{k.replace('_', ' ')}: {attrs[k]}" for k in sorted(attrs)) + ".")
    return " ".join(parts)


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def product_metadata(product: dict, text: str) -> dict:
    """Only simple types (str/bool/number), as Chroma requires."""
    return {
        "category": str(product.get("category", "")),
        "seller_id": str(product.get("seller_id", "")),
        "is_active": bool(product.get("is_active", True)),
        "content_hash": content_hash(text),
    }
