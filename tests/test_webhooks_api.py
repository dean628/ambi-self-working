from fastapi.testclient import TestClient

from app.main import app


def test_linear_webhook_accepts_issue_event():
    payload = {"action": "create", "data": {"id": "AMBI-123", "title": "app crashes on launch"}}
    with TestClient(app) as client:
        resp = client.post("/webhooks/linear", json=payload)

    body = resp.json()
    assert body["code"] == 0
    assert body["data"]["accepted"] is True
    assert body["data"]["item_id"]


def test_linear_webhook_ignores_unparseable_event():
    with TestClient(app) as client:
        resp = client.post("/webhooks/linear", json={"action": "remove"})

    assert resp.json()["data"]["accepted"] is False


def test_bug_tracker_webhook_accepts_generic_payload():
    payload = {"id": "BUG-7", "title": "watch app disconnects", "description": "..."}
    with TestClient(app) as client:
        resp = client.post("/webhooks/bug-tracker", json=payload)

    assert resp.json()["data"]["accepted"] is True
