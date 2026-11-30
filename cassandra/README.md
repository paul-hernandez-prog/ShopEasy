# ShopEasy – Cassandra (RF-17 … RF-22)

Cassandra stores the event history: user activity, order status changes and
price changes. MongoDB stays authoritative for the current values. Cassandra is
written only after MongoDB accepts a change (`hooks.py`).

## Setup

MongoDB must be running and seeded (see `mongodb/`).

```powershell
cd cassandra
docker compose up -d          # wait until `docker ps` shows (healthy)
pip install -r requirements.txt
python schema.py
python seed.py
```

## Files

| File | Purpose |
|---|---|
| `schema.cql` / `schema.py` | Keyspace and the 3 tables |
| `activity.py` | Writes and reads for each table |
| `hooks.py` | Wrap the MongoDB functions and record the event after MongoDB accepts the change |
| `seed.py` | Sample rows (same IDs as the MongoDB seed) |
| `demo.py` | Demo commands, using the real MongoDB functions |
| `test_requirements.py` | PASS/FAIL per requirement |

## Demo commands

| RF | Command | Shows |
|---|---|---|
| RF-19 | `python demo.py login buyer@example.com wrong` | Failed login: no event |
| RF-19 | `python demo.py login buyer@example.com Demo1234` | Successful login: LOGIN event |
| RF-17 | `python demo.py view product-101` | PRODUCT_VIEW event |
| RF-18 | `python demo.py search Electronics` | SEARCH event |
| RF-22 | `python demo.py activity` | Last 30 days, newest first |
| RF-22 | `python demo.py activity 2026-10-20 2026-11-10` | Range across two month partitions |
| RF-20 | `python demo.py status delivered` | Invalid transition: rejected, nothing recorded |
| RF-20 | `python demo.py status` | Next valid status of the seller's latest order |
| RF-21 | `python demo.py price product-101 -5` | Invalid price: rejected |
| RF-21 | `python demo.py price product-101 16500.50` | Accepted; history stored as exact decimal |

Single-partition read, straight from Cassandra:

```powershell
docker exec shopeasy-cassandra cqlsh -e "TRACING ON; SELECT event_time, event_type FROM shopeasy.user_activity_by_month WHERE user_id='user-1' AND activity_month='2026-11' AND event_time >= '2026-10-20' AND event_time < '2026-11-10';" | Select-String "rows\)|single-partition|tombstone cells" | ForEach-Object { ($_.Line -split '\[')[0].Trim() }
```

`python seed.py` resets the Cassandra tables. To repeat the status and price
steps, set the order back to `paid` and the product price back in MongoDB.

## Tests

```powershell
$env:MONGO_DB = "shopeasy_test"
python test_requirements.py
```

Uses the MongoDB `shopeasy_test` database (seeded with `mongodb/schema.py` and
`mongodb/seed.py`) and a temporary Cassandra keyspace, which is dropped at the end.
