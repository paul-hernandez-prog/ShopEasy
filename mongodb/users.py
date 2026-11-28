from connection import db
import bcrypt
from uuid import uuid4
from datetime import datetime, timezone
from pymongo.errors import DuplicateKeyError


def register_user(full_name, email, password):
    user = {
        "_id": str(uuid4()),
        "full_name": full_name,
        "normalized_email": email.strip().lower(),
        "password_hash": bcrypt.hashpw(
            password.encode(), bcrypt.gensalt()
        ).decode(),
        "role": "buyer",
        "status": "active",
        "addresses": [],
        "created_at": datetime.now(timezone.utc)
    }

    try:
        db.users.insert_one(user)
        print("User registered successfully")
    except DuplicateKeyError:
        print("Email already registered")

def login(email, password):
    user = db.users.find_one({
        "normalized_email": email.strip().lower()
    })

    if user is None:
        print("Invalid credentials")
        return None

    if not bcrypt.checkpw(
        password.encode(),
        user["password_hash"].encode()
    ):
        print("Invalid credentials")
        return None

    if user["status"] != "active":
        print("Account is inactive")
        return None

    print("Login successful")
    return user

def get_profile(user_id):
    return db.users.find_one(
        {"_id": user_id},
        {"password_hash": 0}
    )

def update_profile(user_id, full_name):
    result = db.users.update_one(
        {"_id": user_id},
        {"$set": {"full_name": full_name}}
    )

    return result.matched_count == 1

if __name__ == "__main__":
    user = login("buyer@example.com", "Demo1234")

    if user:
        print(get_profile(user["_id"]))
        update_profile(user["_id"], "Updated Buyer")
        print(get_profile(user["_id"]))