from datetime import datetime, timedelta, timezone
from decimal import Decimal

from cassandra.query import UNSET_VALUE
from cassandra.util import uuid_from_time

EVENT_TYPES = ("PRODUCT_VIEW", "SEARCH", "LOGIN")

INSERT_ACTIVITY = """
INSERT INTO user_activity_by_month
  (user_id, activity_month, event_time, event_id, event_type,
   product_id, search_query, session_id)
VALUES (?, ?, ?, ?, ?, ?, ?, ?)"""

SELECT_ACTIVITY = """
SELECT event_time, event_type, product_id, search_query, session_id
FROM   user_activity_by_month
WHERE  user_id = ? AND activity_month = ?
  AND  event_time >= ? AND event_time < ?"""

INSERT_STATUS_CHANGE = """
INSERT INTO order_status_history_by_order
  (order_id, changed_at, change_id, old_status, new_status, changed_by)
VALUES (?, ?, ?, ?, ?, ?)"""

SELECT_ORDER_TIMELINE = """
SELECT changed_at, old_status, new_status, changed_by
FROM   order_status_history_by_order
WHERE  order_id = ?"""

INSERT_PRICE_CHANGE = """
INSERT INTO product_price_history_by_product
  (product_id, change_month, changed_at, change_id,
   old_price, new_price, currency, changed_by)
VALUES (?, ?, ?, ?, ?, ?, ?, ?)"""

SELECT_PRICE_HISTORY = """
SELECT changed_at, old_price, new_price, currency, changed_by
FROM   product_price_history_by_product
WHERE  product_id = ? AND change_month = ?"""


def utc(value=None):
    # Cassandra timestamps keep milliseconds, so truncate to round-trip exactly.
    value = value or datetime.now(timezone.utc)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.replace(microsecond=value.microsecond // 1000 * 1000)


def month_of(value):
    return utc(value).strftime("%Y-%m")


def months_between(start, end):
    # Month buckets touched by [start, end), newest first.
    start, end = utc(start), utc(end) - timedelta(milliseconds=1)
    year, month = end.year, end.month
    months = []
    while (year, month) >= (start.year, start.month):
        months.append(f"{year:04d}-{month:02d}")
        year, month = (year, month - 1) if month > 1 else (year - 1, 12)
    return months


def unset(value):
    # Binding None writes a tombstone; UNSET_VALUE writes nothing.
    return UNSET_VALUE if value is None else value


class ActivityStore:
    def __init__(self, session):
        self.session = session
        self.insert_activity = session.prepare(INSERT_ACTIVITY)
        self.select_activity = session.prepare(SELECT_ACTIVITY)
        self.insert_status = session.prepare(INSERT_STATUS_CHANGE)
        self.select_timeline = session.prepare(SELECT_ORDER_TIMELINE)
        self.insert_price = session.prepare(INSERT_PRICE_CHANGE)
        self.select_price = session.prepare(SELECT_PRICE_HISTORY)

    # RF-17, RF-18, RF-19
    def log_event(self, user_id, event_type, product_id=None,
                  search_query=None, session_id=None, at=None):
        if event_type not in EVENT_TYPES:
            raise ValueError(f"Unknown event type: {event_type}")
        at = utc(at)
        self.session.execute(self.insert_activity, (
            user_id, month_of(at), at, uuid_from_time(at), event_type,
            unset(product_id), unset(search_query), unset(session_id)))

    def log_product_view(self, user_id, product_id, session_id=None, at=None):
        self.log_event(user_id, "PRODUCT_VIEW", product_id=product_id,
                       session_id=session_id, at=at)

    def log_search(self, user_id, query, session_id=None, at=None):
        self.log_event(user_id, "SEARCH", search_query=query.strip(),
                       session_id=session_id, at=at)

    def log_login(self, user_id, session_id=None, at=None):
        self.log_event(user_id, "LOGIN", session_id=session_id, at=at)

    # RF-22: one single-partition query per month, results already newest first.
    def get_user_activity(self, user, start, end):
        start, end = utc(start), utc(end)
        events = []
        for month in months_between(start, end):
            events.extend(self.session.execute(
                self.select_activity, (user["_id"], month, start, end)))
        return events

    # RF-20
    def log_status_change(self, order_id, old_status, new_status,
                          changed_by="system", at=None):
        at = utc(at)
        self.session.execute(self.insert_status, (
            order_id, at, uuid_from_time(at), unset(old_status), new_status, changed_by))

    def get_order_timeline(self, order_id):
        return list(self.session.execute(self.select_timeline, (order_id,)))

    # RF-21: decimal keeps money exact.
    def log_price_change(self, product_id, old_price, new_price,
                         changed_by, currency="MXN", at=None):
        at = utc(at)
        self.session.execute(self.insert_price, (
            product_id, month_of(at), at, uuid_from_time(at),
            Decimal(str(old_price)), Decimal(str(new_price)), currency, changed_by))

    def get_price_history(self, product_id, month):
        return list(self.session.execute(self.select_price, (product_id, month)))
