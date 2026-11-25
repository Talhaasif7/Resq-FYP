"""Deployment readiness and write-budget regressions."""
import asyncio
from contextlib import asynccontextmanager

import pytest
from fastapi import HTTPException
from redis.exceptions import ConnectionError as RedisConnectionError

from app.services.rate_limit import RateLimiter


def test_incident_and_chat_quotas_are_isolated():
    limiter = RateLimiter()

    async def exercise():
        for _ in range(5):
            await limiter.check("incident-ip", "192.0.2.10", 5)
        for _ in range(10):
            await limiter.check("chat-ip", "192.0.2.10", 10)
        with pytest.raises(HTTPException) as incident:
            await limiter.check("incident-ip", "192.0.2.10", 5)
        with pytest.raises(HTTPException) as chat:
            await limiter.check("chat-ip", "192.0.2.10", 10)
        assert incident.value.status_code == chat.value.status_code == 429
        assert int(incident.value.headers["Retry-After"]) > 0
        await limiter.check("incident-ip", "192.0.2.11", 5)

    asyncio.run(exercise())


def test_redis_failure_closes_write_quota():
    limiter = RateLimiter()

    class BrokenRedis:
        async def eval(self, *_args):
            raise RedisConnectionError("unavailable")

    limiter.client = BrokenRedis()
    with pytest.raises(HTTPException) as error:
        asyncio.run(limiter.check("incident-ip", "192.0.2.10", 5))
    assert error.value.status_code == 503


def test_healthz_reports_degraded_dependencies_without_secrets(client):
    response = client.get("/healthz")
    assert response.status_code == 503
    assert response.json()["status"] == "degraded"
    assert response.json()["checks"]["websocket"] == "ok"
    assert response.json()["checks"]["redis"] == "unavailable"


def test_healthz_reports_ready_only_after_spatial_and_redis_probes(client, app, monkeypatch):
    class Connection:
        async def execute(self, statement):
            assert str(statement) in {"SELECT 1", "SELECT PostGIS_Version()"}

    class Engine:
        @asynccontextmanager
        async def connect(self):
            yield Connection()

        async def dispose(self):
            pass

    async def redis_ping():
        return True

    app.state.routing_database.engine = Engine()
    monkeypatch.setattr(app.state.rate_limiter, "ping", redis_ping)
    response = client.get("/healthz")
    assert response.status_code == 200
    assert set(response.json()["checks"].values()) == {"ok"}


def test_sixth_incident_submission_is_rejected_before_analysis(client, citizen, report_data, monkeypatch):
    from app.services.verification import verification_engine

    for index in range(5):
        response = client.post("/verify/report", json={**report_data,
            "title": f"Flood observed near bridge sector {index}"})
        assert response.status_code == 201, response.text

    def should_not_run(**_kwargs):
        pytest.fail("Rate-limited submissions must not run analysis")

    monkeypatch.setattr(verification_engine, "verify_report", should_not_run)
    response = client.post("/verify/report", json={**report_data,
        "title": "Flood observed near bridge sector six"})
    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) > 0
