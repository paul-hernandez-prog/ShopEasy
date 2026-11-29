from connection import client
import json
from pprint import pprint
from pymongo import MongoClient
import os

mongo = MongoClient(os.getenv("MONGO_URI"))
db = mongo[os.getenv("DGRAPH_MONGO_DB")]

def show_purchases():
    query = """
    {
        users(func: has(user_id)) {
            user_id
            name
            purchased {
                product_id
                name
            }
        }
    }
    """

    txn = client.txn(read_only=True)

    try:
        result = txn.query(query)
        return json.loads(result.json)
    finally:
        txn.discard()

def recommend_products(user_id):
    query = """
    query recommendations($id: string) {

        var(func: eq(user_id, $id)) {
            paths as math(1)

            owned as purchased {
                categories as in_category

                ~purchased @filter(NOT eq(user_id, $id)) {
                    candidates as purchased {
                        overlap as math(paths)
                    }
                }
            }
        }

        var(func: uid(candidates))
            @filter(NOT uid(owned)) {

            bonus as count(in_category @filter(uid(categories)))

            score as math(2 * overlap + bonus)
        }

        recommendations(
            func: uid(candidates),
            orderdesc: val(score)
        ) @filter(NOT uid(owned)) {
            product_id
            name
            shared_purchases: val(overlap)
            category_bonus: val(bonus)
            score: val(score)
        }
    }
    """

    txn = client.txn(read_only=True)

    try:
        result = txn.query(
            query, variables={"$id": user_id}
        )

        data = json.loads(result.json)

        recommendations = []

        for item in data["recommendations"]:

            product = db.products.find_one({
                "_id": item["product_id"],
                "is_active": True,
                "stock": {"$gt": 0}
            })

            if product:
                item["reason"] = "Customers with similar purchases also bought this"

                if item.get("category_bonus", 0) == 1:
                    item["reason"] += " and it matches your interests"

                recommendations.append(item)

        return {"recommendations": recommendations}
    finally:
        txn.discard()

if __name__ == "__main__":
    print("--- PURCHASE HISTORY ---")
    pprint(show_purchases())

    print("\n--- RECOMMENDATIONS ---")
    pprint(recommend_products("user-1"))