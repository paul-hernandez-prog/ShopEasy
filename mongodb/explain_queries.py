from connection import db
from pprint import pprint

result = db.products.find({
    "is_active": True,
    "category": "electronics",
    "price": {"$gte": 500, "$lte": 4000}
}).explain()

pprint(result["executionStats"])