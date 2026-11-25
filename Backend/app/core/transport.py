"""One thread-safe HTTP connection pool per API process, with no user session state."""
from functools import lru_cache

import httpx

from app.core.config import settings


@lru_cache(maxsize=1)
def get_http_client() -> httpx.Client:
    return httpx.Client(
        timeout=settings.API_TIMEOUT_SECONDS,
        limits=httpx.Limits(max_connections=100, max_keepalive_connections=20),
    )


def close_http_client() -> None:
    if get_http_client.cache_info().currsize:
        get_http_client().close()
        get_http_client.cache_clear()
