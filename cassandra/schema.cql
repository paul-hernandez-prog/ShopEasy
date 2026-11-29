-- ShopEasy Cassandra schema (section 4.2 of the design document).
-- Run with:  docker exec -i shopeasy-cassandra cqlsh < schema.cql
-- or:        python schema.py

CREATE KEYSPACE IF NOT EXISTS shopeasy
  WITH replication = { 'class': 'SimpleStrategy', 'replication_factor': 1 };

-- Q1 / Q2  (RF-17, RF-18, RF-19, RF-22)
-- One partition per user per month; newest events first inside the partition.
CREATE TABLE IF NOT EXISTS shopeasy.user_activity_by_month (
  user_id         text,
  activity_month  text,          -- 'YYYY-MM' bucket
  event_time      timestamp,
  event_id        timeuuid,
  event_type      text,          -- PRODUCT_VIEW | SEARCH | LOGIN
  product_id      text,          -- PRODUCT_VIEW only
  search_query    text,          -- SEARCH only
  session_id      text,
  PRIMARY KEY ((user_id, activity_month), event_time, event_id)
) WITH CLUSTERING ORDER BY (event_time DESC, event_id DESC);

-- Q3  (RF-20)
-- One partition per order; an order has only a handful of transitions.
CREATE TABLE IF NOT EXISTS shopeasy.order_status_history_by_order (
  order_id    text,
  changed_at  timestamp,
  change_id   timeuuid,
  old_status  text,
  new_status  text,
  changed_by  text,              -- seller id or 'system'
  PRIMARY KEY ((order_id), changed_at, change_id)
) WITH CLUSTERING ORDER BY (changed_at DESC, change_id DESC);

-- Q4  (RF-21)
-- One partition per product per month; decimal avoids floating-point rounding.
CREATE TABLE IF NOT EXISTS shopeasy.product_price_history_by_product (
  product_id    text,
  change_month  text,            -- 'YYYY-MM' bucket
  changed_at    timestamp,
  change_id     timeuuid,
  old_price     decimal,
  new_price     decimal,
  currency      text,
  changed_by    text,
  PRIMARY KEY ((product_id, change_month), changed_at, change_id)
) WITH CLUSTERING ORDER BY (changed_at DESC, change_id DESC);
