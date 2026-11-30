CREATE TABLE shopeasy.user_activity_by_month (
  user_id         text,
  activity_month  text,          -- 'YYYY-MM' bucket
  event_time      timestamp,
  event_id        timeuuid,
  event_type      text,          -- PRODUCT_VIEW | SEARCH | LOGIN
  product_id      text,
  search_query    text,
  session_id      text,
  PRIMARY KEY ((user_id, activity_month), event_time, event_id)
) WITH CLUSTERING ORDER BY (event_time DESC, event_id DESC);

