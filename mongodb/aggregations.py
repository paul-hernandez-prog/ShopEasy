from connection import db
from users import login
from pprint import pprint

def sales_summary():

    pipeline = [
        {
            "$match": {
                "status": {
                    "$in": [
                        "paid",
                        "processing",
                        "shipped",
                        "delivered"
                    ]
                }
            }
        },
        {
            "$group": {
                "_id": "$seller_id",
                "total_sales": {"$sum": "$total_amount"},
                "total_orders": {"$sum": 1}
            }
        }
    ]

    return list(db.orders.aggregate(pipeline))

def top_products_by_category():

    pipeline = [
        {
            "$match": {
                "status": {
                    "$in": ["paid", "processing", "shipped", "delivered"]
                }
            }
        },
        {
            "$unwind": "$items"
        },
        {
            "$group": {
                "_id": {
                    "category": "$items.category",
                    "product_id": "$items.product_id"
                },
                "units_sold": {"$sum": "$items.quantity"}
            }
        },
        {
            "$sort": {
                "_id.category": 1,
                "units_sold": -1
            }
        }
    ]

    return list(db.orders.aggregate(pipeline))

def order_history(user):

    pipeline = [
        {
            "$match": {
                "user_id": user["_id"]
            }
        },
        {
            "$lookup": {
                "from": "seller_profiles",
                "localField": "seller_id",
                "foreignField": "_id",
                "as": "seller"
            }
        },
        {
            "$sort": {"created_at": -1}
        },
        {
            "$project": {
                "_id": 1,
                "seller.store_name": 1,
                "total_amount": 1,
                "status": 1,
                "created_at": 1
            }
        }
    ]

    return list(db.orders.aggregate(pipeline))

if __name__ == "__main__":
    buyer = login("john@example.com", "123456")

    print("\n--- ORDER HISTORY ---")
    pprint(order_history(buyer))

    print("\n--- SALES SUMMARY ---")
    pprint(sales_summary())

    print("\n--- TOP PRODUCTS ---")
    pprint(top_products_by_category())
    