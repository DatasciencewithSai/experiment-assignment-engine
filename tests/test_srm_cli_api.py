import json
from pathlib import Path

import pytest
from scipy import stats

from assignment import srm_p_value
from assignment.cli import main

CONFIG = str(Path(__file__).parents[1] / "examples" / "config.json")


@pytest.mark.parametrize(
    ("counts", "weights"),
    [
        ([821_588, 815_482], [1, 1]),
        ([10, 20, 30], [1, 1, 1]),
        ([50, 60, 70, 20], [3, 3, 3, 1]),
        ([5, 5], [1, 1]),
        ([31, 30, 28, 35, 40, 29, 33], [1] * 7),
    ],
)
def test_srm_matches_scipy(counts, weights):
    expected = [sum(counts) * w / sum(weights) for w in weights]
    assert srm_p_value(counts, weights) == pytest.approx(stats.chisquare(counts, expected).pvalue)


def test_srm_bad_input():
    for args in (([1], [1]), ([0, 0], [1, 1]), ([1, -1], [1, 1]), ([1, 2], [1, 0])):
        with pytest.raises(ValueError):
            srm_p_value(*args)


def test_cli(capsys):
    main([CONFIG, "search_ranking", "user-1", "country=US"])
    assert json.loads(capsys.readouterr().out)["reason"] in ("assigned", "holdout")


def test_api(monkeypatch):
    monkeypatch.setenv("ASSIGN_CONFIG", CONFIG)
    from fastapi.testclient import TestClient

    from assignment.api import app

    client = TestClient(app)
    body = {"experiment": "search_ranking", "unit_id": "user-1", "attributes": {"country": "FR"}}
    assert client.post("/assign", json=body).json()["reason"] == "not_targeted"
    assert client.post("/assign", json={**body, "experiment": "x"}).status_code == 404
    assert client.post("/assign", json={**body, "unit_id": ""}).status_code == 422
