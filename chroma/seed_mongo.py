"""Add the extended demo catalog to MongoDB (idempotent, same style as ../mongodb/seed.py).

Run AFTER ../mongodb/schema.py and ../mongodb/seed.py. Existing documents are never
overwritten ($setOnInsert). Re-run ../dgraph/seed.py afterwards so Dgraph gets the same
products, sellers and categories.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

import bcrypt

from connection import db

catalog = json.loads((Path(__file__).parent / "data" / "catalog.json").read_text(encoding="utf-8"))

password_hash = bcrypt.hashpw(b"Demo1234", bcrypt.gensalt()).decode()

for user in catalog["users"]:
    doc = {**user, "password_hash": password_hash, "status": "active",
           "addresses": [], "created_at": datetime.now(timezone.utc)}
    doc.pop("_id")
    db.users.update_one({"_id": user["_id"]}, {"$setOnInsert": doc}, upsert=True)

for seller in catalog["seller_profiles"]:
    doc = dict(seller)
    doc.pop("_id")
    db.seller_profiles.update_one({"_id": seller["_id"]}, {"$setOnInsert": doc}, upsert=True)

for product in catalog["products"]:
    doc = dict(product)
    doc.pop("_id")
    db.products.update_one({"_id": product["_id"]}, {"$setOnInsert": doc}, upsert=True)

print("Users:", len(catalog["users"]), "| Sellers:", len(catalog["seller_profiles"]),
      "| Products:", len(catalog["products"]))
print("Catalog loaded successfully. Total products in MongoDB:", db.products.count_documents({}))
