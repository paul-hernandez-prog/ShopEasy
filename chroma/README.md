# ShopEasy - ChromaDB

ChromaDB gives ShopEasy two things MongoDB cannot do well:

1. **Semantic product search** - "comfortable shoes for running" finds jogging sneakers even when the words differ (RF-31, RF-32, RF-33).
2. **Support assistant with RAG** - shipping and returns questions are answered by an LLM that only sees the policy passages retrieved from Chroma, and always shows its sources (RF-34, RF-35).

MongoDB stays the source of truth. Chroma stores only the searchable text of each product (no price or stock) and the policy chunks. Every search result is checked against MongoDB for current price, stock and `is_active`.

| Item | Value |
|---|---|
| Embedding model | `sentence-transformers/all-MiniLM-L6-v2` (384 dimensions) |
| Distance metric | cosine distance (`1 - cosine similarity`), HNSW index |
| Collections | `product_semantic_index`, `support_policy_index` |
| LLM (RAG) | Anthropic API, model from `LLM_MODEL` (default `claude-haiku-5-5`) |
| Shared IDs | Chroma record id = MongoDB `_id` (`product-201`), the same ID used by Dgraph and Cassandra |

## Prerequisites

- Python 3.10+
- Docker (for the Chroma server; optional if you use `CHROMA_MODE=persistent`)
- MongoDB running and initialized (see `../mongodb`). Chroma only needs to read it.
- An Anthropic API key **only for the LLM answers**. Everything else works without it.
- Internet access on the first run: the embedding model (about 80 MB) is downloaded once.

## Installation

From the project root, with your virtual environment activated:

```powershell
cd chroma
pip install -r requirements.txt
Copy-Item .env.example .env        # Linux/macOS: cp .env.example .env
```

Edit `.env` if your ports differ and add `ANTHROPIC_API_KEY` (never commit `.env`).

## Start the databases

MongoDB: follow `../mongodb` (it must already contain the base seed).

Chroma server (use the same version as the Python package, `pip show chromadb`; if that tag does not exist use `latest` and upgrade the package):

```powershell
docker run -d --name shopeasy-chroma -p 127.0.0.1:8000:8000 -v shopeasy-chroma-data:/data chromadb/chroma:1.5.9
```

If the container already exists: `docker start shopeasy-chroma`.
No Docker? Set `CHROMA_MODE=persistent` in `.env` and Chroma stores its data in `CHROMA_PATH`.

## Create the schema and load the data

Run these in order from the `chroma` folder:

```powershell
python connection.py      # checks Chroma and MongoDB
python seed_mongo.py      # adds the extended demo catalog (34 products, 2 sellers) to MongoDB
python schema.py          # creates both collections with cosine distance
python seed.py            # embeds the products from MongoDB and the policy chunks
```

- `seed_mongo.py` needs `../mongodb/schema.py` and `../mongodb/seed.py` to have run first. It never overwrites existing documents. Afterwards run `../dgraph/seed.py` again so Dgraph gets the same products and sellers.
- `seed.py` is idempotent: it only re-embeds products whose text changed, and removes from Chroma any product deleted in MongoDB. It is also the repair tool if Chroma ever falls out of step with MongoDB.
- To change the embedding backend or the metric: `python schema.py --reset` and then `python seed.py`.

## Run the client

```powershell
python cli.py demo                                   # the whole workflow, good for a live demo
python cli.py search "comfortable shoes for running" -k 5
python cli.py search "light computer for school" --category Electronics
python cli.py similar product-112
python cli.py ask "How long does standard delivery take?"
python cli.py ask "Can I return something after 30 days?" --type returns
python cli.py update-description product-208 "Vacuum flask that keeps water cold" --seller-email sportzone@example.com
python cli.py reindex product-208
python cli.py remove product-208
python cli.py stats
```

Without an API key, `ask` prints the retrieved passages and says the LLM is not configured. Questions the policies do not cover always get the defined answer: *"I don't have that information in ShopEasy's shipping and returns policies. Please contact customer support."*

## Tests and evidence

```powershell
python test_requirements.py     # RF-31 .. RF-35 -> results/chroma_test_results.txt / .json
python calibrate.py             # closest-chunk distances, to choose POLICY_MAX_DISTANCE
python benchmark.py             # HNSW recall vs exact search and latency -> results/chroma_benchmark.txt
```

`test_requirements.py` only touches the MongoDB database `shopeasy_test` (override with `MONGO_TEST_DB`) and collections ending in `_test`, and deletes everything it creates. The LLM checks are reported as `SKIP`, not `PASS`, when `ANTHROPIC_API_KEY` is not set.
Paste the contents of the `results/` files into the report's Testing section.

## How it connects to the rest of ShopEasy

| Event | Where | Chroma action |
|---|---|---|
| Seller creates a product (RF-07) | MongoDB | call `sync.sync_product(product_id)` (or `python cli.py reindex <id>`) |
| Seller edits a description (RF-33) | `sync.update_description(user, product_id, text)` | updates MongoDB, then re-embeds only if the text changed |
| Price or stock changes | MongoDB | nothing: prices are not stored in Chroma |
| Customer searches (RF-18) | `search.search_products(q, user_id=..., activity_logger=fn)` | `fn(user_id, query)` is called after the search; use it to write the SEARCH event to Cassandra. A failure in `fn` never breaks the search |

Each database folder has its own `connection.py`, so do not import across folders with a plain `import`. Call the functions above from the final integrated client, or run them through `cli.py`.

## Design notes

- **Policy retrieval is not filtered by default.** The question itself decides whether a shipping or a returns chunk is closest. Use `--type` to force one policy.
- **No relevant answer.** If no chunk is closer than `POLICY_MAX_DISTANCE`, the LLM is not called. If chunks pass the threshold but do not contain the answer, the prompt makes the LLM reply `NO_INFO`, which is turned into the same defined answer. Run `calibrate.py` with the real model and set the value in `.env`.
- **Over-fetching.** Search asks Chroma for `k + 5` results because MongoDB may drop inactive or out-of-stock products; the result is trimmed back to `k`.
- **Do not switch `EMBEDDING_BACKEND` on an existing collection** without `schema.py --reset`; vectors from different models are not comparable.
- The shipping and returns policies in `data/policies/` are sample texts written for this prototype.

## Files

| File | Purpose |
|---|---|
| `connection.py` | Chroma and MongoDB connections from environment variables |
| `schema.py` | Creates the collections (cosine, HNSW) |
| `seed_mongo.py`, `data/catalog.json` | Extended demo catalog for MongoDB |
| `seed.py` | Loads products and policy chunks into Chroma |
| `embeddings.py` | Embedding model, product text, `content_hash` |
| `policies.py`, `data/policies/` | Policy documents and chunking |
| `search.py` | Semantic search and similar products |
| `sync.py` | Keeps Chroma in step with MongoDB (new product, description edit) |
| `support.py`, `llm.py` | RAG support assistant |
| `cli.py` | Command-line client |
| `test_requirements.py` | Acceptance tests RF-31 to RF-35 |
| `calibrate.py`, `benchmark.py` | Threshold calibration and index evidence |
| `docs/chroma_report_sections.md` | Text for the report and slides |
