PRIMARY KEY ((user_id, activity_month), event_time, event_id)
--           \_______________________/  \__________________/
--                partition key            clustering columns
--     which node stores the rows      order of rows inside it
--     (required in every query)       (newest first, no sorting)
