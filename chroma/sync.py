"""Keep Chroma in step with MongoDB (RF-07 new product, RF-33 description change).

MongoDB is authoritative. Chroma is a derived index: if a sync fails, running
`python seed.py` reconciles everything (idempotent).
"""
from connection import PRODUCT_COLLECTION, db, get_chroma_client
from embeddings import build_product_text, get_embedding_function, product_metadata


def _collection():
    return get_chroma_client().get_collection(PRODUCT_COLLECTION, embedding_function=get_embedding_function())


def sync_product(product_id: str) -> str:
    """Bring one product's Chroma record in line with MongoDB.

    Returns: 'reindexed' (text changed -> new embedding), 'metadata_updated'
    (only category/seller/is_active changed), 'unchanged', 'deleted' or 'not_found'.
    """
    collection = _collection()
    product = db.products.find_one({"_id": product_id})

    if product is None:
        existing = collection.get(ids=[product_id])
        if existing["ids"]:
            collection.delete(ids=[product_id])
            return "deleted"
        return "not_found"

    text = build_product_text(product)
    meta = product_metadata(product, text)
    existing = collection.get(ids=[product_id], include=["metadatas"])

    if not existing["ids"] or existing["metadatas"][0].get("content_hash") != meta["content_hash"]:
        collection.upsert(ids=[product_id], documents=[text], metadatas=[meta])
        return "reindexed"

    if existing["metadatas"][0] != meta:
        collection.update(ids=[product_id], metadatas=[meta])  # no re-embedding needed
        return "metadata_updated"
    return "unchanged"


def delete_product_index(product_id: str) -> None:
    _collection().delete(ids=[product_id])


def update_description(user: dict, product_id: str, new_description: str) -> dict | None:
    """RF-33. The owning seller changes a description in MongoDB, then Chroma is refreshed.

    Same ownership rule as mongodb/products.py update_price().
    """
    if not user or user.get("role") != "seller":
        print("Access denied")
        return None
    if not new_description or not new_description.strip():
        print("Invalid description")
        return None

    seller = db.seller_profiles.find_one({"user_id": user["_id"], "status": "active"})
    if seller is None:
        print("Seller profile not found")
        return None

    result = db.products.update_one(
        {"_id": product_id, "seller_id": seller["_id"]},
        {"$set": {"description": new_description.strip()}},
    )
    if result.matched_count == 0:
        print("Product not found or access denied")
        return None

    status = sync_product(product_id)
    print(f"Description updated, search index: {status}")
    return {"product_id": product_id, "index_status": status}
