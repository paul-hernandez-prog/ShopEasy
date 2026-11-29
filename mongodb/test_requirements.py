import traceback
from uuid import uuid4
from datetime import datetime, timezone
from pymongo.errors import WriteError
from connection import db
from users import register_user, login, get_profile, update_profile
from products import list_products, get_product, create_product, update_price
from carts import add_to_cart, get_cart, update_quantity, remove_from_cart
from orders import checkout, get_orders, get_order_details, update_order_status

# Only run against the test database.
if db.name != "shopeasy_test":
    raise RuntimeError("Set MONGO_DB to shopeasy_test before running tests")

prefix = "test-" + str(uuid4())
category = prefix + "-electronics"
email = prefix + "@example.com"
other_email = prefix + "-other@example.com"
store_id = prefix + "-store"
other_store_id = prefix + "-other-store"
seller_email = prefix + "-seller@example.com"
other_seller_email = prefix + "-other-seller@example.com"
a, b, c, d = [prefix + "-" + letter for letter in "abcd"]
address = "Guadalajara, Mexico"


def setup():
    global buyer, other, seller, other_seller

    # Reuse the structure of the seed documents.
    buyer_template = db.users.find_one({"normalized_email": "buyer@example.com"})
    seller_template = db.users.find_one({"normalized_email": "seller@example.com"})
    store = db.seller_profiles.find_one({"user_id": seller_template["_id"]})
    product = get_product("product-101")

    for suffix, mail, template in [
        ("buyer", email, buyer_template),
        ("other", other_email, buyer_template),
        ("seller", seller_email, seller_template),
        ("other-seller", other_seller_email, seller_template)
    ]:
        user = dict(template, _id=prefix + "-" + suffix,
                    normalized_email=mail, full_name=suffix, status="active")
        db.users.insert_one(user)

    buyer = login(email, "Demo1234")
    other = login(other_email, "Demo1234")
    seller = login(seller_email, "Demo1234")
    other_seller = login(other_seller_email, "Demo1234")
    assert all([buyer, other, seller, other_seller]), "Seed login failed"

    db.seller_profiles.insert_one(dict(store, _id=store_id,
        user_id=seller["_id"], store_name=store_id, status="active"))
    db.seller_profiles.insert_one(dict(store, _id=other_store_id,
        user_id=other_seller["_id"], store_name=other_store_id, status="active"))

    for pid, owner, price, qty, active, cat in [
        (a, store_id, 200, 10, True, category),
        (b, store_id, 300, 10, True, category),
        (c, other_store_id, 400, 10, True, category),
        (d, store_id, 500, 10, True, category),
        (prefix + "-unavailable", store_id, 100, 0, True, category),
        (prefix + "-inactive", store_id, 100, 10, False, category),
        (prefix + "-different", store_id, 100, 10, True, category + "-other")
    ]:
        db.products.insert_one(dict(product, _id=pid, seller_id=owner,
            name=pid, price=price, stock=qty, is_active=active, category=cat))


def reset():
    # Reset only the temporary buyers and products between tests.
    ids = [prefix + "-buyer", prefix + "-other"]
    db.carts.delete_many({"user_id": {"$in": ids}})
    db.orders.delete_many({"user_id": {"$in": ids}})
    db.products.delete_many({"seller_id": store_id, "name": prefix + "-created"})
    for pid, price in [(a, 200), (b, 300), (c, 400), (d, 500)]:
        db.products.update_one({"_id": pid}, {"$set": {"stock": 10, "price": price, "name": pid}})


def cleanup():
    reset()
    db.products.delete_many({"seller_id": {"$in": [store_id, other_store_id]}})
    db.seller_profiles.delete_many({"_id": {"$in": [store_id, other_store_id]}})
    db.users.delete_many({"normalized_email": {"$in": [email, other_email,
        seller_email, other_seller_email, prefix + "-new@example.com"]}})


def items(user):
    cart = get_cart(user)
    return {item["product_id"]: item for item in cart["items"]} if cart else {}


def stock(pid):
    return get_product(pid)["stock"]


def buy(user, pid):
    add_to_cart(user, pid, 1)
    assert checkout(user, address), "Checkout failed"
    return db.orders.find_one({"user_id": user["_id"], "items.product_id": pid})


def test_rf01():
    mail = prefix + "-new@example.com"
    register_user("New Buyer", mail, "Test1234")
    register_user("Duplicate", mail.upper(), "Test1234")
    assert db.users.count_documents({"normalized_email": mail}) == 1
    assert db.users.find_one({"normalized_email": mail})["full_name"] == "New Buyer"


def test_rf02():
    for mail in [email, seller_email]:
        user = login(mail, "Demo1234")
        assert user is not None
        assert user["password_hash"] != "Demo1234"
        assert login(mail, "WrongPassword") is None


def test_rf03():
    assert get_profile(buyer)["_id"] == buyer["_id"]
    assert "password_hash" not in get_profile(buyer)
    assert update_profile(buyer, "Updated Buyer")
    assert get_profile(buyer)["full_name"] == "Updated Buyer"
    assert get_profile(buyer, other["_id"]) is None
    assert not update_profile(buyer, "Unauthorized", other["_id"])
    assert get_profile(other)["full_name"] == other["full_name"]
    assert get_profile(None) is None
    assert not update_profile(None, "Unauthorized")


def test_rf04():
    page1 = list_products(page=1, page_size=2, category=category)
    page2 = list_products(page=2, page_size=2, category=category)
    assert len(page1) == len(page2) == 2
    assert {p["_id"] for p in page1 + page2} == {a, b, c, d}
    assert list_products(page=3, page_size=2, category=category) == []
    for product in page1 + page2 + list_products():
        assert product["is_active"] and product["stock"] > 0


def test_rf05():
    product = get_product(a)
    assert product["_id"] == a and product["name"] == a
    assert product["price"] == 200 and product["stock"] == 10
    assert product["category"] == category and product["seller_id"] == store_id
    assert "description" in product
    assert get_product(prefix + "-missing") is None
    assert get_product(prefix + "-inactive") is None


def test_rf06():
    products = list_products(category=category)
    assert {p["_id"] for p in products} == {a, b, c, d}
    assert all(p["category"] == category for p in products)
    assert list_products(category=prefix + "-missing") == []


def test_rf07():
    name = prefix + "-created"
    product = create_product(seller, name, category, 200, 10)
    assert product is not None and get_product(product["_id"]) is not None
    assert product["seller_id"] == store_id
    assert product["_id"] in [p["_id"] for p in list_products(category=category)]
    assert create_product(buyer, name, category, 200, 10) is None
    for price, qty in [(200, -5), (-100, 10)]:
        try:
            create_product(seller, name, category, price, qty)
        except WriteError as error:
            assert error.code == 121
        else:
            raise AssertionError("Invalid product accepted")
    assert db.products.count_documents({"name": name}) == 1
    db.products.delete_one({"_id": product["_id"]})


def test_rf08():
    assert update_price(seller, a, 250)
    assert get_product(a)["price"] == 250
    assert not update_price(buyer, a, 1)
    assert not update_price(other_seller, a, 1)
    assert not update_price(seller, a, -100)
    assert get_product(a)["price"] == 250


def test_rf09():
    add_to_cart(buyer, a, 2)
    add_to_cart(buyer, a, 1)
    assert items(buyer)[a]["quantity"] == 3
    add_to_cart(buyer, prefix + "-unavailable", 1)
    add_to_cart(buyer, prefix + "-inactive", 1)
    add_to_cart(buyer, a, 99)
    assert set(items(buyer)) == {a}
    assert items(buyer)[a]["quantity"] == 3
    assert not items(other)


def test_rf10():
    add_to_cart(buyer, a, 2)
    add_to_cart(buyer, b, 1)
    assert items(buyer)[a]["quantity"] == 2
    assert items(buyer)[b]["quantity"] == 1
    assert items(buyer)[a]["unit_price"] == 200
    assert items(buyer)[a]["subtotal"] == 400
    assert items(buyer)[b]["unit_price"] == 300
    assert items(buyer)[b]["subtotal"] == 300
    assert get_cart(buyer)["total"] == 700
    assert update_price(seller, a, 250)
    assert items(buyer)[a]["unit_price"] == 250
    assert get_cart(buyer)["total"] == 800


def test_rf11():
    add_to_cart(buyer, a, 1)
    update_quantity(buyer, a, 4)
    assert items(buyer)[a]["quantity"] == 4
    assert get_cart(buyer)["total"] == 800
    for qty in [0, -1, 11]:
        update_quantity(buyer, a, qty)
        assert items(buyer)[a]["quantity"] == 4


def test_rf12():
    add_to_cart(buyer, a, 2)
    add_to_cart(buyer, b, 1)
    add_to_cart(other, a, 1)
    remove_from_cart(buyer, a)
    assert set(items(buyer)) == {b}
    assert get_cart(buyer)["total"] == 300
    assert items(other)[a]["quantity"] == 1


def test_rf13():
    assert not checkout(buyer, address)
    assert not list(get_orders(buyer))
    add_to_cart(buyer, a, 2)
    add_to_cart(buyer, c, 1)
    assert checkout(buyer, address)
    orders = list(db.orders.find({"user_id": buyer["_id"]}))
    assert len(orders) == 2
    assert {o["seller_id"] for o in orders} == {store_id, other_store_id}
    assert sum(o["total_amount"] for o in orders) == 800
    snapshots = {i["product_id"]: i for o in orders for i in o["items"]}
    assert set(snapshots) == {a, c}
    for pid, price, qty in [(a, 200, 2), (c, 400, 1)]:
        item = snapshots[pid]
        assert item["product_name"] == pid and item["category"] == category
        assert item["unit_price"] == price and item["quantity"] == qty
        assert item["subtotal"] == price * qty
    assert stock(a) == 8 and stock(c) == 9
    assert not items(buyer)

    # Force the second cart item to fail and verify rollback.
    add_to_cart(buyer, a, 1)
    add_to_cart(buyer, b, 1)
    db.products.update_one({"_id": b}, {"$set": {"stock": 0}})
    before = db.carts.find_one({"user_id": buyer["_id"]})["items"]
    assert not checkout(buyer, address)
    assert stock(a) == 8 and stock(b) == 0
    assert len(list(get_orders(buyer))) == 2
    assert db.carts.find_one({"user_id": buyer["_id"]})["items"] == before


def test_rf14():
    first = buy(buyer, a)
    db.orders.update_one({"_id": first["_id"]}, {"$set": {
        "created_at": datetime(2020, 1, 1, tzinfo=timezone.utc)}})
    second = buy(buyer, b)
    foreign = buy(other, c)
    assert [o["_id"] for o in get_orders(buyer)] == [second["_id"], first["_id"]]
    assert [o["_id"] for o in get_orders(other)] == [foreign["_id"]]


def test_rf15():
    order = buy(buyer, a)
    assert update_price(seller, a, 350)
    db.products.update_one({"_id": a}, {"$set": {"name": "Changed Name"}})
    details = get_order_details(buyer, order["_id"])
    assert details["items"] == order["items"]
    assert details["total_amount"] == order["total_amount"]
    assert get_order_details(other, order["_id"]) is None


def test_rf16():
    order = buy(buyer, a)
    oid = order["_id"]
    assert order["status"] == "paid"
    assert not update_order_status(buyer, oid, "processing")
    assert not update_order_status(other_seller, oid, "processing")
    assert not update_order_status(seller, oid, "delivered")
    assert get_order_details(buyer, oid)["status"] == "paid"
    for status in ["processing", "shipped", "delivered"]:
        assert update_order_status(seller, oid, status)
        assert get_order_details(buyer, oid)["status"] == status
    assert not update_order_status(seller, oid, "processing")
    assert not update_order_status(seller, oid, "cancelled")
    assert get_order_details(buyer, oid)["status"] == "delivered"


if __name__ == "__main__":
    tests = [test_rf01, test_rf02, test_rf03, test_rf04,
             test_rf05, test_rf06, test_rf07, test_rf08,
             test_rf09, test_rf10, test_rf11, test_rf12,
             test_rf13, test_rf14, test_rf15, test_rf16]
    results = []
    try:
        setup()
        for number, test in enumerate(tests, 1):
            try:
                reset()
                test()
                result = "PASS"
            except Exception as error:
                line = traceback.extract_tb(error.__traceback__)[-1].lineno
                result = f"FAIL - {type(error).__name__}: {error} (line {line})"
            results.append(result)
            print(f"RF-{number:02}: {result}\n")
    finally:
        cleanup()

    print("\n--- FINAL RESULTS ---")
    for number, result in enumerate(results, 1):
        print(f"RF-{number:02}: {result}")
    passed = results.count("PASS")
    print(f"\nTotal: {passed}/16 passed | {16 - passed} failed")
    raise SystemExit(0 if passed == 16 else 1)
