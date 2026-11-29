import re
import sys
from pathlib import Path

from cassandra_db import DEFAULT_KEYSPACE, connect

SCHEMA_FILE = Path(__file__).with_name("schema.cql")


def schema_statements(keyspace=DEFAULT_KEYSPACE):
    """Split schema.cql into statements, renamed to the target keyspace."""
    text = re.sub(r"--[^\n]*", "", SCHEMA_FILE.read_text(encoding="utf-8"))
    text = re.sub(r"\bshopeasy\b", keyspace, text)
    return [stmt.strip() for stmt in text.split(";") if stmt.strip()]


def apply_schema(session, keyspace=DEFAULT_KEYSPACE, drop_first=False):
    if drop_first:
        session.execute(f"DROP KEYSPACE IF EXISTS {keyspace}")
    for stmt in schema_statements(keyspace):
        session.execute(stmt)
    session.set_keyspace(keyspace)


if __name__ == "__main__":
    keyspace = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_KEYSPACE
    cluster, session = connect()
    apply_schema(session, keyspace)
    tables = session.execute(
        "SELECT table_name FROM system_schema.tables WHERE keyspace_name = %s",
        [keyspace],
    )
    print(f"Keyspace '{keyspace}' ready with tables:")
    for row in tables:
        print(f"  - {row['table_name']}")
    cluster.shutdown()
