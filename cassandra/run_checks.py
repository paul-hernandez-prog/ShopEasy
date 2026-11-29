import argparse
import copy
import os
import re
import sys
import traceback
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import cassandra

import activity
from activity import ActivityStore, month_bucket, month_buckets, now_utc
from cassandra_db import connect
from display import table
from hooks import (change_price_and_record, change_status_and_record,
                   login_and_record, search_and_record, view_and_record)
from schema import apply_schema

EVIDENCE_DIR = Path(__file__).with_name("evidence")
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def utc(*args):
    return datetime(*args, tzinfo=timezone.utc)


class Report:
    def __init__(self, color):
        self.color = color
        self.lines = []
        self.results = []        # (check_id, title, passed, n_ok, n_total)
        self._asserts = []

    def _c(self, code, text):
        return f"\x1b[{code}m{text}\x1b[0m" if self.color else text

    def out(self, text=""):
        print(text)
        self.lines.append(ANSI.sub("", text))

    def header(self, check_id, title, requirement, acceptance):
        self._asserts = []
        self.out()
        self.out(self._c("1;36", "=" * 78))
        self.out(self._c("1;36", f"{check_id}  {title}"))
        self.out(self._c("1;36", "=" * 78))
        self.out(f"Requirement: {requirement}")
        self.out(f"Acceptance : {acceptance}")

    def step(self, text):
        self.out()
        self.out(self._c("1", f"> {text}"))

    def cql(self, statement, params=None):
        for line in statement.strip().splitlines():
            self.out(self._c("2", "    " + line))
        if params is not None:
            shown = [p.isoformat(timespec="milliseconds") if isinstance(p, datetime) else p
                     for p in params]
            self.out(self._c("2", f"    -- bound: {shown}"))

    def note(self, text):
        self.out(f"  {text}")

    def rows(self, rows, columns):
        for line in table(rows, columns).splitlines():
            self.out("  " + line)

    def expect(self, condition, label):
        ok = bool(condition)
        self._asserts.append(ok)
        mark = self._c("32", "[ok]  ") if ok else self._c("31", "[FAIL]")
        self.out(f"  {mark} {label}")
        return ok

    def error(self, exc):
        self._asserts.append(False)
        self.out(self._c("31", f"  [FAIL] unexpected error: {exc!r}"))
        for line in traceback.format_exc().rstrip().splitlines():
            self.out(self._c("2", "         " + line))

    def finish(self, check_id, title):
        passed = bool(self._asserts) and all(self._asserts)
        self.results.append((check_id, title, passed,
                             sum(self._asserts), len(self._asserts)))
        verdict = self._c("1;32", "PASS") if passed else self._c("1;31", "FAIL")
        self.out(f"\n  Result: {verdict}  ({sum(self._asserts)}/{len(self._asserts)} assertions)")


# --- in-memory MongoDB stand-in (same rules as the mongodb/ code) ---------------

class FakeCollection:
    def __init__(self, docs):
        self.docs = {d["_id"]: copy.deepcopy(d) for d in docs}

    def find_one(self, flt, projection=None):
        doc = self.docs.get(flt.get("_id"))
        return copy.deepcopy(doc) if doc else None


class FakeMongo:
    """Mirrors users.login, products.get_product/update_price, orders.update_order_status."""

    TRANSITIONS = {"paid": ["processing"], "processing": ["shipped"],
                   "shipped": ["delivered"], "delivered": []}

    def __init__(self):
        self.users = {
            "buyer@example.com": {"_id": "user-1", "role": "buyer", "password": "Demo1234"},
            "seller@example.com": {"_id": "user-2", "role": "seller", "password": "Demo1234"},
            "other.seller@example.com": {"_id": "user-9", "role": "seller", "password": "Demo1234"},
        }
        self.seller_of_user = {"user-2": "seller-1", "user-9": "seller-9"}
        self.products = FakeCollection([
            {"_id": "product-101", "seller_id": "seller-1", "name": "Laptop 14-inch",
             "price": 15000, "currency": "MXN", "is_active": True},
        ])
        self.orders = FakeCollection([
            {"_id": "order-check-1", "user_id": "user-1", "seller_id": "seller-1", "status": "paid"},
        ])

    def login(self, email, password):
        user = self.users.get(email.strip().lower())
        if user is None or user["password"] != password:
            return None
        return {"_id": user["_id"], "role": user["role"]}

    def get_product(self, product_id):
        return self.products.find_one({"_id": product_id})

    def search(self, query):
        term = query.strip().lower()
        return [p for p in self.products.docs.values() if term in p["name"].lower()]

    def update_price(self, user, product_id, new_price):
        if user["role"] != "seller" or new_price <= 0:
            return False
        product = self.products.docs.get(product_id)
        if product is None or product["seller_id"] != self.seller_of_user.get(user["_id"]):
            return False
        product["price"] = new_price
        return True

    def update_order_status(self, user, order_id, new_status):
        if user["role"] != "seller":
            return False
        order = self.orders.docs.get(order_id)
        if order is None or order["seller_id"] != self.seller_of_user.get(user["_id"]):
            return False
        if new_status not in self.TRANSITIONS.get(order["status"], []):
            return False
        order["status"] = new_status
        return True


# --- checks --------------------------------------------------------------------

CHECKS = []


def check(check_id, title, requirement, acceptance):
    def register(fn):
        CHECKS.append((check_id, title, requirement, acceptance, fn))
        return fn
    return register


def window_around(start):
    return start - timedelta(seconds=1), now_utc() + timedelta(seconds=1)


@check("D-1", "Deployed schema matches the design (section 4.2.2)",
       "Each table uses the partition key and clustering order in the design.",
       "system_schema reports exactly the documented keys and DESC ordering.")
def check_schema(r, ctx):
    expected = {
        "user_activity_by_month": (["user_id", "activity_month"], ["event_time", "event_id"]),
        "order_status_history_by_order": (["order_id"], ["changed_at", "change_id"]),
        "product_price_history_by_product": (["product_id", "change_month"], ["changed_at", "change_id"]),
    }
    query = ("SELECT table_name, column_name, kind, position, clustering_order "
             "FROM system_schema.columns WHERE keyspace_name = %s")
    r.step("Read the live schema from system_schema.columns")
    r.cql(query, [ctx["keyspace"]])
    cols = [c for c in ctx["session"].execute(query, [ctx["keyspace"]])
            if c["kind"] in ("partition_key", "clustering")]
    cols.sort(key=lambda c: (c["table_name"], c["kind"] != "partition_key", c["position"]))
    r.rows(cols, ["table_name", "column_name", "kind", "position", "clustering_order"])
    for tbl, (pk, ck) in expected.items():
        got_pk = [c["column_name"] for c in cols if c["table_name"] == tbl and c["kind"] == "partition_key"]
        got_ck = [c for c in cols if c["table_name"] == tbl and c["kind"] == "clustering"]
        r.expect(got_pk == pk, f"{tbl}: partition key ({', '.join(pk)})")
        r.expect([c["column_name"] for c in got_ck] == ck
                 and all(c["clustering_order"] == "desc" for c in got_ck),
                 f"{tbl}: clustering {', '.join(c + ' DESC' for c in ck)}")


@check("D-2", "Every read is a single-partition query, no ALLOW FILTERING",
       "Cassandra tables are designed query-first (section 4.2).",
       "Each SELECT binds the full partition key with '='; no ALLOW FILTERING anywhere.")
def check_queries(r, ctx):
    partition_keys = {
        "user_activity_by_month": ["user_id", "activity_month"],
        "order_status_history_by_order": ["order_id"],
        "product_price_history_by_product": ["product_id", "change_month"],
    }
    r.expect(not any("ALLOW FILTERING" in stmt.upper() for stmt in activity.ALL_CQL),
             f"none of the {len(activity.ALL_CQL)} statements in activity.py uses ALLOW FILTERING")
    for stmt in activity.ALL_CQL:
        if not stmt.strip().upper().startswith("SELECT"):
            continue
        tbl = re.search(r"FROM\s+(\w+)", stmt).group(1)
        where = stmt.split("WHERE", 1)[1]
        r.step(f"Read path on {tbl}")
        r.cql(stmt)
        r.expect(all(re.search(rf"\b{col}\s*=\s*\?", where) for col in partition_keys[tbl]),
                 f"binds full partition key ({', '.join(partition_keys[tbl])}) with '='")


@check("RF-17", "Record a product-view event",
       "The system shall record a product-view event when an authenticated customer opens a product.",
       "The correct user, product, and timestamp can be retrieved from the activity store.")
def check_rf17(r, ctx):
    store, mongo = ctx["store"], ctx["mongo"]
    buyer = mongo.login("buyer@example.com", "Demo1234")
    start = now_utc()

    r.step("Authenticated customer user-1 opens product-101 (hooks.view_and_record)")
    r.cql(activity.INSERT_ACTIVITY)
    product = view_and_record(store, mongo.get_product, buyer, "product-101", session_id="s-rf17")
    r.expect(product and product["_id"] == "product-101", "MongoDB returned the product")

    r.step("Anonymous visitor opens the same product (user = None)")
    view_and_record(store, mongo.get_product, None, "product-101")

    r.step("Read back user-1's events for the current month (Q2)")
    lo, hi = window_around(start)
    r.cql(activity.SELECT_ACTIVITY_RANGE, ["user-1", month_bucket(lo), lo, hi])
    events = store.get_user_activity(buyer, lo, hi)
    r.rows(events, ["event_time", "event_type", "product_id", "session_id"])
    views = [e for e in events if e["event_type"] == "PRODUCT_VIEW"]
    r.expect(len(views) == 1, "exactly one PRODUCT_VIEW stored (anonymous view not recorded)")
    if views:
        r.expect(views[0]["product_id"] == "product-101", "product_id = product-101")
        stamp = views[0]["event_time"].isoformat(timespec="milliseconds")
        r.expect(lo <= views[0]["event_time"] <= hi, f"timestamp {stamp} is the time of the view")


@check("RF-18", "Record product-search events",
       "The system shall record product-search events performed by authenticated customers.",
       "A search event stores the query text and timestamp and is retrievable for that user.")
def check_rf18(r, ctx):
    store, mongo = ctx["store"], ctx["mongo"]
    buyer = mongo.login("buyer@example.com", "Demo1234")
    seller = mongo.login("seller@example.com", "Demo1234")
    start = now_utc()

    r.step("user-1 searches '  laptop  ' (hooks.search_and_record)")
    results = search_and_record(store, mongo.search, buyer, "  laptop  ", session_id="s-rf18")
    r.note(f"MongoDB search returned {len(results)} product(s)")

    lo, hi = window_around(start)
    r.step("Read back user-1's events (Q2)")
    r.cql(activity.SELECT_ACTIVITY_RANGE, ["user-1", month_bucket(lo), lo, hi])
    events = [e for e in store.get_user_activity(buyer, lo, hi) if e["event_type"] == "SEARCH"]
    r.rows(events, ["event_time", "event_type", "search_query", "session_id"])
    r.expect(len(events) == 1, "one SEARCH event stored for user-1")
    if events:
        r.expect(events[0]["search_query"] == "laptop", "query text stored (trimmed): 'laptop'")
        r.expect(lo <= events[0]["event_time"] <= hi, "timestamp stored")
        r.expect(events[0]["product_id"] is None, "product_id left unset on a SEARCH row")

    r.step("Same window read as user-2: the search must not appear")
    other = [e for e in store.get_user_activity(seller, lo, hi) if e["event_type"] == "SEARCH"]
    r.expect(not other, "user-2 does not see user-1's search")


@check("RF-19", "Record each successful login",
       "The system shall record each successful login event.",
       "After a successful login, a timestamped login event exists; failed attempts do not count.")
def check_rf19(r, ctx):
    store, mongo = ctx["store"], ctx["mongo"]
    start = now_utc()

    r.step("Two failed attempts: wrong password, unknown email (hooks.login_and_record)")
    bad1 = login_and_record(store, mongo.login, "seller@example.com", "wrong-password")
    bad2 = login_and_record(store, mongo.login, "nobody@example.com", "Demo1234")
    r.expect(bad1 is None and bad2 is None, "MongoDB rejected both attempts")

    r.step("One successful login for seller@example.com")
    user = login_and_record(store, mongo.login, " Seller@Example.com ", "Demo1234", session_id="s-rf19")
    r.expect(user and user["_id"] == "user-2", "MongoDB accepted the login (normalized email)")

    lo, hi = window_around(start)
    r.step("Read back user-2's LOGIN events (Q2)")
    r.cql(activity.SELECT_ACTIVITY_RANGE, ["user-2", month_bucket(lo), lo, hi])
    logins = [e for e in store.get_user_activity({"_id": "user-2"}, lo, hi)
              if e["event_type"] == "LOGIN"]
    r.rows(logins, ["event_time", "event_type", "session_id"])
    r.expect(len(logins) == 1, "exactly one LOGIN event: failed attempts were not recorded")
    if logins:
        r.expect(lo <= logins[0]["event_time"] <= hi, "LOGIN event is timestamped")


@check("RF-20", "Record every accepted order-status change",
       "The system shall record every accepted order-status change.",
       "A completed status update produces an event with order ID, old/new status, and timestamp.")
def check_rf20(r, ctx):
    store, mongo = ctx["store"], ctx["mongo"]
    seller = mongo.login("seller@example.com", "Demo1234")
    other_seller = mongo.login("other.seller@example.com", "Demo1234")
    buyer = mongo.login("buyer@example.com", "Demo1234")
    oid = "order-check-1"

    attempts = [
        (buyer, "processing", False, "buyer tries paid -> processing (unauthorized)"),
        (other_seller, "processing", False, "another seller tries paid -> processing (not their order)"),
        (seller, "delivered", False, "owner tries paid -> delivered (invalid transition)"),
        (seller, "processing", True, "owner sets paid -> processing"),
        (seller, "shipped", True, "owner sets processing -> shipped"),
    ]
    r.step("Status updates through hooks.change_status_and_record")
    r.cql(activity.INSERT_STATUS_CHANGE)
    for user, new_status, should_pass, label in attempts:
        accepted = change_status_and_record(store, mongo, mongo.update_order_status,
                                            user, oid, new_status)
        r.expect(accepted == should_pass,
                 f"{label}: {'accepted' if accepted else 'rejected'}")

    r.step(f"Status timeline for {oid} (Q3, single partition)")
    r.cql(activity.SELECT_ORDER_TIMELINE, [oid])
    timeline = store.get_order_timeline(oid)
    r.rows(timeline, ["changed_at", "old_status", "new_status", "changed_by"])
    r.expect(len(timeline) == 2, "two events: only the accepted transitions were recorded")
    r.expect([(t["old_status"], t["new_status"]) for t in timeline]
             == [("processing", "shipped"), ("paid", "processing")],
             "old/new status correct, newest first")
    r.expect(all(t["changed_at"] for t in timeline), "every event has a timestamp")
    r.expect(all(t["changed_by"] == "seller-1" for t in timeline), "changed_by = owning seller")
    r.expect(mongo.orders.docs[oid]["status"] == "shipped",
             "MongoDB current status = shipped (Cassandra keeps the history)")


@check("RF-21", "Record every accepted product-price change",
       "The system shall record every accepted product-price change.",
       "A completed price update produces an event with product ID, old/new price, and timestamp.")
def check_rf21(r, ctx):
    store, mongo = ctx["store"], ctx["mongo"]
    seller = mongo.login("seller@example.com", "Demo1234")
    other_seller = mongo.login("other.seller@example.com", "Demo1234")
    pid = "product-101"

    r.step("Price updates through hooks.change_price_and_record")
    r.cql(activity.INSERT_PRICE_CHANGE)
    attempts = [
        (other_seller, 1, False, "another seller sets price to 1 (not their product)"),
        (seller, -5, False, "owner sets a negative price (invalid)"),
        (seller, 16000, True, "owner sets 15000 -> 16000"),
        (seller, 18500.50, True, "owner sets 16000 -> 18500.50"),
    ]
    for user, price, should_pass, label in attempts:
        accepted = change_price_and_record(store, mongo, mongo.update_price, user, pid, price)
        r.expect(accepted == should_pass, f"{label}: {'accepted' if accepted else 'rejected'}")

    month = month_bucket(now_utc())
    r.step(f"Price history for {pid} in {month} (Q4, single partition)")
    r.cql(activity.SELECT_PRICE_HISTORY, [pid, month])
    history = store.get_price_history(pid, month)
    r.rows(history, ["changed_at", "old_price", "new_price", "currency", "changed_by"])
    r.expect(len(history) == 2, "two events: rejected updates were not recorded")
    r.expect([(h["old_price"], h["new_price"]) for h in history]
             == [(Decimal("16000"), Decimal("18500.5")), (Decimal("15000"), Decimal("16000"))],
             "old/new prices exact as decimal, newest first")
    r.expect(all(isinstance(h["new_price"], Decimal) for h in history),
             "prices come back as Decimal (no floating-point rounding)")

    r.step("A change made in another month lands in that month's partition")
    store.log_price_change(pid, 14000, 15000, changed_by="seller-1", at=utc(2026, 10, 15, 10, 0))
    october = store.get_price_history(pid, "2026-10")
    r.cql(activity.SELECT_PRICE_HISTORY, [pid, "2026-10"])
    r.rows(october, ["changed_at", "old_price", "new_price", "changed_by"])
    r.expect(len(october) == 1 and len(store.get_price_history(pid, month)) == 2,
             "2026-10 bucket holds 1 row; current bucket still holds 2")


@check("RF-22", "Retrieve own activity for a date range",
       "The system shall allow authenticated users to retrieve their activity events for a selected date range.",
       "A date-range query returns only that user's events within the interval, ordered most recent first.")
def check_rf22(r, ctx):
    store = ctx["store"]
    me, other = {"_id": "user-rf22"}, {"_id": "user-rf22-other"}
    events = [
        (me, utc(2026, 10, 19, 23, 59, 59), "LOGIN", None, "before range"),
        (me, utc(2026, 10, 20, 0, 0, 0), "LOGIN", None, "range start (inclusive)"),
        (me, utc(2026, 10, 25, 18, 30), "SEARCH", "running shoes", "inside, October"),
        (me, utc(2026, 11, 2, 9, 15), "PRODUCT_VIEW", "product-104", "inside, November"),
        (me, utc(2026, 11, 9, 23, 59, 59), "PRODUCT_VIEW", "product-101", "last second inside"),
        (me, utc(2026, 11, 10, 0, 0, 0), "LOGIN", None, "range end (exclusive)"),
        (other, utc(2026, 11, 1, 12, 0), "SEARCH", "gaming mouse", "other user, inside"),
    ]
    r.step("Seed a controlled set of events around the range")
    for user, at, kind, value, _ in events:
        if kind == "LOGIN":
            store.log_login(user["_id"], at=at)
        elif kind == "SEARCH":
            store.log_search(user["_id"], value, at=at)
        else:
            store.log_product_view(user["_id"], value, at=at)
    r.rows([{"user_id": u["_id"], "event_time": at, "event_type": k, "case": c}
            for u, at, k, _, c in events], ["user_id", "event_time", "event_type", "case"])

    start, end = utc(2026, 10, 20), utc(2026, 11, 10)
    buckets = month_buckets(start, end)
    r.step(f"user-rf22 asks for [{start:%Y-%m-%d}, {end:%Y-%m-%d}): "
           f"one query per month bucket {buckets}")
    r.cql(activity.SELECT_ACTIVITY_RANGE)
    result = store.get_user_activity(me, start, end, trace=True)
    r.rows(result, ["event_time", "event_type", "product_id", "search_query"])

    expected_times = [utc(2026, 11, 9, 23, 59, 59), utc(2026, 11, 2, 9, 15),
                      utc(2026, 10, 25, 18, 30), utc(2026, 10, 20)]
    times = [e["event_time"] for e in result]
    r.expect(buckets == ["2026-11", "2026-10"], "range spans 2 buckets, read newest month first")
    r.expect(times == expected_times, "exactly the 4 in-range events (start inclusive, end exclusive)")
    r.expect(times == sorted(times, reverse=True), "ordered most recent first across months")
    r.expect(all(e["search_query"] != "gaming mouse" for e in result), "no events of another user")

    r.step("Server-side query trace (proves how Cassandra executed each read)")
    for bucket, trace in store.last_traces:
        descriptions = [e.description for e in trace.events]
        single = any("single-partition query" in d for d in descriptions)
        read_line = next((d for d in descriptions if d.startswith("Read ")), "n/a")
        r.note(f"bucket {bucket}: {trace.duration.total_seconds() * 1000:.2f} ms | {read_line}")
        r.expect(single, f"bucket {bucket}: 'Executing single-partition query'")
        r.expect("0 tombstone cells" in read_line, f"bucket {bucket}: no tombstones read")


# --- main ------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--keyspace", default="shopeasy_checks",
                        help="keyspace to (re)create for the checks (default: shopeasy_checks)")
    parser.add_argument("--only", nargs="+", metavar="ID", help="run only these checks, e.g. RF-20")
    parser.add_argument("--pause", action="store_true", help="wait for Enter after each check")
    parser.add_argument("--no-evidence", action="store_true", help="do not write the evidence file")
    parser.add_argument("--list", action="store_true", help="list checks and exit")
    args = parser.parse_args()

    if args.list:
        for cid, title, *_ in CHECKS:
            print(f"{cid:6} {title}")
        return 0
    if args.keyspace == "shopeasy":
        parser.error("refusing to drop the 'shopeasy' sample keyspace; use another name")

    selected = [c for c in CHECKS if not args.only
                or c[0].upper() in {o.upper() for o in args.only}]
    if not selected:
        parser.error(f"no checks match {args.only}; see --list")

    if os.name == "nt":
        os.system("")  # enable ANSI colors in the Windows console
    report = Report(color=sys.stdout.isatty())

    cluster, session = connect()
    version = session.execute("SELECT release_version FROM system.local").one()["release_version"]
    apply_schema(session, args.keyspace, drop_first=True)
    ctx = {"session": session, "keyspace": args.keyspace,
           "store": ActivityStore(session), "mongo": FakeMongo()}

    started = datetime.now(timezone.utc)
    report.out("ShopEasy - Cassandra acceptance checks")
    report.out(f"Run at     : {started:%Y-%m-%d %H:%M:%S} UTC")
    report.out(f"Cassandra  : {version}   driver: cassandra-driver {cassandra.__version__}")
    report.out(f"Keyspace   : {args.keyspace} (dropped and recreated from schema.cql)")
    report.out(f"Checks     : {', '.join(c[0] for c in selected)}")

    for cid, title, requirement, acceptance, fn in selected:
        report.header(cid, title, requirement, acceptance)
        try:
            fn(report, ctx)
        except Exception as exc:  # a crash is a FAIL, keep going
            report.error(exc)
        report.finish(cid, title)
        if args.pause and sys.stdin.isatty():
            input("\n  [Enter] next check ")

    cluster.shutdown()

    report.out()
    report.out("=" * 78)
    report.out("SUMMARY")
    report.out("=" * 78)
    for cid, title, passed, ok, total in report.results:
        verdict = report._c("32", "PASS") if passed else report._c("31", "FAIL")
        report.out(f"  {cid:6} {verdict}  {ok:>2}/{total:<2}  {title}")
    n_pass = sum(1 for r in report.results if r[2])
    report.out(f"\n  {n_pass}/{len(report.results)} checks passed")

    if not args.no_evidence:
        EVIDENCE_DIR.mkdir(exist_ok=True)
        text = "\n".join(report.lines) + "\n"
        stamped = EVIDENCE_DIR / f"cassandra_checks_{started:%Y%m%d-%H%M%S}.txt"
        stamped.write_text(text, encoding="utf-8")
        (EVIDENCE_DIR / "cassandra_checks_latest.txt").write_text(text, encoding="utf-8")
        print(f"\nEvidence written to {stamped}")

    return 0 if n_pass == len(report.results) else 1


if __name__ == "__main__":
    sys.exit(main())
