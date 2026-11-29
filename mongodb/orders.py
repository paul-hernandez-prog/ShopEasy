from connection import db, client
from datetime import datetime, timezone
from uuid import uuid4
from pymongo.errors import PyMongoError
from users import login
from products import get_product
from products import update_price
from carts import get_cart
from pprint import pprint
import subprocess
import sys
import os
from pathlib import Path

def sync_dgraph():
    if db.name != "shopeasy":
        return

    script = Path(__file__).resolve().parent.parent / "dgraph" / "seed.py"

    try:
        subprocess.run(
            [sys.executable, str(script)],
            env={**os.environ, "DGRAPH_MONGO_DB": db.name},
            check=True
        )
    except (OSError, subprocess.CalledProcessError):
        print("Dgraph synchronization failed")

def checkout(user, shipping_address):

    if user["role"] != "buyer":
        return False

    try:
        with client.start_session() as session:
            with session.start_transaction():

                cart = db.carts.find_one(
                    {"user_id": user["_id"]},
                    session=session
                )

                if not cart or not cart["items"]:
                    raise ValueError("Empty cart")

                orders = {}

                for item in cart["items"]:

                    product = db.products.find_one(
                        {
                            "_id": item["product_id"],
                            "is_active": True
                        },
                        session=session
                    )

                    quantity = item["quantity"]

                    if not product or quantity > product["stock"]:
                        raise ValueError("Not enough stock or invalid product")

                    result = db.products.update_one(
                        {
                            "_id": product["_id"],
                            "stock": {"$gte": quantity}
                        },
                        {"$inc": {"stock": -quantity}},
                        session=session
                    )

                    if result.matched_count == 0:
                        raise ValueError("Not enough stock")

                    snapshot = {
                        "product_id": product["_id"],
                        "product_name": product["name"],
                        "category": product["category"],
                        "unit_price": product["price"],
                        "quantity": quantity,
                        "subtotal": product["price"] * quantity
                    }

                    seller_id = product["seller_id"]

                    if seller_id not in orders:
                        orders[seller_id] = []

                    orders[seller_id].append(snapshot)

                for seller_id, items in orders.items():

                    order = {
                        "_id": str(uuid4()),
                        "user_id": user["_id"],
                        "seller_id": seller_id,
                        "items": items,
                        "total_amount": sum(
                            item["subtotal"] for item in items
                        ),
                        "shipping_address": shipping_address,
                        "currency": "MXN",
                        "status": "paid",
                        "created_at": datetime.now(timezone.utc)
                    }

                    db.orders.insert_one(
                        order, session=session
                    )

                db.carts.update_one(
                    {"user_id": user["_id"]},
                    {"$set": {
                        "items": [],
                        "updated_at": datetime.now(timezone.utc)
                    }},
                    session=session
                )

        print("Checkout completed successfully")
        sync_dgraph()
        return True

    except (ValueError, PyMongoError) as error:
        print(f"Checkout failed: {error}")
        return False
    
def get_orders(user):
    return list(
        db.orders.find({
            "user_id": user["_id"]
        }).sort("created_at", -1)
    )
    
def get_order_details(user, order_id):
    return db.orders.find_one({
        "_id": order_id,
        "user_id": user["_id"]
    })
    
def update_order_status(user, order_id, new_status):

    if user["role"] != "seller":
        return False

    seller = db.seller_profiles.find_one({
        "user_id": user["_id"],
        "status": "active"
    })

    if seller is None:
        return False

    order = db.orders.find_one({
        "_id": order_id,
        "seller_id": seller["_id"]
    })

    if order is None:
        print("Order not found or access denied")
        return False

    transitions = {
        "paid": ["processing"],
        "processing": ["shipped"],
        "shipped": ["delivered"],
        "delivered": []
    }

    current_status = order["status"]

    if new_status not in transitions.get(current_status, []):
        print("Invalid status transition")
        return False

    result = db.orders.update_one(
        {
            "_id": order_id,
            "seller_id": seller["_id"],
            "status": current_status
        },
        {"$set": {"status": new_status}}
    )

    if result.matched_count == 0:
        return False

    print("Order status updated successfully")
    return True    

if __name__ == "__main__":
    buyer = login("john@example.com", "123456")
    seller = login("seller@example.com", "Demo1234")
    order = db.orders.find_one(
        {"user_id": buyer["_id"]},
        sort=[("created_at", -1)]
    )
    update_price(seller, "product-102", 700)
    order = db.orders.find_one({"_id": order["_id"]})
    print("Current price:", get_product("product-102")["price"])
    print("Historical price:", order["items"][0]["unit_price"])
    print("Order total:", order["total_amount"])
    