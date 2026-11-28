from connection import db
from datetime import datetime, timezone


def add_to_cart(user, product_id, quantity):

    if user["role"] != "buyer":
        return False

    product = db.products.find_one({
        "_id": product_id,
        "is_active": True
    })

    if product is None or quantity <= 0:
        print("Invalid product or quantity")
        return False

    cart = db.carts.find_one({"user_id": user["_id"]})

    if cart:
        items = cart["items"]
    else:
        items = []

    for item in items:
        if item["product_id"] == product_id:
            if item["quantity"] + quantity > product["stock"]:
                print("Not enough stock")
                return False

            item["quantity"] += quantity
            break
    else:
        if quantity > product["stock"]:
            print("Not enough stock")
            return False

        items.append({
            "product_id": product_id,
            "quantity": quantity
        })

    db.carts.update_one(
        {"user_id": user["_id"]},
        {"$set": {
            "items": items,
            "updated_at": datetime.now(timezone.utc)
        }},
        upsert=True
    )

    print("Product added to cart")
    return True

def get_cart(user):
    cart = db.carts.find_one({
        "user_id": user["_id"]
    })

    if cart is None:
        return {"items": [], "total": 0}

    items = []
    total = 0

    for item in cart["items"]:
        product = db.products.find_one({
            "_id": item["product_id"]
        })

        if product is None:
            continue

        subtotal = product["price"] * item["quantity"]

        items.append({
            "product_id": product["_id"],
            "name": product["name"],
            "unit_price": product["price"],
            "quantity": item["quantity"],
            "subtotal": subtotal
        })

        total += subtotal

    return {
        "items": items,
        "total": total
    }
    
def update_quantity(user, product_id, quantity):

    if user["role"] != "buyer" or quantity <= 0:
        return False

    product = db.products.find_one({
        "_id": product_id,
        "is_active": True
    })

    if product is None or quantity > product["stock"]:
        print("Invalid quantity or product")
        return False

    result = db.carts.update_one(
        {
            "user_id": user["_id"],
            "items.product_id": product_id
        },
        {
            "$set": {
                "items.$.quantity": quantity,
                "updated_at": datetime.now(timezone.utc)
            }
        }
    )

    if result.matched_count == 0:
        print("Product not found in cart")
        return False

    print("Quantity updated successfully")
    return True    

def remove_from_cart(user, product_id):

    if user["role"] != "buyer":
        return False

    result = db.carts.update_one(
        {
            "user_id": user["_id"],
            "items.product_id": product_id
        },
        {
            "$pull": {
                "items": {"product_id": product_id}
            },
            "$set": {
                "updated_at": datetime.now(timezone.utc)
            }
        }
    )

    if result.matched_count == 0:
        print("Product not found in cart")
        return False

    print("Product removed successfully")
    return True

if __name__ == "__main__":
    from users import login

    buyer = login("buyer@example.com", "Demo1234")

    if buyer:
        # Reset the cart for testing
        db.carts.delete_one({"user_id": buyer["_id"]})

        print("\nTest 1: Add products")
        add_to_cart(buyer, "product-101", 1)
        add_to_cart(buyer, "product-102", 2)
        print(get_cart(buyer))

        print("\nTest 2: Update quantity")
        update_quantity(buyer, "product-102", 5)
        print(get_cart(buyer))

        print("\nTest 3: Invalid quantity")
        update_quantity(buyer, "product-102", 100)

        print("\nTest 4: Remove product")
        remove_from_cart(buyer, "product-102")
        print(get_cart(buyer))