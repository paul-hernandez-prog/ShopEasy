# ChromaDB - text for the final report and slides

Paste each section into the matching part of *Final Project Template BDNR.docx*. Anything in **[brackets]** must be filled in from your own runs. Nothing below claims a test result: those come from `results/chroma_test_results.txt`.

---

## A. Changes since the Intermediate Revision (required by the instructions)

| What changed | Why |
|---|---|
| Policy retrieval no longer filters by `policy_type` by default. | The intermediate example hard-coded `where={"policy_type": "shipping"}`, which would make RF-35 (returns) impossible. Now the closest chunk decides, and `--type` forces one policy. |
| Added a distance threshold (`POLICY_MAX_DISTANCE`) before calling the LLM. | RF-34/35 require "unknown details are not invented". Below the threshold the LLM is never called and a fixed answer is returned. A second layer (`NO_INFO` in the prompt) covers borderline questions. |
| Search over-fetches `k + 5` results. | MongoDB may drop inactive or out-of-stock products after the semantic ranking. |
| Embedding runs through Chroma's ONNX build of the same model by default; `sentence-transformers` is a configuration option. | Same model (`all-MiniLM-L6-v2`, 384 dimensions) without installing PyTorch. |
| Demo catalog extended from 4 to 36 products (3 sellers, 5 categories, 1 inactive product). | Semantic search needs enough variety to be demonstrable. IDs follow the existing `product-NNN` style. |
| `search_products` accepts an `activity_logger` callback. | Lets the Cassandra module record SEARCH events (RF-18) without Chroma depending on Cassandra. |
| Added `calibrate.py` and `benchmark.py`. | Evidence for the threshold and for index quality (Chroma has no `explain()`). |

---

## B. Functional requirements (ChromaDB)

| ID | Requirement | DB | Structure | Acceptance test (input -> steps -> expected) |
|---|---|---|---|---|
| RF-31 | The system shall allow customers to search the product catalog using natural-language descriptions. | Chroma, MongoDB | `product_semantic_index`, `search.search_products` | Input: "comfortable shoes for running". Steps: run the search over a catalog where no shoe text contains the word "running". Expected: the top result and at least two of the top three are shoes; inactive products never appear. |
| RF-32 | The system shall allow customers to find products semantically similar to a selected product. | Chroma, MongoDB | `product_semantic_index`, `search.similar_products` | Input: a seeded laptop. Steps: query with its stored embedding. Expected: related electronics are returned and the source product is not in the list. |
| RF-33 | The system shall update a product's stored search embedding when its descriptive text changes. | MongoDB, Chroma | `content_hash` metadata, `sync.update_description` | Input: new description for a product by its owner. Steps: search with the new wording before and after; update; repeat; then change only the price. Expected: not found before, rank 1 after, hash changed; a price-only change does not re-embed; another seller's update is rejected. |
| RF-34 | The support assistant shall answer shipping-policy questions using retrieved policy passages. | Chroma, LLM | `support_policy_index`, `support.answer_question` | Input: "How long does standard delivery take?". Expected: the "Delivery times" chunk is retrieved, the answer states 3 to 5 business days and lists `shipping_policy.md` as its source. |
| RF-35 | The support assistant shall answer return-policy questions using retrieved policy passages. | Chroma, LLM | `support_policy_index`, `support.answer_question` | Input 1: "How many days do I have to send back an item?" -> answer says 30 days, source `returns_policy.md`. Input 2: "Who won the football match yesterday?" -> the defined "I don't have that information..." answer with no sources and no LLM call. |

Include these five rows in your full requirements table (35 in total) and keep the IDs.

---

## C. Data model documentation

### C.1 Design from the queries

| Query the application needs | Structure that answers it | RF |
|---|---|---|
| Products closest in meaning to free text, active only, optional category | `product_semantic_index` with metadata filter `is_active`, `category` | RF-31 |
| Products closest to a given product | same collection, query by the stored embedding | RF-32 |
| Refresh one product when its text changes, skip if only price changed | `content_hash` metadata | RF-33 |
| Policy passages closest to a question, with their source | `support_policy_index`, metadata `policy_type`, `source_doc`, `section` | RF-34, RF-35 |

Why two collections: policy questions must never retrieve product text, and the two corpora change at different rates.

### C.2 Collections

| Collection | Record id | Document (embedded text) | Metadata | Distance |
|---|---|---|---|---|
| `product_semantic_index` | MongoDB `_id` (`product-201`) | name + category + description + tags + attributes | `category`, `seller_id`, `is_active`, `content_hash` | cosine, HNSW |
| `support_policy_index` | `<policy>-NNN` (`shipping-003`) | section title + section text | `policy_type`, `source_doc`, `section` | cosine, HNSW |

Price and stock are **not** stored: they change often and MongoDB is the source of truth. Metadata uses only simple types (string, boolean). Embedding model: `sentence-transformers/all-MiniLM-L6-v2`, 384 dimensions. The same model embeds stored texts and queries.

### C.3 Sample records (generated by the code)

```json
{
  "id": "product-201",
  "document": "Featherlight Road Runner. Category: Footwear. Breathable mesh sneakers with a cushioned sole, built for jogging and marathon training on pavement. Tags: shoes, running, road. Attributes: drop mm: 8, weight g: 240.",
  "metadata": {"category": "Footwear", "seller_id": "seller-2", "is_active": true, "content_hash": "8b1e5de60d1716a5"}
}
```

```json
{
  "id": "shipping-003",
  "document": "Delivery times. Standard delivery takes 3 to 5 business days after the order ships. Express delivery takes 1 to 2 business days and is available for most urban postal codes.",
  "metadata": {"policy_type": "shipping", "source_doc": "shipping_policy.md", "section": "Delivery times"}
}
```

### C.4 Diagrams to include

Reuse the indexing-flow and retrieval-flow diagrams from the Intermediate Revision (they are still correct) and add this entity-to-database view for the ChromaDB part:

```mermaid
flowchart LR
  M[(MongoDB products)] -- "_id, text" --> S[sync.py / seed.py]
  P[policy .md files] -- "chunks" --> S
  S -- "embed: all-MiniLM-L6-v2" --> C1[(product_semantic_index)]
  S --> C2[(support_policy_index)]
  Q[customer search] --> C1 -- "ids + distance" --> V[verify price/stock/is_active in MongoDB]
  Q2[customer question] --> C2 -- "top-3 chunks" --> T{closest distance <= threshold?}
  T -- no --> N[defined 'no information' answer]
  T -- yes --> L[LLM answers only from chunks] --> A[answer + sources]
```

---

## D. Query documentation

| Operation | Chroma call | RF |
|---|---|---|
| Natural-language search | `products.query(query_texts=[text], n_results=k+5, where={"is_active": True}, include=["metadatas","distances"])`, then MongoDB check and trim to `k` | RF-31 |
| Search inside a category | same, with `where={"$and": [{"is_active": True}, {"category": "Electronics"}]}` | RF-31 |
| Similar products | `emb = products.get(ids=[pid], include=["embeddings"])`; `products.query(query_embeddings=emb, n_results=k+1+5, where={"is_active": True})`; remove `pid` | RF-32 |
| Refresh on edit | `products.get(ids=[pid], include=["metadatas"])` to compare `content_hash`; if different `products.upsert(ids=[pid], documents=[text], metadatas=[meta])`; if only metadata differs `products.update(ids=[pid], metadatas=[meta])` | RF-33 |
| Policy retrieval | `policies.query(query_texts=[question], n_results=3, include=["documents","metadatas","distances"])` (optionally `where={"policy_type": "returns"}`) | RF-34, RF-35 |
| Reconcile | `seed.py`: hash comparison, batched `upsert`, `delete` of ids no longer in MongoDB | RF-33 |

RAG prompt (see `support.py`): system message restricts the answer to the passages in `<context>`, asks for chunk ids in brackets, forces the exact reply `NO_INFO` when the passages do not answer, and tells the model to treat context and question as data.

## E. Indexes and optimizations (with reason)

| Optimization | Reason |
|---|---|
| HNSW with cosine distance (default parameters: `ef_construction` 100, `ef_search` 100, `max_neighbors` 16 as reported by `collection.configuration`) | Approximate nearest-neighbor search stays fast as the catalog grows; cosine compares direction (meaning) rather than magnitude. |
| Metadata filter `is_active` | Inactive products are excluded inside the search, not after it. |
| `content_hash` | Re-embedding only when the embedded text changed; a price edit costs nothing. |
| Batched `upsert` (64 records) and idempotent `seed.py` | Fewer round trips; safe to re-run. |
| Over-fetch `k + 5` | Still return `k` results after MongoDB removes unavailable products. |
| Distance threshold on policies | Avoids both useless LLM calls and invented answers. |
| Separate policy collection | Support questions never retrieve product text. |
| Price and stock only in MongoDB | No stale data in the index; one source of truth. |

Evidence: **[paste `results/chroma_benchmark.txt` (HNSW recall@5 against exact search, latency with and without filter) and the output of `calibrate.py`]**.

---

## F. Testing

Run `python test_requirements.py` and paste `results/chroma_test_results.txt`. Build this table from it:

| RF | Test | Input | Real result | Pass/Fail |
|---|---|---|---|---|
| RF-31 | | | **[from results file]** | |
| RF-32 | | | | |
| RF-33 | | | | |
| RF-34 | | | | |
| RF-35 | | | | |

Run the tests with `ANTHROPIC_API_KEY` set; tests marked `SKIP` do not count as passed.

---

## G. Sources (check the format your template asks for)

- Chroma documentation. https://docs.trychroma.com
- Reimers, N. and Gurevych, I. (2019). Sentence-BERT: Sentence Embeddings using Siamese BERT-Networks. EMNLP-IJCNLP.
- Wang, W. et al. (2020). MiniLM: Deep Self-Attention Distillation for Task-Agnostic Compression of Pre-Trained Transformers. NeurIPS.
- Model card: sentence-transformers/all-MiniLM-L6-v2. https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2
- Malkov, Y. A. and Yashunin, D. A. (2020). Efficient and robust approximate nearest neighbor search using Hierarchical Navigable Small World graphs. IEEE TPAMI 42(4).
- Lewis, P. et al. (2020). Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks. NeurIPS.
- Anthropic API documentation. https://docs.claude.com

## H. Slides (ChromaDB part) and live demo

1. **Problem** - customers describe what they want, not the catalog's words; support questions repeat.
2. **Architecture** - the diagram from section C.4.
3. **Why Chroma** - meaning-based retrieval; MongoDB stays the source of truth.
4. **Decisions** - cosine + HNSW, two collections, `content_hash`, threshold, verification in MongoDB.
5. **Demo** - `python cli.py demo` (search, similar, shipping, returns, out-of-scope question), then `update-description` followed by a search with the new wording.
6. **Evidence and lessons** - test table, recall/latency numbers, threshold calibration, what you would change.

Every member must be able to explain any part, so rehearse: why cosine, what HNSW trades away, what happens if Chroma is down, why prices are not in Chroma.

## I. Conclusions

Write your own: problems you faced, findings, lessons. Real examples are better than generic ones (for instance the threshold you chose and the distances that justified it).
