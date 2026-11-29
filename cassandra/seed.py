from datetime import datetime, timezone

from cassandra.util import uuid_from_time

from activity import ActivityStore
from cassandra_db import DEFAULT_KEYSPACE, connect
from display import table
from schema import apply_schema

SEED_NODE = 0x5E5E5E5E5E5E


def utc(*args):
    return datetime(*args, tzinfo=timezone.utc)


def seed_id(at, n):
    return uuid_from_time(at, node=SEED_NODE, clock_seq=n)


ACTIVITY = [
    # user,     time,                       type,           value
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
    # order,       time,                       old,          new,          by
    ("order-1001", utc(2026, 11, 4, 12, 30), None, "created", "system"),
    ("order-1001", utc(2026, 11, 4, 12, 31), "created", "paid", "system"),
    ("order-1001", utc(2026, 11, 5, 9, 0), "paid", "processing", "seller-1"),
    ("order-1001", utc(2026, 11, 6, 14, 0), "processing", "shipped", "seller-1"),
]

PRICE_CHANGES = [
    # product,      time,                        old,     new
    ("product-101", utc(2026, 10, 15, 10, 0), "14000.00", "15000.00"),
    ("product-101", utc(2026, 11, 10, 16, 30), "15000.00", "16000.00"),
    ("product-101", utc(2026, 11, 20, 8, 45), "16000.00", "18500.00"),
]


def seed(store):
    for n, (user_id, at, kind, value) in enumerate(ACTIVITY):
        sid = f"sess-{user_id}-{at:%m%d}"
        eid = seed_id(at, n)
        if kind == "LOGIN":
            store.log_login(user_id, session_id=sid, at=at, event_id=eid)
        elif kind == "SEARCH":
            store.log_search(user_id, value, session_id=sid, at=at, event_id=eid)
        else:
            store.log_product_view(user_id, value, session_id=sid, at=at, event_id=eid)

    for n, (order_id, at, old, new, by) in enumerate(STATUS_CHANGES):
        store.log_status_change(order_id, old, new, changed_by=by, at=at,
                                change_id=seed_id(at, n))

    for n, (product_id, at, old, new) in enumerate(PRICE_CHANGES):
        store.log_price_change(product_id, old, new, changed_by="seller-1",
                               at=at, change_id=seed_id(at, n))


def print_samples(session, store):
    print("\nuser_activity_by_month (all partitions)")
    rows = session.execute(
        "SELECT user_id, activity_month, event_time, event_type, product_id, "
        "search_query, session_id FROM user_activity_by_month")
    print(table(list(rows), ["user_id", "activity_month", "event_time", "event_type",
                             "product_id", "search_query", "session_id"]))

    print("\nQ2: user-1 activity 2026-10-20 .. 2026-11-10 (newest first)")
    events = store.get_user_activity({"_id": "user-1"}, utc(2026, 10, 20), utc(2026, 11, 10))
    print(table(events, ["event_time", "event_type", "product_id", "search_query"]))

    print("\nQ3: order_status_history_by_order WHERE order_id = 'order-1001'")
    print(table(store.get_order_timeline("order-1001"),
                ["changed_at", "old_status", "new_status", "changed_by"]))

    print("\nQ4: product_price_history_by_product WHERE product_id = 'product-101' "
          "AND change_month = '2026-11'")
    print(table(store.get_price_history("product-101", "2026-11"),
                ["changed_at", "old_price", "new_price", "currency", "changed_by"]))


if __name__ == "__main__":
    cluster, session = connect()
    apply_schema(session, DEFAULT_KEYSPACE)
    store = ActivityStore(session)
    seed(store)
    print(f"Sample rows loaded into keyspace '{DEFAULT_KEYSPACE}'.")
    print_samples(session, store)
    cluster.shutdown()
