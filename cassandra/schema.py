import re
from pathlib import Path

from cassandra_db import KEYSPACE, connect


def apply_schema(session, keyspace=KEYSPACE):
    # Runs schema.cql, renaming the keyspace if another one is requested.
    text = Path(__file__).with_name("schema.cql").read_text(encoding="utf-8")
    text = re.sub(r"--[^\n]*", "", text).replace("shopeasy", keyspace)
    for statement in text.split(";"):
        if statement.strip():
            session.execute(statement)
    session.set_keyspace(keyspace)


if __name__ == "__main__":
    cluster, session = connect()
    apply_schema(session)
    print(f"Keyspace '{KEYSPACE}' and tables created successfully")
    cluster.shutdown()
