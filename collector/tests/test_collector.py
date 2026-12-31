import pytest
from fastapi.testclient import TestClient

from nix_strays_collector.app import create_app
from nix_strays_collector.store import Place, Store

PLACES = [
    Place("everywhere", frozenset({"lap1", "lap2", "server"})),
    Place("laptops", frozenset({"lap1", "lap2"})),
    Place("lap1", frozenset({"lap1"})),
    Place("server", frozenset({"server"})),
]


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(Store(str(tmp_path / "c.db"), PLACES)))


def row(package, day="2026-01-01", kind="nix-shell", actor="user", requests=1, uses=1):
    return dict(package=package, day=day, kind=kind, actor=actor, requests=requests, uses=uses)


def push(client, host, *usage, configured=(), names=None):
    r = client.post(
        "/api/push", json={"host": host, "configured": list(configured), "names": names or {}, "usage": list(usage)}
    )
    assert r.status_code == 200, r.text


def packages(client):
    return {p["package"]: p for p in client.get("/api/packages").json()["packages"]}


def test_repeated_push_does_not_double(client):
    push(client, "lap1", row("dig"))
    push(client, "lap1", row("dig", requests=2, uses=5))
    p = packages(client)["dig"]
    assert (p["requests"], p["uses"], p["days"]) == (2, 5, 1)


def test_suggests_the_narrowest_place(client):
    push(client, "lap1", row("a"), row("b"), row("c"))
    push(client, "lap2", row("b"))
    push(client, "server", row("c"))
    got = packages(client)
    assert [got[n]["suggested"] for n in "abc"] == ["lap1", "laptops", "everywhere"]


def test_suggestion_covers_hosts_that_already_have_it(client):
    push(client, "lap1", configured=["btop"])
    push(client, "server", row("btop"))
    assert packages(client)["btop"]["suggested"] == "everywhere"


def test_ranked_by_days_then_hosts(client):
    push(client, "lap1", row("often", uses=99), row("steady"), row("steady", day="2026-01-02"), row("both"))
    push(client, "lap2", row("both"))
    assert list(packages(client)) == ["steady", "both", "often"]


def test_claude_and_projects_are_left_out(client):
    push(client, "lap1", row("a", actor="claude"), row("b", kind="project"))
    assert packages(client) == {}


def test_decision_until_configured(client):
    push(client, "lap1", row("dig"), names={"dig": ["bind"]})
    assert packages(client)["dig"]["state"] == "open"
    assert client.put("/api/decisions/dig", json={"place": "laptops"}).status_code == 200
    assert packages(client)["dig"]["state"] == "decided"
    push(client, "lap2")
    push(client, "lap1", row("dig"), names={"dig": ["bind"]}, configured=["bind"])
    assert packages(client)["dig"]["state"] == "decided"  # lap2 still lacks it
    push(client, "lap2", configured=["bind"])
    assert packages(client)["dig"]["state"] == "configured"


def test_configured_under_another_name(client):
    # As hosts report it: comma is installed as comma-with-db, dig comes with bind.
    push(client, "lap1", row("comma"), row("dig"), names={"dig": ["bind"]}, configured=["comma-with-db", "comma", "dig"])
    assert {p["state"] for p in packages(client).values()} == {"configured"}


def test_ignore_and_undo(client):
    push(client, "lap1", row("wine"))
    client.put("/api/decisions/wine", json={"place": None})
    assert packages(client)["wine"]["state"] == "ignored"
    client.delete("/api/decisions/wine")
    assert packages(client)["wine"]["state"] == "open"


def test_rejects_the_unknown(client):
    assert client.post("/api/push", json={"host": "x", "configured": [], "names": {}, "usage": []}).status_code == 404
    push(client, "lap1", row("dig"))
    assert client.put("/api/decisions/dig", json={"place": "moon"}).status_code == 404
    assert client.put("/api/decisions/nope", json={"place": None}).status_code == 404


def test_needs_a_json_content_type(client):
    """Other sites' pages can't send one without a CORS preflight, which fails."""
    push(client, "lap1", row("dig"))
    r = client.put("/api/decisions/dig", content='{"place": null}', headers={"Content-Type": "text/plain"})
    assert r.status_code == 422
