import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

sys.path.append(str(Path(__file__).resolve().parent.parent / "mongodb"))

import orders
import products
import users
from connection import db

import hooks
from activity import ActivityStore, month_of, utc
from cassandra_db import connect
from schema import apply_schema

# Only run against the test databases.
if db.name != "shopeasy_test":
    raise RuntimeError("Set MONGO_DB=shopeasy_test before running tests")

KEYSPACE = "shopeasy_test"
cluster, session = connect()
session.execute(f"DROP KEYSPACE IF EXISTS {KEYSPACE}")
apply_schema(session, KEYSPACE)
store = ActivityStore(session)

buyer = users.login("buyer@example.com", "Demo1234")
seller = users.login("seller@example.com", "Demo1234")
start = utc() - timedelta(seconds=1)


def events(user, event_type):
    rows = store.get_user_activity(user, start, utc() + timedelta(seconds=1))
    return [row for row in rows if row["event_type"] == event_type]


def test_rf17():
    hooks.view_and_record(store, products.get_product, buyer, "product-101")
    hooks.view_and_record(store, products.get_product, None, "product-101")
    views = events(buyer, "PRODUCT_VIEW")
    return (len(views) == 1 and views[0]["product_id"] == "product-101"
            and views[0]["event_time"].replace(tzinfo=timezone.utc) >= start)


def test_rf18():
    search = lambda query: products.list_products(category=query.strip())
    hooks.search_and_record(store, search, buyer, " Electronics ")
    searches = events(buyer, "SEARCH")
    return (len(searches) == 1 and searches[0]["search_query"] == "Electronics"
            and not events(seller, "SEARCH"))


def test_rf19():
    failed = hooks.login_and_record(store, users.login, "seller@example.com", "wrong")
    user = hooks.login_and_record(store, users.login, "seller@example.com", "Demo1234")
    return failed is None and user is not None and len(events(seller, "LOGIN")) == 1


def test_rf20():
    order_id = "test-order-" + uuid4().hex
    db.orders.insert_one({
        "_id": order_id, "user_id": buyer["_id"], "seller_id": "seller-1",
        "items": [{"product_id": "product-101", "product_name": "Laptop 14-inch",
                   "category": "Electronics", "unit_price": 15000,
                   "quantity": 1, "subtotal": 15000}],
        "total_amount": 15000, "status": "paid",
        "created_at": datetime.now(timezone.utc)})
    try:
        record = lambda user, status: hooks.change_status_and_record(
            store, db, orders.update_order_status, user, order_id, status)
        rejected = not record(buyer, "processing") and not record(seller, "delivered")
        accepted = record(seller, "processing")
        timeline = [(r["old_status"], r["new_status"], r["changed_by"])
                    for r in store.get_order_timeline(order_id)]
        return rejected and accepted and timeline == [("paid", "processing", "seller-1")]
    finally:
        db.orders.delete_one({"_id": order_id})


def test_rf21():
    original = db.products.find_one({"_id": "product-101"})["price"]
    try:
        record = lambda user, price: hooks.change_price_and_record(
            store, db, products.update_price, user, "product-101", price)
        rejected = not record(buyer, 1) and not record(seller, -5)
        accepted = record(seller, original + 500)
        history = store.get_price_history("product-101", month_of(utc()))
        return (rejected and accepted and len(history) == 1
                and history[0]["old_price"] == Decimal(str(original))
                and history[0]["new_price"] == Decimal(str(original + 500)))
    finally:
        db.products.update_one({"_id": "product-101"}, {"$set": {"price": original}})


def test_rf22():
    def at(*args):
        return datetime(*args, tzinfo=timezone.utc)

    me, other = {"_id": "test-user-a"}, {"_id": "test-user-b"}
    for user, time in [(me, at(2026, 10, 19, 23, 59)),   # before the range
                       (me, at(2026, 10, 20)),           # start is included
                       (me, at(2026, 10, 25, 18, 30)),
                       (me, at(2026, 11, 2, 9, 15)),
                       (me, at(2026, 11, 10)),           # end is excluded
                       (other, at(2026, 11, 1))]:        # another user
        store.log_login(user["_id"], at=time)
    rows = store.get_user_activity(me, at(2026, 10, 20), at(2026, 11, 10))
    times = [row["event_time"] for row in rows]
    return times == [datetime(2026, 11, 2, 9, 15), datetime(2026, 10, 25, 18, 30),
                     datetime(2026, 10, 20)]


if __name__ == "__main__":
    tests = [("RF-17 Product view event", test_rf17),
             ("RF-18 Search event", test_rf18),
             ("RF-19 Successful login only", test_rf19),
             ("RF-20 Order status history", test_rf20),
             ("RF-21 Price history", test_rf21),
             ("RF-22 Activity by date range", test_rf22)]

    print("\n--- CASSANDRA TESTS ---")
    passed = 0
    try:
        for name, test in tests:
            try:
                result = test()
            except Exception as error:
                result = False
                print(f"  {type(error).__name__}: {error}")
            print(f"{name}: {'PASS' if result else 'FAIL'}")
            passed += bool(result)
    finally:
        session.execute(f"DROP KEYSPACE IF EXISTS {KEYSPACE}")
        cluster.shutdown()

    print(f"\nTotal: {passed}/{len(tests)} passed | {len(tests) - passed} failed")
    raise SystemExit(0 if passed == len(tests) else 1)
