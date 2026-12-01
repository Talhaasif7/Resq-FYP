"""Application composition, integration lifecycle and sanitized error handling."""
import logging
import asyncio
import httpx
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
from sqlalchemy import text

from app.api import accounts, admin_settings, agency_simulator, alerts, auth, community, google_auth, media, official_feeds, routing, shelters, sos, verify, voice
from app.db.routing import RoutingDatabase
from app.core.config import settings
from app.core.transport import close_http_client
from app.services.rate_limit import RateLimiter
from app.services.alerts import connection_manager

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    database = RoutingDatabase()
    database.configure()
    app.state.routing_database = database
    from app.db.notifications import get_notification_repository
    from app.services.alerts import AlertDispatcher
    from app.services.push import web_push
    notification_factory=app.dependency_overrides.get(get_notification_repository,get_notification_repository)
    notification_repository=notification_factory()
    web_push.configure()
    alert_tasks=[asyncio.create_task(AlertDispatcher(notification_repository).run()),
                 asyncio.create_task(web_push.run(notification_repository))]
    app.state.alert_tasks = alert_tasks
    poll_task = None
    feed_client = None
    from app.db.official_feeds import get_official_repository
    from app.services.official_feeds import OfficialFeedPoller, get_feed_sources
    # ASGI transport exercises the exact endpoint without depending on a listening
    # TCP socket during startup, port numbers, proxies or outbound network access.
    source_factory = app.dependency_overrides.get(get_feed_sources,get_feed_sources)
    repository_factory = app.dependency_overrides.get(get_official_repository,get_official_repository)
    sources = source_factory()
    internal = httpx.ASGITransport(app=app)
    local_only = all(source.simulation for source in sources)
    feed_client = httpx.AsyncClient(timeout=15,follow_redirects=False,trust_env=False,
        transport=internal if local_only else None,
        mounts=None if local_only else {"http://resq.internal":internal},
        limits=httpx.Limits(max_connections=4,max_keepalive_connections=4),
        headers={"User-Agent":"ResQ-public-advisory-reader/1.0 (crisis information service; low-frequency polling)"})
    poller = OfficialFeedPoller(sources,repository_factory(),feed_client)
    app.state.official_feed_poller = poller
    poll_task = asyncio.create_task(poller.run())
    # Bilingual alert voice: models load in a background thread, then audio is pre-generated.
    if settings.ENABLE_VOICE_MODELS and settings.ENVIRONMENT != "test":
        from app.db.reports import get_report_repository
        from app.services.voice import voice_engine
        from app.services.voice_warmer import VoiceWarmer
        report_factory = app.dependency_overrides.get(get_report_repository, get_report_repository)
        app.state.voice_tasks = [asyncio.create_task(asyncio.to_thread(voice_engine.load)),
                                 asyncio.create_task(VoiceWarmer(report_factory, repository_factory).run())]
    # Large model downloads are opt-in and never run on the request event loop.
    if settings.ENABLE_ML_MODELS:
        from app.services.verification import verification_engine
        task = asyncio.create_task(asyncio.to_thread(verification_engine._load_models))
        app.state.model_task = task
    try:
        yield
    finally:
        for alert_task in [*alert_tasks, *getattr(app.state, "voice_tasks", [])]:
            alert_task.cancel()
        await asyncio.gather(*alert_tasks,*getattr(app.state, "voice_tasks", []),return_exceptions=True)
        if poll_task:
            poll_task.cancel()
            try:
                await poll_task
            except asyncio.CancelledError:
                pass
        if feed_client:
            await feed_client.aclose()
        task = getattr(app.state, "model_task", None)
        if task and not task.done():
            task.cancel()
        await database.close()
        await app.state.rate_limiter.close()
        close_http_client()


def create_app() -> FastAPI:
    application = FastAPI(title="ResQ Crisis Intelligence API", version="1.0.0", lifespan=lifespan)
    application.state.rate_limiter = RateLimiter(settings.REDIS_URL)
    # The in-process simulator uses a fixed virtual host through ASGITransport.
    application.add_middleware(TrustedHostMiddleware,
                               allowed_hosts=[*settings.ALLOWED_HOSTS, "resq.internal"])
    application.add_middleware(CORSMiddleware, allow_origins=settings.CORS_ORIGINS,
                               allow_credentials=False, allow_methods=["GET", "POST", "OPTIONS"],
                               allow_headers=["Authorization", "Content-Type"])
    application.include_router(auth.router)
    application.include_router(accounts.router)
    application.include_router(google_auth.router)
    application.include_router(shelters.router)
    application.include_router(shelters.admin_router)
    application.include_router(shelters.community_router)
    application.include_router(verify.router)
    application.include_router(sos.router)
    application.include_router(sos.responder_router)
    application.include_router(admin_settings.router)
    application.include_router(voice.router)
    application.include_router(media.router)
    application.include_router(routing.router)
    application.include_router(official_feeds.router)
    application.include_router(official_feeds.public_router)
    application.include_router(agency_simulator.router)
    application.include_router(alerts.router)
    application.include_router(community.router)

    @application.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception):
        # Do not log tokens, report descriptions, GPS locations or provider response bodies.
        logger.error("Request failed: %s %s (%s)", request.method, request.url.path, type(exc).__name__)
        return JSONResponse(status_code=503, content={"detail": "Service temporarily unavailable. Please try again."})

    @application.get("/")
    def root():
        return {"name": "ResQ", "status": "ok", "docs": "/docs"}

    @application.get("/healthz", include_in_schema=False)
    async def healthz(request: Request):
        checks: dict[str, str] = {"database": "unavailable", "postgis": "unavailable",
                                  "redis": "unavailable", "websocket": "unavailable"}
        database: RoutingDatabase | None = getattr(request.app.state, "routing_database", None)
        if database is not None and database.engine is not None:
            try:
                async def probe_database() -> None:
                    async with database.engine.connect() as connection:
                        await connection.execute(text("SELECT 1"))
                        checks["database"] = "ok"
                        await connection.execute(text("SELECT PostGIS_Version()"))
                        checks["postgis"] = "ok"
                await asyncio.wait_for(probe_database(), timeout=2.5)
            except Exception:
                logger.warning("Health probe: spatial database unavailable")
        try:
            if await asyncio.wait_for(request.app.state.rate_limiter.ping(), timeout=1.5):
                checks["redis"] = "ok"
        except Exception:
            logger.warning("Health probe: Redis unavailable")
        alert_tasks = getattr(request.app.state, "alert_tasks", [])
        if isinstance(connection_manager.clients, set) and alert_tasks and not alert_tasks[0].done():
            checks["websocket"] = "ok"
        healthy = all(value == "ok" for value in checks.values())
        return JSONResponse(status_code=200 if healthy else 503,
                            content={"status": "ok" if healthy else "degraded", "checks": checks})

    return application


app = create_app()
