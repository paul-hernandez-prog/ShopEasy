"""ShopEasy activity and change-history store (Cassandra, RF-17 .. RF-22).

Every write is a plain INSERT (no read-before-write) and every read hits
exactly one partition. MongoDB stays authoritative for the *current* price
and status; this store keeps the *history* of how they changed.
"""
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from cassandra.query import UNSET_VALUE
from cassandra.util import uuid_from_time

PRODUCT_VIEW = "PRODUCT_VIEW"
SEARCH = "SEARCH"
LOGIN = "LOGIN"
EVENT_TYPES = (PRODUCT_VIEW, SEARCH, LOGIN)

# --- CQL used by the store (shown verbatim by run_checks.py) -----------------

INSERT_ACTIVITY = """
INSERT INTO user_activity_by_month
  (user_id, activity_month, event_time, event_id, event_type,
   product_id, search_query, session_id)
VALUES (?, ?, ?, ?, ?, ?, ?, ?)"""

SELECT_ACTIVITY_RANGE = """
SELECT event_time, event_id, event_type, product_id, search_query, session_id
FROM   user_activity_by_month
WHERE  user_id = ? AND activity_month = ?
  AND  event_time >= ? AND event_time < ?"""

INSERT_STATUS_CHANGE = """
INSERT INTO order_status_history_by_order
  (order_id, changed_at, change_id, old_status, new_status, changed_by)
VALUES (?, ?, ?, ?, ?, ?)"""

SELECT_ORDER_TIMELINE = """
SELECT changed_at, change_id, old_status, new_status, changed_by
FROM   order_status_history_by_order
WHERE  order_id = ?"""

INSERT_PRICE_CHANGE = """
INSERT INTO product_price_history_by_product
  (product_id, change_month, changed_at, change_id,
   old_price, new_price, currency, changed_by)
VALUES (?, ?, ?, ?, ?, ?, ?, ?)"""

SELECT_PRICE_HISTORY = """
SELECT changed_at, change_id, old_price, new_price, currency, changed_by
FROM   product_price_history_by_product
WHERE  product_id = ? AND change_month = ?"""

ALL_CQL = (INSERT_ACTIVITY, SELECT_ACTIVITY_RANGE, INSERT_STATUS_CHANGE,
           SELECT_ORDER_TIMELINE, INSERT_PRICE_CHANGE, SELECT_PRICE_HISTORY)


# --- time helpers -------------------------------------------------------------

def to_utc(value):
    """Accept a date, naive datetime (assumed UTC) or aware datetime."""
    if isinstance(value, datetime):
        dt = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        dt = dt.astimezone(timezone.utc)
    elif isinstance(value, date):
        dt = datetime.combine(value, time.min, tzinfo=timezone.utc)
    else:
        raise TypeError(f"Expected date or datetime, got {type(value).__name__}")
    # Cassandra timestamps keep milliseconds; truncate so values round-trip.
    return dt.replace(microsecond=dt.microsecond // 1000 * 1000)


def now_utc():
    return to_utc(datetime.now(timezone.utc))


def month_bucket(value):
    return to_utc(value).strftime("%Y-%m")


def month_buckets(start, end):
    """'YYYY-MM' buckets touched by [start, end), newest month first.

    Buckets are disjoint time ranges, so reading them newest-first and
    concatenating the (already DESC-sorted) partitions yields one list that
    is ordered newest-first overall: the backend "merge" is a concatenation.
    """
    start, end = to_utc(start), to_utc(end)
    if end <= start:
        return []
    last = end - timedelta(milliseconds=1)
    year, month = last.year, last.month
    buckets = []
    while (year, month) >= (start.year, start.month):
        buckets.append(f"{year:04d}-{month:02d}")
        year, month = (year, month - 1) if month > 1 else (year - 1, 12)
    return buckets


def _require(value, name):
    if value is None or (isinstance(value, str) and not value.strip()):
        raise ValueError(f"{name} is required")
    return value


def _to_decimal(value, name):
    _require(value, name)
    amount = value if isinstance(value, Decimal) else Decimal(str(value))
    if amount <= 0:
        raise ValueError(f"{name} must be positive")
    return amount


def _unset(value):
    """Leave optional columns *unset* instead of binding None.

    Binding None in an INSERT writes a tombstone for that cell; UNSET_VALUE
    writes nothing, so a PRODUCT_VIEW row really carries no search_query.
    """
    return UNSET_VALUE if value is None else value


def _as_utc(row, *fields):
    """Driver returns naive UTC datetimes; make them timezone-aware."""
    for field in fields:
        if row.get(field) is not None:
            row[field] = row[field].replace(tzinfo=timezone.utc)
    return row


# --- the store ----------------------------------------------------------------

class ActivityStore:
    def __init__(self, session):
        self.session = session
        self._insert_activity = session.prepare(INSERT_ACTIVITY)
        self._select_activity = session.prepare(SELECT_ACTIVITY_RANGE)
        self._insert_status = session.prepare(INSERT_STATUS_CHANGE)
        self._select_timeline = session.prepare(SELECT_ORDER_TIMELINE)
        self._insert_price = session.prepare(INSERT_PRICE_CHANGE)
        self._select_price = session.prepare(SELECT_PRICE_HISTORY)
        # Filled by get_user_activity(trace=True): [(bucket, QueryTrace), ...]
        self.last_traces = []

    # Q1: RF-17 / RF-18 / RF-19 ------------------------------------------------

    def _log_event(self, user_id, event_type, product_id=None,
                   search_query=None, session_id=None, at=None, event_id=None):
        _require(user_id, "user_id")
        if event_type not in EVENT_TYPES:
            raise ValueError(f"Unknown event_type {event_type!r}")
        at = to_utc(at) if at else now_utc()
        event_id = event_id or uuid_from_time(at)
        self.session.execute(self._insert_activity, (
            user_id, month_bucket(at), at, event_id, event_type,
            _unset(product_id), _unset(search_query), _unset(session_id),
        ))
        return {"user_id": user_id, "activity_month": month_bucket(at),
                "event_time": at, "event_id": event_id,
                "event_type": event_type, "product_id": product_id,
                "search_query": search_query, "session_id": session_id}

    def log_product_view(self, user_id, product_id, session_id=None, at=None, event_id=None):
        """RF-17: an authenticated customer opened a product."""
        _require(product_id, "product_id")
        return self._log_event(user_id, PRODUCT_VIEW, product_id=product_id,
                               session_id=session_id, at=at, event_id=event_id)

    def log_search(self, user_id, query, session_id=None, at=None, event_id=None):
        """RF-18: an authenticated customer searched the catalog."""
        _require(query, "query")
        return self._log_event(user_id, SEARCH, search_query=query.strip(),
                               session_id=session_id, at=at, event_id=event_id)

    def log_login(self, user_id, session_id=None, at=None, event_id=None):
        """RF-19: call only after a *successful* login (see hooks.py)."""
        return self._log_event(user_id, LOGIN, session_id=session_id,
                               at=at, event_id=event_id)

    # Q2: RF-22 ----------------------------------------------------------------

    def get_user_activity(self, user, start, end, trace=False):
        """RF-22: the authenticated user's events in [start, end), newest first.

        `user` is the authenticated user document (as returned by the MongoDB
        login), so a caller can only ever read their own partitions.
        One single-partition query per month bucket; no ALLOW FILTERING.
        """
        user_id = _require(user.get("_id"), "user['_id']")
        start, end = to_utc(start), to_utc(end)
        events, self.last_traces = [], []
        for bucket in month_buckets(start, end):
            result = self.session.execute(
                self._select_activity, (user_id, bucket, start, end), trace=trace)
            if trace:
                self.last_traces.append((bucket, result.get_query_trace()))
            events.extend(_as_utc(row, "event_time") for row in result)
        return events

    # Q3: RF-20 ----------------------------------------------------------------

    def log_status_change(self, order_id, old_status, new_status,
                          changed_by="system", at=None, change_id=None):
        """RF-20: write right after MongoDB accepted the transition (RF-16)."""
        _require(order_id, "order_id")
        _require(new_status, "new_status")
        if old_status == new_status:
            raise ValueError("old_status and new_status are the same")
        at = to_utc(at) if at else now_utc()
        change_id = change_id or uuid_from_time(at)
        self.session.execute(self._insert_status, (
            order_id, at, change_id, _unset(old_status), new_status,
            _unset(changed_by)))
        return {"order_id": order_id, "changed_at": at, "change_id": change_id,
                "old_status": old_status, "new_status": new_status,
                "changed_by": changed_by}

    def get_order_timeline(self, order_id):
        """Status timeline of one order, newest first (single partition)."""
        rows = self.session.execute(self._select_timeline, (order_id,))
        return [_as_utc(row, "changed_at") for row in rows]

    # Q4: RF-21 ----------------------------------------------------------------

    def log_price_change(self, product_id, old_price, new_price,
                         changed_by, currency="MXN", at=None, change_id=None):
        """RF-21: write right after MongoDB accepted the price update (RF-08)."""
        _require(product_id, "product_id")
        _require(changed_by, "changed_by")
        old_price = _to_decimal(old_price, "old_price")
        new_price = _to_decimal(new_price, "new_price")
        if old_price == new_price:
            raise ValueError("old_price and new_price are the same")
        at = to_utc(at) if at else now_utc()
        change_id = change_id or uuid_from_time(at)
        self.session.execute(self._insert_price, (
            product_id, month_bucket(at), at, change_id,
            old_price, new_price, currency, changed_by))
        return {"product_id": product_id, "change_month": month_bucket(at),
                "changed_at": at, "change_id": change_id,
                "old_price": old_price, "new_price": new_price,
                "currency": currency, "changed_by": changed_by}

    def get_price_history(self, product_id, month):
        """Price changes of one product in one 'YYYY-MM' bucket, newest first."""
        rows = self.session.execute(self._select_price, (product_id, month))
        return [_as_utc(row, "changed_at") for row in rows]
