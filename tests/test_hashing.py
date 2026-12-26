import hashlib
import json
from pathlib import Path

import duckdb
import mmh3
import pytest

from assignment import bucket
from assignment.hashing import HASHERS, fnv1a, murmur3

KEYS = ["", "a", "ab", "abc", "abcd", "exp.demo:user-1", "exp.demo:josé", "exp.demo:用户7"]


@pytest.mark.parametrize("key", KEYS)
def test_murmur3_matches_reference(key):
    assert murmur3(key) == mmh3.hash(key, signed=False)


def test_fnv1a_published_vectors():
    assert fnv1a("") == 0x811C9DC5
    assert fnv1a("a") == 0xE40C292C
    assert fnv1a("foobar") == 0xBF9CF968


def test_sha256_bucket_is_first_15_hex_digits():
    digest = hashlib.sha256(b"exp.demo:user-1").hexdigest()
    assert bucket("exp.demo", "user-1") == int(digest[:15], 16) % 10_000


def test_bucket_can_be_recomputed_in_sql():
    users = [f"user-{i}" for i in range(500)] + ["josé"]
    sql = """select cast('0x' || substr(sha256('exp.demo:' || u), 1, 15) as bigint) % 10000
             from (select unnest(?) as u)"""
    assert [r[0] for r in duckdb.execute(sql, [users]).fetchall()] == [
        bucket("exp.demo", u) for u in users
    ]


@pytest.mark.parametrize("hasher", HASHERS)
def test_bucket_range_and_determinism(hasher):
    values = [bucket("s", f"u{i}", hasher) for i in range(2_000)]
    assert min(values) >= 0 and max(values) < 10_000
    assert values == [bucket("s", f"u{i}", hasher) for i in range(2_000)]


@pytest.mark.parametrize(("salt", "unit"), [("", "u"), ("a:b", "u"), ("s", ""), ("s", 7)])
def test_bad_input(salt, unit):
    with pytest.raises(ValueError):
        bucket(salt, unit)


def test_vectors_are_frozen():
    """If this fails, live users would be reassigned. The JavaScript tests use this file too."""
    vectors = json.loads(Path(__file__).with_name("vectors.json").read_text())
    for v in vectors:
        assert bucket(v["salt"], v["unit_id"], v["hasher"]) == v["bucket"]
