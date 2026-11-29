from connection import db
from uuid import uuid4
from users import login

def list_products(page=1, page_size=10, category=None):
    
    filters = {"is_active": True, "stock": 
        {"$gt": 0}}

    if category:
        filters["category"] = category

    return list(
        db.products.find(filters)
        .sort("_id", 1)
        .skip((page - 1) * page_size)
        .limit(page_size)
    )


def get_product(product_id):
    return db.products.find_one({
        "_id": product_id,
        "is_active": True
    })

def create_product(user, name, category, price, stock,
                   description="", attributes=None):

    if user["role"] != "seller":
        print("Access denied")
        return None

    seller = db.seller_profiles.find_one({
        "user_id": user["_id"],
        "status": "active"
    })

    if seller is None:
        print("Seller profile not found")
        return None

    product = {
        "_id": str(uuid4()),
        "seller_id": seller["_id"],
        "name": name,
        "category": category,
        "price": price,
        "stock": stock,
        "description": description,
        "attributes": attributes or {},
        "is_active": True
    }

    db.products.insert_one(product)

    print("Product created successfully")
    return product

def update_price(user, product_id, new_price):

    if user["role"] != "seller":
        print("Access denied")
        return False

    seller = db.seller_profiles.find_one({
        "user_id": user["_id"],
        "status": "active"
    })

    if seller is None:
        return False

    if new_price <= 0:
        print("Invalid price")
        return False

    result = db.products.update_one(
        {
            "_id": product_id,
            "seller_id": seller["_id"]
        },
        {
            "$set": {"price": new_price}
        }
    )

    if result.matched_count == 0:
        print("Product not found or access denied")
        return False

    print("Price updated successfully")
    return True

if __name__ == "__main__":
    products = list_products(
        page=2,
        page_size=2,
        category="Electronics"
    )

    for product in products:
        print(product["name"], product["price"])