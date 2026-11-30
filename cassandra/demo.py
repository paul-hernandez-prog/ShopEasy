import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent / "mongodb"))

import orders
import products
import users
from connection import db

import hooks
from activity import ActivityStore, month_of, months_between, utc
from cassandra_db import KEYSPACE, connect

BUYER = ("buyer@example.com", "Demo1234")
SELLER = ("seller@example.com", "Demo1234")
NEXT_STATUS = {"paid": "processing", "processing": "shipped", "shipped": "delivered"}


def fmt(value):
    return value.strftime("%Y-%m-%d %H:%M:%S") if hasattr(value, "strftime") else value


def show(rows, columns):
    if not rows:
        print("  (no rows)")
    for row in rows:
        print("  " + " | ".join(f"{fmt(row[c]) or '-'}" for c in columns))


def login(store, email, password):
    # RF-19: a LOGIN event is written only if MongoDB accepts the credentials.
    user = hooks.login_and_record(store, users.login, email, password)
    print("LOGIN event recorded" if user else "No event recorded")


def view(store, product_id):
    # RF-17
    buyer = users.login(*BUYER)
    product = hooks.view_and_record(store, products.get_product, buyer, product_id)
    print(f"Viewed: {product['name']}" if product else "Product not found")
    print("PRODUCT_VIEW event recorded" if product else "No event recorded")


def search(store, category):
    # RF-18
    buyer = users.login(*BUYER)
    search_fn = lambda query: products.list_products(category=query.strip())
    results = hooks.search_and_record(store, search_fn, buyer, category)
    print(f"Search '{category}': {len(results)} product(s)")
    print("SEARCH event recorded")


def activity(store, start=None, end=None):
    # RF-22: the buyer's own events in [start, end), newest first.
    buyer = users.login(*BUYER)
    end = utc(datetime.fromisoformat(end)) if end else utc() + timedelta(minutes=1)
    start = utc(datetime.fromisoformat(start)) if start else end - timedelta(days=30)
    print(f"Events of {buyer['_id']} from {fmt(start)} to {fmt(end)}")
    print(f"Month partitions read: {months_between(start, end)}")
    show(store.get_user_activity(buyer, start, end),
         ["event_time", "event_type", "product_id", "search_query"])


def status(store, new_status=None):
    # RF-20: advance the seller's latest order; rejected transitions write nothing.
    seller = users.login(*SELLER)
    profile = db.seller_profiles.find_one({"user_id": seller["_id"]})
    order = db.orders.find_one({"seller_id": profile["_id"]}, sort=[("created_at", -1)])
    if order is None:
        print("No orders yet: place an order with checkout first")
        return
    new_status = new_status or NEXT_STATUS.get(order["status"], "processing")
    accepted = hooks.change_status_and_record(
        store, db, orders.update_order_status, seller, order["_id"], new_status)
    print(f"Order {order['_id']}: {order['status']} -> {new_status}",
          "ACCEPTED" if accepted else "REJECTED (nothing recorded)")
    print("Status history (newest first):")
    show(store.get_order_timeline(order["_id"]),
         ["changed_at", "old_status", "new_status", "changed_by"])


def price(store, product_id, new_price):
    # RF-21
    seller = users.login(*SELLER)
    new_price = float(new_price) if "." in new_price else int(new_price)
    accepted = hooks.change_price_and_record(
        store, db, products.update_price, seller, product_id, new_price)
    print(f"{product_id} -> {new_price}:", "ACCEPTED" if accepted else "REJECTED (nothing recorded)")
    month = month_of(utc())
    print(f"Price history for {month} (newest first):")
    show(store.get_price_history(product_id, month),
         ["changed_at", "old_price", "new_price", "currency", "changed_by"])


COMMANDS = {"login": login, "view": view, "search": search,
            "activity": activity, "status": status, "price": price}

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        print("Usage: python demo.py login|view|search|activity|status|price [args]")
        sys.exit(1)
    cluster, session = connect(KEYSPACE)
    COMMANDS[sys.argv[1]](ActivityStore(session), *sys.argv[2:])
    cluster.shutdown()
