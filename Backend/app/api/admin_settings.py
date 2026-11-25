"""Administrator platform settings."""
from fastapi import APIRouter, Depends, Response
from starlette.concurrency import run_in_threadpool

from app.db.app_settings import PlatformSettings, SettingsRepository, SettingsView, get_settings_repository
from app.services.accounts import AccountAccess, get_admin

router = APIRouter(prefix="/api/v1/admin/settings", tags=["administration"])


@router.get("", response_model=SettingsView)
async def read_settings(response: Response, admin: AccountAccess = Depends(get_admin),
                        repository: SettingsRepository = Depends(get_settings_repository)):
    response.headers["Cache-Control"] = "no-store"
    return await run_in_threadpool(repository.current)


@router.post("", response_model=SettingsView)
async def update_settings(data: PlatformSettings, admin: AccountAccess = Depends(get_admin),
                          repository: SettingsRepository = Depends(get_settings_repository)):
    return await run_in_threadpool(repository.update, data, admin.user.id)
