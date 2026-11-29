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

def get_profile(user, target_user_id=None):

    if not user or user.get("status") != "active":
        return None

    if target_user_id is not None and target_user_id != user["_id"]:
        print("Access denied")
        return None

    return db.users.find_one(
        {"_id": user["_id"], "status": "active"},
        {"password_hash": 0}
    )


def update_profile(user, full_name, target_user_id=None):

    if not user or user.get("status") != "active":
        return False

    if target_user_id is not None and target_user_id != user["_id"]:
        print("Access denied")
        return False

    result = db.users.update_one(
        {"_id": user["_id"], "status": "active"},
        {"$set": {"full_name": full_name}}
    )

    return result.matched_count == 1

if __name__ == "__main__":
    register_user("John", "john@example.com", "123456")
    register_user("John", "john@example.com", "123456")