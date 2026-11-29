from connection import db

filters = {
    "is_active": True,
    "category": "Electronics",
    "price": {"$gte": 500, "$lte": 4000}
}

result = db.products.find(filters).explain()

stats = result["executionStats"]
stage = stats["executionStages"]["inputStage"]

print("\n--- QUERY PERFORMANCE ---")
print("Index used:", stage.get("indexName"))
print("Stage:", stage["stage"])
print("Documents returned:", stats["nReturned"])
print("Documents examined:", stats["totalDocsExamined"])
print("Keys examined:", stats["totalKeysExamined"])
print("Execution time:", stats["executionTimeMillis"], "ms")

print("\n--- QUERY RESULTS ---")

for product in db.products.find(filters):
    print(product["name"], "-", product["price"])