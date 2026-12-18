import pytest

from app.config import settings

from .helpers import seed


@pytest.fixture
async def account(db_session, client, monkeypatch):
    monkeypatch.setattr(settings, "EVOLVE_PLAN_PROPOSALS", True)
    uid, headers = await seed(db_session)
    client.headers.update(headers)
    return uid
