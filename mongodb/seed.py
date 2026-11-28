from connection import db
import bcrypt

password_hash = bcrypt.hashpw(
    b"Demo1234", bcrypt.gensalt()
).decode()

db.users.update_one(
    {"_id": "user-1"},
    {"$setOnInsert": {
        "full_name": "Sample Buyer",
        "normalized_email": "buyer@example.com",
        "password_hash": password_hash,
        "role": "buyer",
        "status": "active",
        "addresses": []
    }},
    upsert=True
)

db.users.update_one(
    {"_id": "user-2"},
    {"$setOnInsert": {
        "full_name": "Sample Seller",
        "normalized_email": "seller@example.com",
        "password_hash": password_hash,
        "role": "seller",
        "status": "active",
        "addresses": []
    }},
    upsert=True
)

db.seller_profiles.update_one(
    {"_id": "seller-1"},
    {"$setOnInsert": {
        "user_id": "user-2",
        "store_name": "TechStore",
        "description": "Electronics store",
        "status": "active"
    }},
    upsert=True
)

print("Users and seller loaded successfully")

products = [
    {
        "_id": "product-101",
        "seller_id": "seller-1",
        "name": "Laptop 14-inch",
        "description": "Laptop for work and study",
        "category": "Electronics",
        "price": 15000,
        "stock": 5,
        "is_active": True,
        "tags": ["laptop", "computer"],
        "attributes": {
            "ram_gb": 16,
            "storage_gb": 512
        }
    },
    {
        "_id": "product-102",
        "seller_id": "seller-1",
        "name": "Wireless Mouse",
        "description": "Wireless mouse for everyday use",
        "category": "Electronics",
        "price": 500,
        "stock": 20,
        "is_active": True,
        "attributes": {
            "wireless": True
        }
    },
    {
        "_id": "product-103",
        "seller_id": "seller-1",
        "name": "Mechanical Keyboard",
        "description": "Mechanical keyboard for gaming",
        "category": "Electronics",
        "price": 800,
        "stock": 10,
        "is_active": True,
        "attributes": {
            "switch_type": "Red"
        }
    },
    {
        "_id": "product-104",
        "seller_id": "seller-1",
        "name": "Monitor 27-inch",
        "description": "High resolution computer monitor",
        "category": "Electronics",
        "price": 4000,
        "stock": 8,
        "is_active": True,
        "attributes": {
            "resolution": "1440p",
            "refresh_rate": 144
        }
    }
]

for product in products:
    db.products.update_one(
        {"_id": product["_id"]},
        {"$setOnInsert": product},
        upsert=True
    )

print("Products loaded successfully")