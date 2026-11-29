# ShopEasy – Cassandra (activity and change history, RF-17 … RF-22)

Cassandra stores only immutable, time-stamped events. MongoDB remains authoritative
for the *current* price and status; Cassandra keeps the *history* of how they changed.
The design is in section 4.2 of the revision document. This folder implements it as is.

## Setup (once)

```powershell
cd cassandra
docker compose up -d                 # single node, Cassandra 5.0, port 9042
docker ps                            # wait until STATUS shows (healthy), ~1 min
pip install -r requirements.txt
copy .env.example .env               # optional, defaults are 127.0.0.1:9042 / shopeasy
python seed.py                       # schema + sample rows in keyspace 'shopeasy'
python run_checks.py                 # acceptance checks -> evidence/
```

## Files

| File | What it does |
|---|---|
| `cassandra_db.py` | `connect()`: driver session, rows as dicts |
| `schema.cql` | Keyspace and the 3 tables, copied from the design (4.2.1–4.2.2) |
| `schema.py` | Applies `schema.cql` (optionally to another keyspace) |
| `activity.py` | `ActivityStore`: one method per write/read path (Q1–Q4) |
| `hooks.py` | Wrappers the MongoDB functions call; Cassandra is written only after MongoDB accepts |
| `seed.py` | Sample rows (same IDs as the Mongo seed: `user-1`, `product-101`, `order-1001`) |
| `run_checks.py` | Single runner: D-1, D-2, RF-17 … RF-22, writes `evidence/cassandra_checks_*.txt` |
| `display.py` | Table formatting for the console and the evidence file |

## Requirement → code

| RF | Write path | Read path |
|---|---|---|
| RF-17 | `hooks.view_and_record` → `log_product_view` | `get_user_activity` (Q2) |
| RF-18 | `hooks.search_and_record` → `log_search` | Q2 |
| RF-19 | `hooks.login_and_record` → `log_login` (successful logins only) | Q2 |
| RF-20 | `hooks.change_status_and_record` → `log_status_change` | `get_order_timeline` (Q3) |
| RF-21 | `hooks.change_price_and_record` → `log_price_change` | `get_price_history` (Q4) |
| RF-22 | — | `get_user_activity(user, start, end)`: one query per month bucket |

Implementation notes beyond the document:

- **Optional columns are left unset, not set to null.** Binding `None` in an INSERT writes a
  tombstone. The store sends `UNSET_VALUE` instead, so a `PRODUCT_VIEW` row really has no
  `search_query` cell. The RF-22 trace shows `0 tombstone cells`.
- **Multi-month ranges:** buckets are read newest month first. Each partition is already
  sorted DESC and the buckets don't overlap, so the backend "merge" is just a concatenation.
- **Range bounds:** `start` is inclusive, `end` is exclusive.
- **Own data only:** `get_user_activity` takes the authenticated user document
  (from the MongoDB login), not a free `user_id`.

## Wiring into the MongoDB code (after the Mongo fixes)

```python
import sys, pathlib
sys.path.append(str(pathlib.Path(__file__).resolve().parent.parent / "cassandra"))
from cassandra_db import connect        # named so it doesn't clash with mongodb/connection.py
from activity import ActivityStore
import hooks

_, session = connect("shopeasy")
store = ActivityStore(session)

user = hooks.login_and_record(store, users.login, email, password)                     # RF-19
product = hooks.view_and_record(store, products.get_product, user, product_id)         # RF-17
hooks.change_price_and_record(store, db, products.update_price, seller, pid, price)    # RF-21
hooks.change_status_and_record(store, db, orders.update_order_status, seller, oid, s)  # RF-20
```

Still open on the Mongo side: `checkout` creates orders directly as `paid`. To record that
first transition as well, call `store.log_status_change(order_id, None, "paid", "system")`
for each order it inserts.

## The check runner

```powershell
python run_checks.py                     # everything, writes evidence
python run_checks.py --list
python run_checks.py --only RF-20 RF-22  # single checks
python run_checks.py --pause             # waits for Enter between checks (live demo)
```

- It drops and recreates the `shopeasy_checks` keyspace on every run, so results are
  reproducible and the `shopeasy` sample data is never touched.
- The MongoDB side of each hook is an in-memory stand-in with the same rules as the
  `mongodb/` code (ownership, valid transitions, positive prices), so the checks don't
  need the Mongo container.
- Exit code 0 means everything passed. The output stays the same in the evidence file
  (without colors).

## Live demo – Cassandra segment (~5 min)

Before presenting: `docker compose up -d`, wait for `(healthy)`, run `python seed.py`
and `python run_checks.py` once. That warms up Cassandra, and the evidence file serves
as the fallback.

1. **Schema = design (30 s).** `python run_checks.py --only D-1`: the live keyspace has
   exactly the partition keys and DESC clustering from section 4.2.2.
2. **Sample data (1 min).** Show the rows the document describes:
   ```powershell
   docker exec -it shopeasy-cassandra cqlsh -e "SELECT * FROM shopeasy.order_status_history_by_order WHERE order_id='order-1001';"
   ```
3. **Rejected actions write nothing (1.5 min).** `python run_checks.py --only RF-19 RF-20`:
   failed logins and invalid or unauthorized transitions leave no event, and the accepted
   ones appear newest first.
4. **Money is exact (30 s).** `--only RF-21`: `18500.5` comes back as a `Decimal`, and an
   October change lands in the `2026-10` partition.
5. **The money shot (1.5 min).** `--only RF-22`: a range across two months, two
   single-partition queries, boundaries respected, and Cassandra's own trace saying
   `Executing single-partition query … 0 tombstone cells`.

If anything fails live, open `evidence/cassandra_checks_latest.txt`. It's the same output.
