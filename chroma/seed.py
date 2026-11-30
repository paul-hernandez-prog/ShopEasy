"""Load Chroma from MongoDB (products) and from data/policies (support chunks).

Product IDs are the MongoDB _id values, so the same ID identifies a product in
MongoDB, Dgraph, Cassandra and Chroma. The load is idempotent: only records whose
content_hash changed are re-embedded, and records deleted from MongoDB are pruned.
"""
from connection import POLICY_COLLECTION, PRODUCT_COLLECTION, db, get_chroma_client
from embeddings import build_product_text, get_embedding_function, product_metadata
from policies import load_policy_chunks


def load_products() -> dict:
    collection = get_chroma_client().get_collection(PRODUCT_COLLECTION, embedding_function=get_embedding_function())
    existing = collection.get(include=["metadatas"])
    known = {i: (m or {}).get("content_hash") for i, m in zip(existing["ids"], existing["metadatas"])}

    ids, documents, metadatas = [], [], []
    mongo_ids = set()
    for product in db.products.find():
        mongo_ids.add(product["_id"])
        text = build_product_text(product)
        meta = product_metadata(product, text)
        if known.get(product["_id"]) == meta["content_hash"]:
            continue
        ids.append(product["_id"])
        documents.append(text)
        metadatas.append(meta)

    for start in range(0, len(ids), 64):
        collection.upsert(ids=ids[start:start + 64], documents=documents[start:start + 64],
                          metadatas=metadatas[start:start + 64])

    stale = [i for i in known if i not in mongo_ids]
    if stale:
        collection.delete(ids=stale)

    return {"indexed": len(ids), "unchanged": len(mongo_ids) - len(ids), "pruned": len(stale),
            "total": collection.count()}


def load_policies() -> dict:
    collection = get_chroma_client().get_collection(POLICY_COLLECTION, embedding_function=get_embedding_function())
    chunks = load_policy_chunks()
    collection.upsert(ids=[c["id"] for c in chunks], documents=[c["document"] for c in chunks],
                      metadatas=[c["metadata"] for c in chunks])
    wanted = {c["id"] for c in chunks}
    stale = [i for i in collection.get()["ids"] if i not in wanted]
    if stale:
        collection.delete(ids=stale)
    return {"chunks": len(chunks), "pruned": len(stale), "total": collection.count()}


if __name__ == "__main__":
    print("Products:", load_products())
    print("Policies:", load_policies())
    print("Chroma dataset loaded successfully")
