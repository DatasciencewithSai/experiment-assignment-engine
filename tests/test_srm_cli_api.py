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


def test_api(monkeypatch, tmp_path):
    monkeypatch.setenv("ASSIGN_CONFIG", CONFIG)
    monkeypatch.setenv("ASSIGN_DB", str(tmp_path / "e.db"))
    from fastapi.testclient import TestClient

    from assignment.api import app, exposures

    client = TestClient(app)
    body = {"experiment": "search_ranking", "unit_id": "user-1", "attributes": {"country": "FR"}}
    assert client.post("/assign", json=body).json()["reason"] == "not_targeted"
    assert client.post("/assign", json={**body, "experiment": "x"}).status_code == 404
    assert client.post("/assign", json={**body, "unit_id": ""}).status_code == 422

    users = [f"user-{i}" for i in range(30)]
    replies = [
        client.post("/expose", json={"experiment": "checkout_button", "unit_id": u}).json()
        for u in users
    ]
    assert all(r["logged"] == (r["variant"] is not None) for r in replies)
    assert len(exposures.read("checkout_button").first) == sum(r["logged"] for r in replies) > 0
    client.post("/assign", json={"experiment": "checkout_copy", "unit_id": "user-1"})
    assert exposures.read("checkout_copy").first == {}

    new = {"key": "t", "layer": "new", "variants": ["control", "b"], "guardrail_base": 0.05}
    new["stages"] = [[500, 1], [10_000, 1]]
    assert client.post("/experiments", json=new).status_code == 200
    assert client.post("/experiments", json=new).status_code == 409
    assert client.post("/experiments/nope/start").status_code == 404
    assert client.post("/experiments/t/start").json()["status"] == "running"
    totals = {"users": [500, 500], "guardrail": [25, 25]}
    assert client.post("/experiments/t/review", json=totals).json()["action"] == "advance"
    assert client.post("/experiments/t/review", json={**totals, "users": [5]}).status_code == 409
    assert client.post("/experiments/t/launch?winner=b").json()["winner"] == "b"
    assert client.post("/assign", json={"experiment": "t", "unit_id": "u"}).json()["variant"] == "b"
    actions = [h["action"] for h in client.get("/history").json()]
    assert actions == ["created", "started", "advanced", "launched"]
    assert len(client.get("/experiments").json()) == 4
