"""Create the two Chroma collections (cosine distance, HNSW index).

    python schema.py            # create if missing and verify the metric
    python schema.py --reset    # delete and recreate (also needed to change the embedding backend)
"""
import sys

from connection import POLICY_COLLECTION, PRODUCT_COLLECTION, get_chroma_client
from embeddings import get_embedding_function

COLLECTIONS = {
    PRODUCT_COLLECTION: "Searchable text of each MongoDB product (RF-31, RF-32, RF-33)",
    POLICY_COLLECTION: "Chunks of the shipping and returns policies for the support RAG (RF-34, RF-35)",
}


def create_collections(reset: bool = False) -> None:
    client = get_chroma_client()
    ef = get_embedding_function()

    for name, description in COLLECTIONS.items():
        if reset:
            try:
                client.delete_collection(name)
                print(f"Collection deleted: {name}")
            except Exception:
                pass

        collection = client.get_or_create_collection(
            name=name,
            embedding_function=ef,
            configuration={"hnsw": {"space": "cosine"}},
            metadata={"description": description},
        )

        space = collection.configuration["hnsw"]["space"]
        if space != "cosine":
            raise RuntimeError(f"{name} uses '{space}', expected cosine. Run: python schema.py --reset")
        print(f"Collection ready: {name} (space={space}, records={collection.count()})")


if __name__ == "__main__":
    create_collections(reset="--reset" in sys.argv)
    print("Chroma schema configured successfully")
