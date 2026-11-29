import os
from pathlib import Path

from cassandra.cluster import Cluster, ExecutionProfile, EXEC_PROFILE_DEFAULT, NoHostAvailable
from cassandra.policies import DCAwareRoundRobinPolicy
from cassandra.query import dict_factory
from dotenv import load_dotenv

load_dotenv(Path(__file__).with_name(".env"))

DEFAULT_KEYSPACE = os.getenv("CASSANDRA_KEYSPACE", "shopeasy")


def connect(keyspace=None):
    """Return (cluster, session). Rows come back as dicts."""
    hosts = os.getenv("CASSANDRA_HOSTS", "127.0.0.1").split(",")
    port = int(os.getenv("CASSANDRA_PORT", "9042"))

    profile = ExecutionProfile(
        load_balancing_policy=DCAwareRoundRobinPolicy(local_dc="datacenter1"),
        row_factory=dict_factory,
        request_timeout=30,
    )
    cluster = Cluster(hosts, port=port,
                      execution_profiles={EXEC_PROFILE_DEFAULT: profile})
    try:
        session = cluster.connect()
    except NoHostAvailable as error:
        raise SystemExit(
            f"Cannot reach Cassandra at {hosts}:{port}. "
            "Start it with `docker compose up -d` in the cassandra folder "
            "and wait until `docker ps` shows it as healthy."
        ) from error

    if keyspace:
        session.set_keyspace(keyspace)
    return cluster, session
