from fastapi.testclient import TestClient

from app.main import app
from app.services.environment.manager import EnvironmentManager


async def test_environment_status_lists_all_services():
    status = await EnvironmentManager().status()

    assert set(status.keys()) == {"ambi-infra", "ambi-server", "ambi-agent", "mobile-phone", "mobile-watch"}
    assert all(value.value == "stopped" for value in status.values())


def test_environment_status_api():
    with TestClient(app) as client:
        resp = client.get("/environment/status")

    body = resp.json()
    assert body["code"] == 0
    assert body["data"]["services"]["ambi-server"] == "stopped"
