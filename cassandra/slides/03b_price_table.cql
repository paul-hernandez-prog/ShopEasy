CREATE TABLE shopeasy.product_price_history_by_product (
  product_id    text,
  change_month  text,            -- 'YYYY-MM' bucket
  changed_at    timestamp,
  change_id     timeuuid,
  old_price     decimal,         -- exact money, no float rounding
  new_price     decimal,
  currency      text,
  changed_by    text,
  PRIMARY KEY ((product_id, change_month), changed_at, change_id)
) WITH CLUSTERING ORDER BY (changed_at DESC, change_id DESC);

