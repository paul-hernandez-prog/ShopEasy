ShopEasy
ShopEasy is an e-commerce prototype built with Python and four non-relational databases. MongoDB is the source of truth. Cassandra records activity and changes, Dgraph recommends products based on purchase history, and ChromaDB provides semantic search and policy-based customer support.
Requirements
- Python 3.11 (tested with 3.11.9)
- Docker Desktop with Docker Compose
- Internet access for dependencies and the first embedding model download
- An LLM provider for the generative support assistant (optional for product search)
Installation
Run the following commands in PowerShell from the repository root:
python -m venv venv
.\venv\Scripts\Activate.ps1
foreach ($module in @('mongodb','cassandra','dgraph','chroma')) {
    python -m pip install -r "$module/requirements.txt"
    if (!(Test-Path "$module/.env")) {
        Copy-Item "$module/.env.example" "$module/.env"
    }
}
In chroma/.env, set CHROMA_MODE=persistent and POLICY_MAX_DISTANCE=0.68 (one entry for each). The default ONNX embedding model is all-MiniLM-L6-v2 (384 dimensions). Keep MongoDB database names set to shopeasy for normal use. Never commit .env files or real API keys.
Start the databases
For a new installation, start MongoDB and Dgraph from the root:
docker run -d --name shopeasy-mongo-rs -p 127.0.0.1:27017:27017 -v shopeasy-mongo-data:/data/db mongo:7 --replSet rs0 --bind_ip_all
docker run -d --name shopeasy-dgraph -p 127.0.0.1:8082:8080 -p 127.0.0.1:9082:9080 -v shopeasy-dgraph-data:/dgraph dgraph/standalone:latest
Once MongoDB accepts connections, initialize its replica set once:
docker exec shopeasy-mongo-rs mongosh --eval 'rs.initiate({_id:"rs0",members:[{_id:0,host:"localhost:27017"}]})'
docker exec shopeasy-mongo-rs mongosh --quiet --eval 'db.hello().isWritablePrimary'
If these containers already exist, use docker start shopeasy-mongo-rs shopeasy-dgraph instead of creating new containers. Do not reinitialize an existing replica set. The MongoDB check must return true.
cd cassandra
docker compose up -d
cd ..
Invoke-RestMethod http://localhost:8082/health
docker ps
Cassandra should show healthy and Dgraph should report healthy. ChromaDB runs locally in persistent mode, so no fourth Docker container is required.
Create schemas and load data
From the project root:
$env:MONGO_DB = 'shopeasy'
$env:DGRAPH_MONGO_DB = 'shopeasy'
cd mongodb
python schema.py
python seed.py
cd ..\cassandra
python schema.py
python seed.py
cd ..\chroma
python connection.py
python seed_mongo.py
python schema.py
python seed.py
cd ..\dgraph
python schema.py
python seed.py
cd ..
Run the Cassandra seed only on a fresh demo database or when deliberately resetting its history tables. The MongoDB base seed and extended catalog share IDs with Dgraph and ChromaDB. The graph is refreshed after a successful checkout. ChromaDB reads live prices and availability from MongoDB.
Run the client
From the root:
python client.py
python client.py mongo --help
python client.py mongo catalog --category Electronics
python client.py mongo --email buyer@example.com product product-102
python client.py cassandra activity
python client.py dgraph purchases
python client.py dgraph recommend user-1
python client.py chroma search "comfortable shoes for running"
python client.py chroma similar product-112
python client.py chroma ask "How long does standard delivery take?"
Demo accounts created by the MongoDB seed: buyer@example.com and seller@example.com, both with the demo password Demo1234. Authenticated MongoDB commands ask for the password interactively. Do not use these accounts outside the prototype.

A fresh seed has no completed MongoDB purchases. To demonstrate recommendations, create a second buyer and have both buyers purchase the same item; the second buyer must also purchase a different item. For example (use Demo1234 for the first buyer and the password you choose for the second):
python client.py mongo register "Demo Buyer" second@example.com
python client.py mongo --email buyer@example.com add product-102 1
python client.py mongo --email buyer@example.com checkout "Demo address"
python client.py mongo --email second@example.com add product-102 1
python client.py mongo --email second@example.com add product-103 1
python client.py mongo --email second@example.com checkout "Demo address"
python client.py dgraph recommend user-1
This creates real prototype orders and reduces demo stock. The graph ranks the candidates using 2 * overlap + category_bonus, then the application checks availability in MongoDB.
Run the tests
Use the separate MongoDB test database. Cassandra tests recreate the shopeasy_test keyspace, and Dgraph tests use temporary graph nodes. Do not use that keyspace for application data.
$env:MONGO_DB = 'shopeasy_test'
$env:DGRAPH_MONGO_DB = 'shopeasy_test'
cd mongodb
python schema.py
python seed.py
python test_requirements.py
cd ..\cassandra
python test_requirements.py
cd ..\dgraph
python test_requirements.py
cd ..\chroma
python test_requirements.py
cd ..
$env:MONGO_DB = 'shopeasy'
$env:DGRAPH_MONGO_DB = 'shopeasy'
ChromaDB saves its test output in chroma/results/. LLM-specific checks are skipped if no provider is configured; retrieval-only checks do not prove answer generation.

For the RAG assistant, configure a supported provider in chroma/.env: LLM_PROVIDER=anthropic with ANTHROPIC_API_KEY and LLM_MODEL, LLM_PROVIDER=ollama with OLLAMA_URL and LLM_MODEL, or LLM_PROVIDER=openai_compat with LLM_BASE_URL, LLM_API_KEY and LLM_MODEL. Use a model available to your provider. With no provider, the assistant retrieves policies but does not generate LLM answers.
Query optimization
cd mongodb
python explain_queries.py
cd ..\chroma
python benchmark.py
python calibrate.py
cd ..
docker exec shopeasy-cassandra cqlsh -e "TRACING ON; SELECT event_time, event_type FROM shopeasy.user_activity_by_month WHERE user_id='user-1' AND activity_month='2026-11';"
Project structure
Path	Purpose
client.py	General command-line client
mongodb/	Users, catalog, carts, orders, transactions and aggregations (RF-01–16)
cassandra/	Event history and MongoDB hooks (RF-17–22)
dgraph/	Graph schema, synchronization and recommendations (RF-23–30)
chroma/	Embeddings, semantic search, product synchronization and RAG (RF-31–35)


Each module contains its own dependencies, configuration example, schema, seed and functional tests. See the module README files for more details.
Scope and limitations
This is a local academic prototype with simulated payment confirmation. The databases do not share a distributed transaction. Dgraph synchronization is a post-checkout refresh and can be retried with its seed script. Cassandra event recording uses application hooks. Semantic search checks current catalog data in MongoDB. The support assistant requires a configured LLM for generated answers. Local containers are intended for development, not production deployment.