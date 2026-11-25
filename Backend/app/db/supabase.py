"""Service-only database access. Auth lives in services/auth_provider.py."""
from app.core.config import settings
from app.core.transport import get_http_client


def database_request(method: str, resource: str, *, body: dict | None = None,
                     params: dict | list[tuple[str, str]] | None = None,
                     prefer: str = "return=representation"):
    if not settings.SUPABASE_URL or not settings.SUPABASE_SERVICE_ROLE_KEY:
        raise RuntimeError("Supabase report store is not configured")
    response = get_http_client().request(
        method,
        f"{settings.SUPABASE_URL.rstrip('/')}/rest/v1/{resource}",
        headers={
            "apikey": settings.SUPABASE_SERVICE_ROLE_KEY,
            "Authorization": f"Bearer {settings.SUPABASE_SERVICE_ROLE_KEY}",
            "Prefer": prefer,
        },
        json=body,
        params=params,
    )
    response.raise_for_status()
    return response.json() if response.content else []
