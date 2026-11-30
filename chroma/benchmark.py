"""Evidence for 'Query optimization' (Chroma has no explain(); this is the equivalent).

For a set of queries it reports:
  * recall@k of the HNSW index against an exact brute-force cosine search
  * median latency with and without the metadata filter (is_active / category)
Output is printed and saved to results/chroma_benchmark.txt.
"""
import statistics
import time
from pathlib import Path

import numpy as np

from connection import PRODUCT_COLLECTION, get_chroma_client
from embeddings import get_embedding_function

QUERIES = [
    "comfortable shoes for running",
    "light laptop for school",
    "something to keep my drink cold on a hike",
    "gift for someone who loves cooking",
    "noise cancelling headphones for the office",
    "warm waterproof jacket",
]
K, RUNS = 5, 20


def timed(fn):
    samples = []
    for _ in range(RUNS):
        t = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - t) * 1000)
    return statistics.median(samples)


if __name__ == "__main__":
    ef = get_embedding_function()
    col = get_chroma_client().get_collection(PRODUCT_COLLECTION, embedding_function=ef)
    data = col.get(include=["embeddings"])
    ids, matrix = data["ids"], np.array(data["embeddings"], dtype="float32")
    matrix /= np.linalg.norm(matrix, axis=1, keepdims=True)

    lines = [f"Collection {PRODUCT_COLLECTION}: {len(ids)} vectors, {matrix.shape[1]} dimensions, "
             f"space={col.configuration['hnsw']['space']}", "",
             f"{'query':<46}{'recall@%d' % K:>9}{'no filter ms':>14}{'filter ms':>11}"]
    recalls = []
    for q in QUERIES:
        qv = np.array(ef([q])[0], dtype="float32")
        qv /= np.linalg.norm(qv)
        exact = {ids[i] for i in np.argsort(-(matrix @ qv))[:K]}
        approx = set(col.query(query_embeddings=[qv.tolist()], n_results=K)["ids"][0])
        recall = len(exact & approx) / K
        recalls.append(recall)
        t_plain = timed(lambda: col.query(query_embeddings=[qv.tolist()], n_results=K))
        t_filter = timed(lambda: col.query(query_embeddings=[qv.tolist()], n_results=K, where={"is_active": True}))
        lines.append(f"{q:<46}{recall:>9.2f}{t_plain:>14.1f}{t_filter:>11.1f}")
    lines += ["", f"Mean recall@{K}: {sum(recalls) / len(recalls):.2f}",
              f"(median of {RUNS} runs per query; query text embedding time is excluded)"]

    out = Path(__file__).parent / "results" / "chroma_benchmark.txt"
    out.parent.mkdir(exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
