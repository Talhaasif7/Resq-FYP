"""Dynamic, explicitly labelled ResQ exercise data; no agency impersonation."""
from datetime import datetime, timedelta, timezone
from random import Random

from fastapi import APIRouter, Response

router = APIRouter(prefix="/api/v1/mock", tags=["live simulation"])


def generate_events(now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    cycle = int(now.timestamp()) // 300
    issued = datetime.fromtimestamp(cycle * 300,timezone.utc)
    rng = Random(cycle)
    events = []
    for index, category in enumerate(("earthquakes","security","floods")):
        confirmed = index < 2
        title = ("Earthquake road inspection", "Road closure exercise", "Unconfirmed flood exercise")[index]
        description = (f"Simulation exercise in Lahore, Punjab at {issued:%H:%M} UTC: earthquake inspection teams recorded 2 roadblock points near Bridge Road. "
            "The emergency rescue team reports the road is blocked; help and rescue access are being checked. This is generated exercise data.")
        if not confirmed:
            description = "Simulation: I heard someone said flood water may have covered a road in Lahore. This unconfirmed exercise needs administrator review."
        events.append({"event_id":f"simulation-{cycle}-{index}","title":f"Simulation: {title} ({issued:%H:%M} UTC)",
            "title_ur":f"مشق: {('زلزلے کے بعد سڑک کا معائنہ','سڑک کی بندش','غیر مصدقہ سیلاب')[index]}",
            "description":description,"event_type":category,"severity":rng.choice(["moderate","high","critical"]),
            "location":"Lahore, Punjab (simulation)","latitude":round(rng.uniform(31.505,31.545),6),
            "longitude":round(rng.uniform(74.29,74.35),6),"timestamp":issued.isoformat(),
            "expires_at":(issued+timedelta(minutes=10)).isoformat(),"confirmed":confirmed})
    return {"simulation":True,"generated_at":now.isoformat(),"events":events}


@router.get("/agency-feed")
def agency_feed(response: Response):
    response.headers["Cache-Control"] = "no-store"
    return generate_events()
