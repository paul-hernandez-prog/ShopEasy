from connection import db
collections = [
    "users",
    "seller_profiles",
    "products",
    "carts",
    "orders"
]

for name in collections:
    if name not in db.list_collection_names():
        db.create_collection(name)
        print(f"Collection created: {name}")
        
db.users.create_index("normalized_email", unique=True)

db.products.create_index([
    ("is_active", 1),
    ("category", 1),
    ("price", 1)
])
db.seller_profiles.create_index("user_id", unique=True)
db.products.create_index([
    ("is_active", 1),
    ("_id", 1)
])
db.products.create_index("seller_id")
db.carts.create_index("user_id", unique=True)
db.orders.create_index([
    ("user_id", 1),
    ("created_at", 1)
])
db.orders.create_index([
    ("seller_id", 1),
    ("created_at", 1)
])
db.orders.create_index([
    ("seller_id", 1),
    ("status", 1)
])
db.orders.create_index("status")

db.command({
    "collMod": "products",
    "validator": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": [
                "name",
                "seller_id",
                "category",
                "price",
                "stock",
                "is_active"
            ],
            "properties": {
                "name": {"bsonType": "string"},
                "seller_id": {"bsonType": "string"},
                "category": {"bsonType": "string"},
                "price": {
                    "bsonType": ["int", "long", "double", "decimal"],
                    "minimum": 0,
                    "exclusiveMinimum": True
                },
                "stock": {
                    "bsonType": "int",
                    "minimum": 0
                },
                "is_active": {"bsonType": "bool"},
                "attributes": {"bsonType": "object"}
            }
        }
    },
    "validationLevel": "strict",
    "validationAction": "error"
})

def set_validator(collection, required, properties):
    db.command({
        "collMod": collection,
        "validator": {
            "$jsonSchema": {
                "bsonType": "object",
                "required": required,
                "properties": properties
            }
        },
        "validationLevel": "strict",
        "validationAction": "error"
    })
    
set_validator(
    "users",
    ["full_name", "normalized_email", "password_hash", "role", "status"],
    {
        "full_name": {"bsonType": "string"},
        "normalized_email": {"bsonType": "string"},
        "password_hash": {"bsonType": "string"},
        "role": {"enum": ["buyer", "seller"]},
        "status": {"bsonType": "string"},
        "addresses": {"bsonType": "array"}
    }
)

set_validator(
    "seller_profiles",
    ["user_id", "store_name", "status"],
    {
        "user_id": {"bsonType": "string"},
        "store_name": {"bsonType": "string"},
        "description": {"bsonType": "string"},
        "status": {"bsonType": "string"}
    }
)

set_validator(
    "carts",
    ["user_id", "items"],
    {
        "user_id": {"bsonType": "string"},
        "items": {
            "bsonType": "array",
            "items": {
                "bsonType": "object",
                "required": ["product_id", "quantity"],
                "properties": {
                    "product_id": {"bsonType": "string"},
                    "quantity": {
                        "bsonType": "int",
                        "minimum": 1
                    }
                }
            }
        }
    }
)

set_validator(
    "orders",
    ["user_id", "seller_id", "items", "total_amount", "status", "created_at"],
    {
        "user_id": {"bsonType": "string"},
        "seller_id": {"bsonType": "string"},
        "items": {
            "bsonType": "array",
            "minItems": 1,
            "items": {
                "bsonType": "object",
                "required": [
                    "product_id",
                    "product_name",
                    "category",
                    "unit_price",
                    "quantity",
                    "subtotal"
                ],
                "properties": {
                    "product_id": {"bsonType": "string"},
                    "product_name": {"bsonType": "string"},
                    "category": {"bsonType": "string"},
                    "unit_price": {"bsonType": ["int", "long", "double", "decimal"], "minimum": 0},
                    "quantity": {"bsonType": "int", "minimum": 1},
                    "subtotal": {"bsonType": ["int", "long", "double", "decimal"], "minimum": 0}
                }
            }
        },
        "total_amount": {
            "bsonType": ["int", "long", "double", "decimal"],
            "minimum": 0
        },
        "status": {
            "enum": [
                "created",
                "paid",
                "processing",
                "shipped",
                "delivered",
                "cancelled"
            ]
        },
        "created_at": {"bsonType": "date"}
    }
)

print("Schema validation configured successfully")