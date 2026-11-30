"""Connections for the ChromaDB part of ShopEasy.

All settings come from environment variables (see .env.example).
MongoDB is only used as the source of truth for products, prices and stock.
"""
import os
from functools import lru_cache

import chromadb
from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv()

# COLLECTION_SUFFIX lets the tests use isolated collections ("_test").
SUFFIX = os.getenv("COLLECTION_SUFFIX", "")
PRODUCT_COLLECTION = "product_semantic_index" + SUFFIX
POLICY_COLLECTION = "support_policy_index" + SUFFIX

POLICY_MAX_DISTANCE = float(os.getenv("POLICY_MAX_DISTANCE", "0.65"))
PRODUCT_MAX_DISTANCE = float(os.getenv("PRODUCT_MAX_DISTANCE", "0"))


@lru_cache(maxsize=1)
def get_chroma_client():
    mode = os.getenv("CHROMA_MODE", "http").lower()
    if mode == "persistent":
        return chromadb.PersistentClient(path=os.getenv("CHROMA_PATH", "./chroma_data"))
    if mode == "http":
        return chromadb.HttpClient(
            host=os.getenv("CHROMA_HOST", "localhost"),
            port=int(os.getenv("CHROMA_PORT", "8000")),
        )
    raise ValueError(f"CHROMA_MODE must be 'http' or 'persistent', got '{mode}'")


mongo_client = MongoClient(os.getenv("MONGO_URI"))
db = mongo_client[os.getenv("MONGO_DB", "shopeasy")]


if __name__ == "__main__":
    chroma = get_chroma_client()
    print("ChromaDB connected successfully, heartbeat:", chroma.heartbeat())
    mongo_client.admin.command("ping")
    print("MongoDB connected successfully, database:", db.name)
