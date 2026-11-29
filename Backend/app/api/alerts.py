import json
from typing import Literal

from fastapi import APIRouter,Depends,HTTPException,Response,WebSocket
from pydantic import BaseModel,ConfigDict,Field,field_validator

from app.db.notifications import NotificationRepository,get_notification_repository
from app.services.auth_provider import CurrentUser,get_current_user
from app.services.alerts import connection_manager

router=APIRouter(tags=["emergency notifications"])


@router.websocket("/ws/alerts")
async def alert_stream(socket: WebSocket):
    await connection_manager.connect(socket)


class SubscriptionKeys(BaseModel):
    model_config=ConfigDict(extra="ignore")
    p256dh: str=Field(min_length=80,max_length=100,pattern=r"^[A-Za-z0-9_\-]+=*$")
    auth: str=Field(min_length=16,max_length=32,pattern=r"^[A-Za-z0-9_\-]+=*$")


class Subscription(BaseModel):
    """The browser's PushSubscription.toJSON(); expirationTime is ignored."""
    model_config=ConfigDict(extra="ignore")
    endpoint: str=Field(min_length=20,max_length=2048)
    keys: SubscriptionKeys

    @field_validator("endpoint")
    @classmethod
    def vendor_push_service(cls,value: str) -> str:
        from app.services.push import allowed_push_endpoint
        if not allowed_push_endpoint(value):
            raise ValueError("Unsupported push service")
        return value


class AlertArea(BaseModel):
    """Approximate area for regional alerts; the app rounds coordinates (about 1 km)."""
    model_config=ConfigDict(extra="forbid")
    latitude: float=Field(ge=23,le=37.5,allow_inf_nan=False)
    longitude: float=Field(ge=60,le=78,allow_inf_nan=False)
    radius_km: int=Field(ge=5,le=2000)

    @field_validator("latitude","longitude")
    @classmethod
    def coarse(cls,value: float) -> float:
        # Never store a precise home location for notifications.
        return round(value,2)


class Device(BaseModel):
    model_config=ConfigDict(extra="forbid")
    subscription: Subscription
    language: Literal["en","ur"]="en"
    area: AlertArea|None=None

    @property
    def token(self) -> str:
        # Canonical form so registration and removal hash identically.
        from app.services.push import parse_subscription
        token=json.dumps({"endpoint":self.subscription.endpoint,"keys":{"auth":self.subscription.keys.auth,
            "p256dh":self.subscription.keys.p256dh}},sort_keys=True,separators=(",",":"))
        if parse_subscription(token) is None:
            raise HTTPException(422,"Invalid push subscription keys.")
        return token


@router.get("/notifications/config")
def push_config(response: Response):
    from app.services.push import web_push
    from app.core.config import settings
    response.headers["Cache-Control"]="no-store"
    return {"available":web_push.available,
            "vapid_key":settings.WEBPUSH_VAPID_PUBLIC_KEY if web_push.available else None}


@router.post("/notifications/device",status_code=204)
def register(data: Device,user: CurrentUser=Depends(get_current_user),repository: NotificationRepository=Depends(get_notification_repository)):
    repository.register(user.id,data.token,data.language,data.area.model_dump() if data.area else None)
    return Response(status_code=204,headers={"Cache-Control":"no-store"})


@router.post("/notifications/device/remove",status_code=204)
def remove(data: Device,user: CurrentUser=Depends(get_current_user),repository: NotificationRepository=Depends(get_notification_repository)):
    repository.remove(user.id,data.token)
    return Response(status_code=204,headers={"Cache-Control":"no-store"})
