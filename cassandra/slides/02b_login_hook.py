def login_and_record(store, login_fn, email, password, session_id=None):
    """RF-19: record a LOGIN event only for a successful login."""
    user = login_fn(email, password)
    if user:
        store.log_login(user["_id"], session_id=session_id)
    return user
