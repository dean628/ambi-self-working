import pytest

from app.services.dispatch.broker import reset_broker
from app.services.worker.runner import reset_runner


@pytest.fixture(autouse=True)
def _reset_singletons():
    """每个用例拿到干净的 broker / runner，避免用例间串状态。"""
    reset_broker()
    reset_runner()
    yield
    reset_broker()
    reset_runner()
