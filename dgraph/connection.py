import os
import pydgraph
from dotenv import load_dotenv

load_dotenv()

stub = pydgraph.DgraphClientStub(os.getenv("DGRAPH_HOST"))
client = pydgraph.DgraphClient(stub)

if __name__ == "__main__":
    txn = client.txn(read_only=True)
    try:
        txn.query("schema {}")
        print("Dgraph connected successfully")
    finally:
        txn.discard()