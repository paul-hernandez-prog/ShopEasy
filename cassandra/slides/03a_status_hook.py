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
