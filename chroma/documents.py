"""Read documents straight from ChromaDB (lab Task 2: get all / get by ID).

Works on both collections:
  products -> product_semantic_index (one record per MongoDB product)
  policies -> support_policy_index   (one record per policy chunk)
"""
from connection import POLICY_COLLECTION, PRODUCT_COLLECTION, get_chroma_client
from embeddings import get_embedding_function

COLLECTIONS = {"products": PRODUCT_COLLECTION, "policies": POLICY_COLLECTION}


def _collection(kind):
    return get_chroma_client().get_collection(COLLECTIONS[kind], embedding_function=get_embedding_function())


def list_documents(kind="products", limit=None, offset=0):
    """Get ALL documents of a collection (paginated with limit/offset).

    Returns {"total": N, "items": [{"id", "document", "metadata"}, ...]}.
    """
    col = _collection(kind)
    raw = col.get(include=["documents", "metadatas"], limit=limit, offset=offset)
    items = [{"id": i, "document": d, "metadata": m}
             for i, d, m in zip(raw["ids"], raw["documents"], raw["metadatas"])]
    items.sort(key=lambda x: x["id"])
    return {"total": col.count(), "items": items}


def get_document(doc_id, kind="products", with_embedding=False):
    """Get ONE document by ID. Returns None if the ID does not exist."""
    include = ["documents", "metadatas"] + (["embeddings"] if with_embedding else [])
    raw = _collection(kind).get(ids=[doc_id], include=include)
    if len(raw["ids"]) == 0:
        return None
    doc = {"id": raw["ids"][0], "document": raw["documents"][0], "metadata": raw["metadatas"][0]}
    if with_embedding:
        vector = raw["embeddings"][0]
        doc["embedding_dim"] = len(vector)
        doc["embedding_head"] = [round(float(x), 4) for x in vector[:5]]
    return doc