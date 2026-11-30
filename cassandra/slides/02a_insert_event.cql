INSERT INTO user_activity_by_month
  (user_id, activity_month, event_time, event_id, event_type,
   product_id, search_query, session_id)
VALUES (?, ?, ?, ?, ?, ?, ?, ?);
