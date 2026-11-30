SELECT event_time, event_type, product_id, search_query
FROM   user_activity_by_month
WHERE  user_id = ? AND activity_month = ?
  AND  event_time >= ? AND event_time < ?;
-- full partition key with '='  ->  one partition, no ALLOW FILTERING
