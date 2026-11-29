from connection import client
from seed import save_node, create_edge
from recommendations import recommend_products, db
from uuid import uuid4
import json


def query(dql):
    txn = client.txn(read_only=True)
    try:
        return json.loads(txn.query(dql).json)
    finally:
        txn.discard()


def run_test(name, condition):
    print(f"{name}: {'PASS' if condition else 'FAIL'}")
    return int(condition)


if __name__ == "__main__":
    if db.name != "shopeasy_test":
        raise RuntimeError("Use DGRAPH_MONGO_DB=shopeasy_test")

    prefix = f"test-{uuid4().hex}-"
    nodes = []
    product_ids = {}
    products = {}

    def add_node(predicate, key, node_type):
        uid = save_node(predicate, prefix + key, node_type, key)
        nodes.append(uid)
        return uid

    try:
        # Isolated graph: no edges to the existing demo nodes.
        a = add_node("user_id", "buyer-a", "User")
        b = add_node("user_id", "buyer-b", "User")
        c = add_node("user_id", "buyer-c", "User")
        seller = add_node("seller_id", "seller", "Seller")
        electronics = add_node("category_id", "electronics", "Category")
        accessories = add_node("category_id", "accessories", "Category")

        template = db.products.find_one({"_id": "product-101"})
        if template is None:
            raise RuntimeError("Run MongoDB schema.py and seed.py in shopeasy_test first")

        for name in ["laptop", "keyboard", "mouse", "monitor", "bag"]:
            product_ids[name] = prefix + name
            products[name] = add_node("product_id", name, "Product")
            category = accessories if name == "bag" else electronics
            create_edge(products[name], "in_category", category)
            create_edge(seller, "sells", products[name])

            # Availability is checked in MongoDB by recommend_products().
            product = template.copy()
            product.update({
                "_id": product_ids[name], "name": name,
                "category": "Accessories" if name == "bag" else "Electronics",
                "seller_id": prefix + "seller", "stock": 10, "is_active": True
            })
            db.products.insert_one(product)

        for buyer, names in [
            (a, ["laptop", "keyboard"]),
            (b, ["laptop", "keyboard", "mouse"]),
            (c, ["laptop", "monitor", "bag"])
        ]:
            for name in names:
                create_edge(buyer, "purchased", products[name])

        # Repeated purchase relationship must not duplicate the edge.
        create_edge(a, "purchased", products["laptop"])

        data = query(f"""{{
            buyer(func: uid({a})) {{ purchased {{ product_id }} }}
            product(func: uid({products['mouse']})) {{ in_category {{ category_id }} }}
            seller(func: uid({seller})) {{ sells {{ product_id }} }}
        }}""")

        owned = [p["product_id"] for p in data["buyer"][0]["purchased"]]
        category = data["product"][0]["in_category"]["category_id"]
        sold = {p["product_id"] for p in data["seller"][0]["sells"]}
        result = recommend_products(prefix + "buyer-a")["recommendations"]
        by_id = {p["product_id"]: p for p in result}
        mouse = by_id.get(product_ids["mouse"], {})
        monitor = by_id.get(product_ids["monitor"], {})
        bag = by_id.get(product_ids["bag"], {})
        expected = {product_ids[n] for n in ["mouse", "monitor", "bag"]}

        print("\n--- DGRAPH TESTS ---")
        passed = 0
        passed += run_test("RF-23 Purchase edges", sorted(owned) == sorted([product_ids["laptop"], product_ids["keyboard"]]))
        passed += run_test("RF-24 Category edges", category == prefix + "electronics")
        passed += run_test("RF-25 Seller edges", sold == set(product_ids.values()))
        passed += run_test("RF-26 Co-purchase", set(by_id) == expected)
        passed += run_test("RF-27 Purchase overlap", mouse.get("shared_purchases") == 2 and monitor.get("shared_purchases") == 1 and bag.get("shared_purchases") == 1)
        passed += run_test("RF-28 Scoring", [p["product_id"] for p in result] == [product_ids[n] for n in ["mouse", "monitor", "bag"]] and mouse.get("score") == 5 and monitor.get("score") == 3 and bag.get("score") == 2 and mouse.get("category_bonus") == 1 and bag.get("category_bonus", 0) == 0)
        passed += run_test("RF-29 Exclusion", not (set(owned) & set(by_id)))
        passed += run_test("RF-30 Explanation", set(by_id) == expected and all(p.get("reason") for p in result))

        print("\n--- RECOMMENDATION RESULTS ---")
        for item in result:
            print(item["name"], "score:", item.get("score"), "reason:", item.get("reason"))

        db.products.update_one({"_id": product_ids["mouse"]}, {"$set": {"stock": 0}})
        available = recommend_products(prefix + "buyer-a")["recommendations"]
        run_test("Availability (additional)", {p["product_id"] for p in available} == {product_ids["monitor"], product_ids["bag"]})
        print(f"\nTotal: {passed}/8 passed | {8-passed} failed")

    finally:
        # Delete only the nodes and products created by this run.
        try:
            if nodes:
                txn = client.txn()
                try:
                    txn.mutate(del_nquads="\n".join(f"<{uid}> * * ." for uid in nodes), commit_now=True)
                finally:
                    txn.discard()
        finally:
            db.products.delete_many({"_id": {"$in": list(product_ids.values())}})
