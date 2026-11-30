def get_user_activity(self, user, start, end):
    start, end = utc(start), utc(end)
    events = []
    for month in months_between(start, end):      # e.g. ['2026-11', '2026-10']
        events.extend(self.session.execute(
            self.select_activity, (user["_id"], month, start, end)))
    return events
