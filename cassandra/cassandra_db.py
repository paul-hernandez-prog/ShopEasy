import os
from pathlib import Path

from cassandra.cluster import Cluster, ExecutionProfile, EXEC_PROFILE_DEFAULT
from cassandra.policies import DCAwareRoundRobinPolicy
from cassandra.query import dict_factory
from dotenv import load_dotenv

load_dotenv(Path(__file__).with_name(".env"))

KEYSPACE = os.getenv("CASSANDRA_KEYSPACE", "shopeasy")


def connect(keyspace=None):
    profile = ExecutionProfile(
        load_balancing_policy=DCAwareRoundRobinPolicy(local_dc="datacenter1"),
        row_factory=dict_factory,
        request_timeout=30,
    )
    cluster = Cluster(os.getenv("CASSANDRA_HOSTS", "127.0.0.1").split(","),
                      port=int(os.getenv("CASSANDRA_PORT", "9042")),
                      execution_profiles={EXEC_PROFILE_DEFAULT: profile})
    session = cluster.connect(keyspace)
    return cluster, session
