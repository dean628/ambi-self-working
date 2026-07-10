import pytest

from app.services.dispatch.broker import InMemoryBroker, get_broker
from app.services.dispatch.models import WorkItem, WorkItemType, WorkSource


async def test_inmemory_broker_roundtrip():
    broker = InMemoryBroker()
    item = WorkItem(title="demo bug")

    await broker.publish(item)
    assert broker.size() == 1

    got = await broker.get()
    assert got.id == item.id
    assert broker.size() == 0


def test_work_item_defaults():
    item = WorkItem(title="demo bug")
    assert item.type is WorkItemType.FIX_BUG
    assert item.source is WorkSource.MANUAL
    assert item.id


def test_get_broker_returns_singleton():
    assert get_broker() is get_broker()


async def test_unsupported_backend_raises(monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings().mq, "backend", "kafka")
    with pytest.raises(ValueError, match="Unsupported MQ backend"):
        get_broker()
