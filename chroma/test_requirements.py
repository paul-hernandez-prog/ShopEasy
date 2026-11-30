"""Acceptance tests for RF-31 .. RF-35 (ChromaDB).

    python test_requirements.py

Safe to run: it always uses the MongoDB database 'shopeasy_test' (override with
MONGO_TEST_DB) and the Chroma collections '*_test', creates its own test data and
deletes it at the end. Real data is never touched.
The LLM checks are marked SKIP when ANTHROPIC_API_KEY is not set.
Results are written to results/chroma_test_results.txt and .json for the report.
"""
import os

# Must happen before importing the project modules.
os.environ["MONGO_DB"] = os.getenv("MONGO_TEST_DB", "shopeasy_test")
os.environ["COLLECTION_SUFFIX"] = "_test"

import json
import traceback
from datetime import datetime, timezone
from pathlib import Path

from connection import POLICY_COLLECTION, POLICY_MAX_DISTANCE, PRODUCT_COLLECTION, db, get_chroma_client
from embeddings import get_embedding_function
from llm import llm_available
from schema import create_collections
from search import search_products, similar_products
from seed import load_policies
from support import NO_INFO_MESSAGE, answer_question, retrieve_policy
from sync import sync_product, update_description

RESULTS_DIR = Path(__file__).parent / "results"
results = []


def record(rf, name, status, evidence=None):
    results.append({"rf": rf, "test": name, "status": status, "evidence": evidence or {}})
    print(f"{rf} | {name}: {status}")


def check(rf, name, func):
    try:
        ok, evidence = func()
        record(rf, name, "SKIP" if ok is None else ("PASS" if ok else "FAIL"), evidence)
    except Exception as exc:
        record(rf, name, "FAIL", {"error": repr(exc), "trace": traceback.format_exc(limit=3)})


def skip(rf, name, why):
    record(rf, name, "SKIP", {"reason": why})


# ----------------------------------------------------------------- test data
def product(pid, seller, name, category, desc, price=1000, stock=10, active=True, tags=None, attrs=None):
    return {"_id": pid, "seller_id": seller, "name": name, "category": category, "description": desc,
            "price": price, "stock": stock, "is_active": active, "tags": tags or [], "attributes": attrs or {}}


TEST_PRODUCTS = [
    product("tp-shoes-1", "tp-seller-1", "Featherlight Road Runner", "Footwear",
            "Breathable mesh sneakers with a cushioned sole, built for jogging and marathon training."),
    product("tp-shoes-2", "tp-seller-1", "Trail Blazer GTX", "Footwear",
            "Grippy outsole and rock plate protect your feet on rough mountain paths."),
    product("tp-shoes-3", "tp-seller-1", "Cloud Walk Sneakers", "Footwear",
            "Soft memory-foam insole sneakers for all-day comfort, walking and light jogging."),
    product("tp-laptop-1", "tp-seller-2", "UltraBook 14", "Electronics",
            "Lightweight notebook with 16 GB RAM and 512 GB SSD for work and study.",
            attrs={"ram_gb": 16, "storage_gb": 512}),
    product("tp-laptop-2", "tp-seller-2", "Gamer Pro 16", "Electronics",
            "High-refresh laptop with dedicated graphics for gaming and video editing.",
            attrs={"ram_gb": 32, "storage_gb": 1000}),
    product("tp-mouse", "tp-seller-2", "Ergo Wireless Mouse", "Electronics",
            "Ergonomic wireless mouse with silent clicks."),
    product("tp-pan", "tp-seller-3", "Cast Iron Skillet", "Home & Kitchen",
            "Heavy skillet for searing steaks and baking cornbread."),
    product("tp-gear", "tp-seller-1", "Outdoor Essential X1", "Sports",
            "Waterproof canvas bag for carrying books and notebooks."),
    product("tp-old", "tp-seller-1", "Retired Sneaker", "Footwear",
            "Discontinued sneakers for jogging, no longer sold.", stock=0, active=False),
]
TEST_USERS = [
    {"_id": "tp-user-owner", "full_name": "Test Owner", "normalized_email": "tp-owner@example.com", "role": "seller"},
    {"_id": "tp-user-other", "full_name": "Test Other", "normalized_email": "tp-other@example.com", "role": "seller"},
]
TEST_SELLERS = [
    {"_id": "tp-seller-1", "user_id": "tp-user-owner", "store_name": "Test Owner Store", "status": "active"},
    {"_id": "tp-seller-2", "user_id": "tp-user-other", "store_name": "Test Other Store", "status": "active"},
    {"_id": "tp-seller-3", "user_id": "tp-user-none", "store_name": "Test Third Store", "status": "active"},
]


def cleanup_mongo():
    db.products.delete_many({"_id": {"$regex": "^tp-"}})
    db.users.delete_many({"_id": {"$regex": "^tp-"}})
    db.seller_profiles.delete_many({"_id": {"$regex": "^tp-"}})


def setup():
    cleanup_mongo()
    db.users.insert_many([dict(u, password_hash="x", status="active", addresses=[]) for u in TEST_USERS])
    db.seller_profiles.insert_many(TEST_SELLERS)
    db.products.insert_many(TEST_PRODUCTS)
    create_collections(reset=True)
    statuses = {p["_id"]: sync_product(p["_id"]) for p in TEST_PRODUCTS}
    assert set(statuses.values()) == {"reindexed"}, statuses
    load_policies()


def teardown():
    cleanup_mongo()
    client = get_chroma_client()
    for name in (PRODUCT_COLLECTION, POLICY_COLLECTION):
        try:
            client.delete_collection(name)
        except Exception:
            pass


def brief(rows):
    return [{"id": r["product_id"], "distance": r["distance"]} for r in rows]


# --------------------------------------------------------------------- tests
def rf31():
    rows = search_products("comfortable shoes for running", k=3)
    ids = [r["product_id"] for r in rows]
    shoes = {"tp-shoes-1", "tp-shoes-2", "tp-shoes-3"}
    shoe_docs = [p["name"] + " " + p["description"] for p in TEST_PRODUCTS if p["_id"] in shoes]
    no_keyword = not any("running" in d.lower() for d in shoe_docs)
    ok = bool(ids) and ids[0] in shoes and len(shoes & set(ids)) >= 2 and no_keyword
    return ok, {"query": "comfortable shoes for running", "results": brief(rows),
                "word 'running' absent from every shoe text": no_keyword}


def rf31_inactive():
    ids = [r["product_id"] for r in search_products("Retired Sneaker discontinued jogging", k=5)]
    return "tp-old" not in ids, {"results": ids}


def rf31_category():
    rows = search_products("something light to carry to school", k=5, category="Electronics")
    return bool(rows) and all(r["category"] == "Electronics" for r in rows), {"results": brief(rows)}


def rf32():
    rows = similar_products("tp-laptop-1", k=3)
    ids = [r["product_id"] for r in rows]
    ok = bool(rows) and "tp-laptop-1" not in ids and all(r["category"] == "Electronics" for r in rows[:2])
    return ok, {"source": "tp-laptop-1", "results": brief(rows)}


def rf33():
    owner = db.users.find_one({"_id": "tp-user-owner"})
    other = db.users.find_one({"_id": "tp-user-other"})
    new_text = "Vacuum insulated steel flask that keeps drinks cold for 24 hours."
    query = "keeps my water ice cold on a hike"

    def rank():
        ids = [r["product_id"] for r in search_products(query, k=5)]
        return ids.index("tp-gear") + 1 if "tp-gear" in ids else None

    before_rank = rank()
    old_hash = get_chroma_client().get_collection(PRODUCT_COLLECTION, embedding_function=get_embedding_function()) \
        .get(ids=["tp-gear"], include=["metadatas"])["metadatas"][0]["content_hash"]

    denied = update_description(other, "tp-gear", new_text) is None
    untouched = db.products.find_one({"_id": "tp-gear"})["description"].startswith("Waterproof canvas")

    changed = update_description(owner, "tp-gear", new_text)
    after_rank = rank()
    new_hash = get_chroma_client().get_collection(PRODUCT_COLLECTION, embedding_function=get_embedding_function()) \
        .get(ids=["tp-gear"], include=["metadatas"])["metadatas"][0]["content_hash"]

    db.products.update_one({"_id": "tp-gear"}, {"$set": {"price": 1234}})
    price_only = sync_product("tp-gear")

    ok = (denied and untouched and changed and changed["index_status"] == "reindexed"
          and new_hash != old_hash and after_rank == 1 and (before_rank is None or before_rank > 1)
          and price_only == "unchanged")
    return ok, {"query": query, "rank_before": before_rank, "rank_after": after_rank,
                "hash_before": old_hash, "hash_after": new_hash, "other_seller_denied": denied,
                "price_only_change_reindexed": price_only != "unchanged", "price_only_status": price_only}


def rf34_retrieval():
    q = "How long does standard delivery take?"
    chunks = retrieve_policy(q)
    sections = [c["section"] for c in chunks]
    ok = (chunks[0]["policy_type"] == "shipping" and "Delivery times" in sections
          and chunks[0]["distance"] <= POLICY_MAX_DISTANCE)
    return ok, {"question": q, "retrieved": [{k: c[k] for k in ("chunk_id", "section", "distance")} for c in chunks]}


def rf34_llm():
    q = "How long does standard delivery take?"
    res = answer_question(q)
    text = res["answer"] or ""
    ok = (res["grounded"] and any(s["source_doc"] == "shipping_policy.md" for s in res["sources"])
          and "3" in text and "5" in text)
    return ok, {"question": q, "answer": text, "sources": [s["chunk_id"] for s in res["sources"]]}


def rf35_retrieval():
    q = "How many days do I have to send back an item?"
    chunks = retrieve_policy(q)
    sections = [c["section"] for c in chunks]
    ok = chunks[0]["policy_type"] == "returns" and "Return window" in sections
    return ok, {"question": q, "retrieved": [{k: c[k] for k in ("chunk_id", "section", "distance")} for c in chunks]}


def rf35_llm():
    q = "How many days do I have to send back an item?"
    res = answer_question(q)
    text = res["answer"] or ""
    ok = res["grounded"] and any(s["source_doc"] == "returns_policy.md" for s in res["sources"]) and "30" in text
    return ok, {"question": q, "answer": text, "sources": [s["chunk_id"] for s in res["sources"]]}


def rf35_outside():
    q = "Who won the football match yesterday?"
    res = answer_question(q)
    ok = res["reason"] == "below_threshold" and res["answer"] == NO_INFO_MESSAGE and res["sources"] == []
    return ok, {"question": q, "reason": res["reason"], "answer": res["answer"],
                "closest": res["retrieved"][0]["distance"], "threshold": POLICY_MAX_DISTANCE}


def rf35_borderline():
    q = "Do you offer a warranty extension on laptops?"
    res = answer_question(q)
    if res["reason"] == "llm_unavailable":
        return None, {"question": q, "reason": "passed the distance threshold; the LLM is needed to decide"}
    ok = res["answer"] == NO_INFO_MESSAGE and res["sources"] == []
    return ok, {"question": q, "reason": res["reason"], "answer": res["answer"]}


# ---------------------------------------------------------------------- main
if __name__ == "__main__":
    print("\n--- CHROMADB TESTS ---")
    setup()
    try:
        check("RF-31", "natural-language search finds shoes without keyword match", rf31)
        check("RF-31", "inactive products are excluded (extra)", rf31_inactive)
        check("RF-31", "category filter (extra)", rf31_category)
        check("RF-32", "similar products exclude the source", rf32)
        check("RF-33", "description change refreshes the embedding", rf33)
        check("RF-34", "shipping question retrieves the right chunk", rf34_retrieval)
        check("RF-35", "returns question retrieves the right chunk", rf35_retrieval)
        check("RF-35", "question outside the policies gets the defined answer", rf35_outside)

        if llm_available():
            check("RF-34", "LLM answer grounded in shipping chunk with source", rf34_llm)
            check("RF-35", "LLM answer grounded in returns chunk with source", rf35_llm)
            check("RF-35", "plausible but uncovered question -> no invented answer", rf35_borderline)
        else:
            for rf, name in [("RF-34", "LLM answer grounded in shipping chunk with source"),
                             ("RF-35", "LLM answer grounded in returns chunk with source"),
                             ("RF-35", "plausible but uncovered question -> no invented answer")]:
                skip(rf, name, "ANTHROPIC_API_KEY not set")
    finally:
        teardown()

    passed = sum(r["status"] == "PASS" for r in results)
    failed = sum(r["status"] == "FAIL" for r in results)
    skipped = sum(r["status"] == "SKIP" for r in results)
    summary = f"Total: {passed} passed | {failed} failed | {skipped} skipped"
    print("\n" + summary)

    RESULTS_DIR.mkdir(exist_ok=True)
    meta = {"run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "embedding_backend": os.getenv("EMBEDDING_BACKEND", "onnx"),
            "embedding_model": "all-MiniLM-L6-v2", "distance": "cosine",
            "llm_model": os.getenv("LLM_MODEL", "claude-haiku-5-5") if llm_available() else None,
            "policy_max_distance": POLICY_MAX_DISTANCE, "summary": summary}
    (RESULTS_DIR / "chroma_test_results.json").write_text(
        json.dumps({"meta": meta, "tests": results}, indent=2, ensure_ascii=False), encoding="utf-8")
    lines = [f"ChromaDB acceptance tests - {meta['run_at']}",
             f"Embedding: {meta['embedding_model']} ({meta['embedding_backend']}), cosine | LLM: {meta['llm_model']}",
             ""]
    for r in results:
        lines.append(f"[{r['status']}] {r['rf']} - {r['test']}")
        for k, v in r["evidence"].items():
            if k != "trace":
                lines.append(f"      {k}: {v}")
    lines += ["", summary]
    (RESULTS_DIR / "chroma_test_results.txt").write_text("\n".join(lines), encoding="utf-8")
    print("Results written to results/chroma_test_results.txt and .json")
    raise SystemExit(1 if failed else 0)
