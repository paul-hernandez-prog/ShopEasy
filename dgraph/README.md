ShopEasy - Dgraph
Dgraph recommends products based on shared purchase history and product categories. Data is loaded from MongoDB.
Setup
Make sure MongoDB is running and has been initialized. From the project root, with the Python virtual environment activated, run:
cd dgraph
pip install -r requirements.txt
Copy-Item .env.example .env
Start the Dgraph container:
docker run -d --name shopeasy-dgraph -p 127.0.0.1:8082:8080 -p 127.0.0.1:9082:9080 -v shopeasy-dgraph-data:/dgraph dgraph/standalone:latest
If the container already exists, start it with docker start shopeasy-dgraph instead.
Run
python connection.py
python schema.py
python seed.py
python recommendations.py
The demo shows purchase history and recommendations for user-1. Results depend on the data in MongoDB.
Data model
- Users purchase products (purchased).
- Products belong to categories (in_category).
- Sellers sell products (sells).
Recommendations
Dgraph finds customers with similar purchases and recommends products the current customer has not purchased.
score = 2 * shared_purchase_overlap + category_bonus
The score is calculated in Dgraph. MongoDB is used to check product availability.
Files
- connection.py: Database connection.
- schema.py: Graph schema and indexes.
- seed.py: Loads data from MongoDB.
- recommendations.py: Recommendation queries and explanations.
- requirements.txt: Python dependencies.
- .env.example: Connection settings.