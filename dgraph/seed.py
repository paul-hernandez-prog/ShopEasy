from connection import client
from pymongo import MongoClient
import os
import json

mongo = MongoClient(os.getenv("MONGO_URI"))
db = mongo[os.getenv("DGRAPH_MONGO_DB")]


def save_node(predicate, external_id, node_type, name):
    txn = client.txn()

    try:
        query = f"""
        query find($id: string) {{
            nodes(func: eq({predicate}, $id)) {{
                uid
            }}
        }}
        """

        result = txn.query(
            query, variables={"$id": external_id}
        )

        nodes = json.loads(result.json)["nodes"]

        uid = nodes[0]["uid"] if nodes else "_:node"

        node = {
            "uid": uid,
            "dgraph.type": node_type,
            predicate: external_id,
            "name": name
        }

        response = txn.mutate(
            set_obj=node, commit_now=True
        )

        if nodes:
            return uid

        return response.uids["node"]

    finally:
        txn.discard()


def create_edge(source, predicate, target):
    txn = client.txn()

    try:
        txn.mutate(
            set_obj={
                "uid": source,
                predicate: {"uid": target}
            },
            commit_now=True
        )
    finally:
        txn.discard()


if __name__ == "__main__":

    users = {}
    products = {}
    sellers = {}
    categories = {}

    for user in db.users.find():
        users[user["_id"]] = save_node(
            "user_id", user["_id"],
            "User", user["full_name"]
        )

    print("Users loaded:", len(users))

    for seller in db.seller_profiles.find():
        sellers[seller["_id"]] = save_node(
            "seller_id", seller["_id"],
            "Seller", seller["store_name"]
        )

    print("Sellers loaded:", len(sellers))

    for product in db.products.find():

        category = product["category"].strip().lower()

        if category not in categories:
            categories[category] = save_node(
                "category_id", category,
                "Category", product["category"]
            )

        uid = save_node(
            "product_id", product["_id"],
            "Product", product["name"]
        )

        products[product["_id"]] = uid

        create_edge(
            uid, "in_category", categories[category]
        )

        create_edge(
            sellers[product["seller_id"]],
            "sells", uid
        )

    print("Products loaded:", len(products))
    print("Categories loaded:", len(categories))

    purchases = set()

    for order in db.orders.find({
        "status": {
            "$in": ["paid", "processing", "shipped", "delivered"]
        }
    }):
        for item in order["items"]:
            purchases.add((
                order["user_id"], item["product_id"]
            ))

    for user_id, product_id in purchases:
        create_edge(
            users[user_id],
            "purchased",
            products[product_id]
        )

    print("Purchase relationships loaded:", len(purchases))
    print("Dataset loaded successfully")