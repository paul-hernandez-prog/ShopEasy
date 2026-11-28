from connection import db
from users import login
from carts import add_to_cart, get_cart
from orders import checkout

buyer = login("buyer@example.com", "Demo1234")

db.carts.delete_one({"user_id": buyer["_id"]})

add_to_cart(buyer, "product-101", 1)
add_to_cart(buyer, "product-102", 1)

# Save original values
laptop_stock = db.products.find_one(
    {"_id": "product-101"}
)["stock"]

mouse_stock = db.products.find_one(
    {"_id": "product-102"}
)["stock"]

orders_before = db.orders.count_documents({})

# Simulate unavailable product
db.products.update_one(
    {"_id": "product-102"},
    {"$set": {"stock": 0}}
)

try:
    print("Laptop stock before:", laptop_stock)

    checkout(buyer, "Guadalajara, Mexico")

    print("Laptop stock after:",
          db.products.find_one(
              {"_id": "product-101"}
          )["stock"])

    print("Orders before:", orders_before)
    print("Orders after:", db.orders.count_documents({}))

    print("Cart after failed checkout:")
    print(get_cart(buyer))

finally:
    # Restore mouse stock after testing
    db.products.update_one(
        {"_id": "product-102"},
        {"$set": {"stock": mouse_stock}}
    )