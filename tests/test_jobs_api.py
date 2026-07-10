import time

from fastapi.testclient import TestClient

from app.main import app
from app.services.worker.pipeline import FixBugPipeline


def _wait_for_finished(client: TestClient, item_id: str, timeout: float = 3.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        body = client.get(f"/jobs/{item_id}").json()
        if body["data"]["status"] in ("succeeded", "failed"):
            return body["data"]
        time.sleep(0.05)
    raise AssertionError(f"job {item_id} not finished within {timeout}s")


def test_create_job_and_query_until_finished():
    with TestClient(app) as client:
        resp = client.post("/jobs", json={"title": "demo bug", "description": "steps to reproduce..."})
        assert resp.status_code == 200
        item_id = resp.json()["data"]["item_id"]

        result = _wait_for_finished(client, item_id)

    assert result["status"] == "succeeded"
    assert [s["name"] for s in result["stages"]] == list(FixBugPipeline.STAGES)


def test_list_jobs():
    with TestClient(app) as client:
        client.post("/jobs", json={"title": "bug a"})
        client.post("/jobs", json={"title": "bug b"})
        body = client.get("/jobs").json()

    assert len(body["data"]["jobs"]) == 2


def test_get_unknown_job_returns_404():
    with TestClient(app) as client:
        resp = client.get("/jobs/nonexistent")

    assert resp.status_code == 404
    assert resp.json()["code"] == 20003
