

def login_and_record(store, login_fn, email, password, session_id=None):
    """RF-19: record a LOGIN event only for a successful login."""
    user = login_fn(email, password)
    if user:
        store.log_login(user["_id"], session_id=session_id)
    return user


def view_and_record(store, get_product_fn, user, product_id, session_id=None):
    """RF-17: record a PRODUCT_VIEW when an authenticated customer opens a product."""
    product = get_product_fn(product_id)
    if product and user:
        store.log_product_view(user["_id"], product_id, session_id=session_id)
    return product


def search_and_record(store, search_fn, user, query, session_id=None, **kwargs):
    """RF-18: record a SEARCH event for an authenticated customer."""
    results = search_fn(query, **kwargs)
    if user:
        store.log_search(user["_id"], query, session_id=session_id)
    return results


def change_price_and_record(store, db, update_price_fn, seller_user, product_id, new_price):
    """RF-21: record old/new price after an accepted RF-08 price update."""
    before = db.products.find_one({"_id": product_id},
                                  {"price": 1, "seller_id": 1, "currency": 1})
    if before is None:
        return False
    if not update_price_fn(seller_user, product_id, new_price):
        return False  # unauthorized / invalid -> nothing recorded
    store.log_price_change(product_id, before["price"], new_price,
                           changed_by=before["seller_id"],
                           currency=before.get("currency", "MXN"))
    return True


def change_status_and_record(store, db, update_status_fn, seller_user, order_id, new_status):
    """RF-20: record old/new status after an accepted RF-16 transition."""
    before = db.orders.find_one({"_id": order_id}, {"status": 1, "seller_id": 1})
    if before is None:
        return False
    if not update_status_fn(seller_user, order_id, new_status):
        return False  # unauthorized / invalid transition -> nothing recorded
    store.log_status_change(order_id, before["status"], new_status,
                            changed_by=before["seller_id"])
    return True
