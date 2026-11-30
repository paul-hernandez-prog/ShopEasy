from datetime import datetime, timezone

from activity import ActivityStore
from cassandra_db import connect
from schema import apply_schema

TABLES = ["user_activity_by_month", "order_status_history_by_order",
          "product_price_history_by_product"]


def utc(*args):
    return datetime(*args, tzinfo=timezone.utc)


# Same IDs as the MongoDB seed (user-1 buyer, user-2 seller, seller-1, product-101..104).
ACTIVITY = [
    ("user-1", utc(2026, 10, 28, 9, 10), "LOGIN", None),
    ("user-1", utc(2026, 10, 28, 9, 12), "SEARCH", "running shoes"),
    ("user-1", utc(2026, 10, 28, 9, 13), "PRODUCT_VIEW", "product-104"),
    ("user-2", utc(2026, 11, 4, 11, 55), "LOGIN", None),
    ("user-1", utc(2026, 11, 4, 12, 0), "LOGIN", None),
    ("user-1", utc(2026, 11, 4, 12, 15), "SEARCH", "laptop for work"),
    ("user-1", utc(2026, 11, 4, 12, 20), "PRODUCT_VIEW", "product-101"),
    ("user-1", utc(2026, 11, 4, 12, 25), "PRODUCT_VIEW", "product-102"),
]

STATUS_CHANGES = [
    ("order-1001", utc(2026, 11, 4, 12, 30), None, "created", "system"),
    ("order-1001", utc(2026, 11, 4, 12, 31), "created", "paid", "system"),
    ("order-1001", utc(2026, 11, 5, 9, 0), "paid", "processing", "seller-1"),
    ("order-1001", utc(2026, 11, 6, 14, 0), "processing", "shipped", "seller-1"),
]

PRICE_CHANGES = [
    ("product-101", utc(2026, 10, 15, 10, 0), "14000.00", "15000.00"),
    ("product-101", utc(2026, 11, 10, 16, 30), "15000.00", "16000.00"),
    ("product-101", utc(2026, 11, 20, 8, 45), "16000.00", "18500.00"),
]

if __name__ == "__main__":
    cluster, session = connect()
    apply_schema(session)
    for table in TABLES:
        session.execute(f"TRUNCATE {table}")

    store = ActivityStore(session)
    for user_id, at, event_type, value in ACTIVITY:
        if event_type == "LOGIN":
            store.log_login(user_id, at=at)
        elif event_type == "SEARCH":
            store.log_search(user_id, value, at=at)
        else:
            store.log_product_view(user_id, value, at=at)
    for order_id, at, old, new, by in STATUS_CHANGES:
        store.log_status_change(order_id, old, new, changed_by=by, at=at)
    for product_id, at, old, new in PRICE_CHANGES:
        store.log_price_change(product_id, old, new, changed_by="seller-1", at=at)

    print("Activity events loaded:", len(ACTIVITY))
    print("Order status changes loaded:", len(STATUS_CHANGES))
    print("Price changes loaded:", len(PRICE_CHANGES))
    cluster.shutdown()
