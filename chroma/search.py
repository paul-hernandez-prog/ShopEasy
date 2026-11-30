"""Semantic product search (RF-31) and similar products (RF-32).

Chroma only ranks by meaning. Every result is then checked against MongoDB, which is
the source of truth for price, stock and availability.
"""
from connection import PRODUCT_COLLECTION, PRODUCT_MAX_DISTANCE, db, get_chroma_client
from embeddings import get_embedding_function

OVERFETCH = 5  # ask Chroma for k + 5 so we can still return k after MongoDB drops some


def _collection():
    return get_chroma_client().get_collection(PRODUCT_COLLECTION, embedding_function=get_embedding_function())


def _where(category=None):
    if category:
        return {"$and": [{"is_active": True}, {"category": category}]}
    return {"is_active": True}


def _verify_with_mongo(ids, distances, metadatas, only_in_stock=True):
    """Keep Chroma's order, attach current data from MongoDB, drop inactive/missing/out of stock."""
    current = {p["_id"]: p for p in db.products.find({"_id": {"$in": list(ids)}, "is_active": True})}
    results = []
    for pid, dist, meta in zip(ids, distances, metadatas):
        product = current.get(pid)
        if product is None:
            continue
        if only_in_stock and product.get("stock", 0) <= 0:
            continue
        results.append({
            "product_id": pid,
            "name": product["name"],
            "category": product["category"],
            "price": product["price"],
            "stock": product["stock"],
            "seller_id": product["seller_id"],
            "distance": round(float(dist), 4),
            "similarity": round(1 - float(dist), 4),
        })
    return results


def search_products(query, k=5, category=None, user_id=None, activity_logger=None, only_in_stock=True):
    """RF-31. Natural-language search.

    If user_id and activity_logger are given, a SEARCH event is reported (RF-18 hook:
    pass a function(user_id, query_text) that writes to Cassandra). A logger failure
    never breaks the search.
    """
    if not query or not query.strip():
        return []

    raw = _collection().query(
        query_texts=[query],
        n_results=k + OVERFETCH,
        where=_where(category),
        include=["metadatas", "distances"],
    )
    results = _verify_with_mongo(raw["ids"][0], raw["distances"][0], raw["metadatas"][0], only_in_stock)

    if PRODUCT_MAX_DISTANCE > 0:
        results = [r for r in results if r["distance"] <= PRODUCT_MAX_DISTANCE]
    results = results[:k]

    if user_id and activity_logger:
        try:
            activity_logger(user_id, query)
        except Exception as exc:  # the search must still work if Cassandra is down
            print(f"[warn] search event not recorded: {exc}")
    return results


def similar_products(product_id, k=5, only_in_stock=True):
    """RF-32. Products close to a given product, never including the product itself."""
    collection = _collection()
    source = collection.get(ids=[product_id], include=["embeddings"])
    if len(source["ids"]) == 0:
        return []

    raw = collection.query(
        query_embeddings=source["embeddings"],
        n_results=k + 1 + OVERFETCH,
        where=_where(),
        include=["metadatas", "distances"],
    )
    keep = [(i, d, m) for i, d, m in zip(raw["ids"][0], raw["distances"][0], raw["metadatas"][0])
            if i != product_id]
    if not keep:
        return []
    ids, dists, metas = zip(*keep)
    return _verify_with_mongo(ids, dists, metas, only_in_stock)[:k]
