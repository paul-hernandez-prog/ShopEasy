"""Command-line client for the ChromaDB part of ShopEasy.

    python cli.py search "comfortable shoes for running" [-k 5] [--category Footwear]
    python cli.py similar product-201 [-k 5]
    python cli.py ask "How long does standard delivery take?" [--type shipping|returns]
    python cli.py update-description product-201 "New description" --seller-email sportzone@example.com
    python cli.py reindex product-201        # re-sync one product from MongoDB
    python cli.py remove product-201         # delete its search record
    python cli.py stats
    python cli.py demo                       # the full workflow, for the live demo
"""
import argparse

from connection import POLICY_COLLECTION, PRODUCT_COLLECTION, db, get_chroma_client
from embeddings import get_embedding_function
from search import search_products, similar_products
from support import answer_question
from sync import delete_product_index, sync_product, update_description


def print_products(results):
    if not results:
        print("  (no products found)")
    for n, r in enumerate(results, 1):
        print(f"  {n}. {r['product_id']:<12} {r['name']:<40} ${r['price']:>7}  "
              f"[{r['category']}]  distance={r['distance']}")


def print_answer(result):
    print("\nAnswer:")
    print(" ", result["answer"] if result["answer"] else "(LLM not configured: showing retrieved passages only)")
    print(f"Reason: {result['reason']}")
    if result["sources"]:
        print("Sources:")
        for s in result["sources"]:
            mark = " (cited)" if s.get("cited") else ""
            print(f"  - {s['chunk_id']} | {s['source_doc']} > {s['section']} | distance={s['distance']}{mark}")
    elif result["retrieved"]:
        best = result["retrieved"][0]
        print(f"Closest passage was {best['chunk_id']} at distance {best['distance']} (too far).")


def cmd_stats(_):
    client, ef = get_chroma_client(), get_embedding_function()
    for name in (PRODUCT_COLLECTION, POLICY_COLLECTION):
        col = client.get_collection(name, embedding_function=ef)
        print(f"{name}: {col.count()} records, space={col.configuration['hnsw']['space']}")
    print(f"MongoDB products: {db.products.count_documents({})}")


def cmd_update(args):
    user = db.users.find_one({"normalized_email": args.seller_email.strip().lower()})
    if user is None:
        print("Seller not found")
        return
    update_description(user, args.product_id, args.description)


def cmd_demo(_):
    steps = [("Natural-language search (RF-31)", "comfortable shoes for running"),
             ("Another query with different words than the catalog", "something to keep my drink cold on a hike")]
    for title, query in steps:
        print(f"\n== {title}: \"{query}\"")
        print_products(search_products(query, k=3))

    print("\n== Similar products to product-112, Ultralight Laptop (RF-32)")
    print_products(similar_products("product-112", k=3))

    for title, question in [("Shipping question (RF-34)", "How long does standard delivery take?"),
                            ("Returns question (RF-35)", "Can I return something after 30 days?"),
                            ("Question outside the policies (RF-35)", "Who won the football match yesterday?")]:
        print(f"\n== {title}: \"{question}\"")
        print_answer(answer_question(question))


def main():
    parser = argparse.ArgumentParser(description="ShopEasy - ChromaDB client")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("search"); p.add_argument("query"); p.add_argument("-k", type=int, default=5)
    p.add_argument("--category")
    p.set_defaults(func=lambda a: print_products(search_products(a.query, a.k, a.category)))

    p = sub.add_parser("similar"); p.add_argument("product_id"); p.add_argument("-k", type=int, default=5)
    p.set_defaults(func=lambda a: print_products(similar_products(a.product_id, a.k)))

    p = sub.add_parser("ask"); p.add_argument("question"); p.add_argument("--type", choices=["shipping", "returns"])
    p.set_defaults(func=lambda a: print_answer(answer_question(a.question, policy_type=a.type)))

    p = sub.add_parser("update-description"); p.add_argument("product_id"); p.add_argument("description")
    p.add_argument("--seller-email", required=True); p.set_defaults(func=cmd_update)

    p = sub.add_parser("reindex"); p.add_argument("product_id")
    p.set_defaults(func=lambda a: print("Index status:", sync_product(a.product_id)))

    p = sub.add_parser("remove"); p.add_argument("product_id")
    p.set_defaults(func=lambda a: (delete_product_index(a.product_id), print("Removed from index")))

    sub.add_parser("stats").set_defaults(func=cmd_stats)
    sub.add_parser("demo").set_defaults(func=cmd_demo)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
