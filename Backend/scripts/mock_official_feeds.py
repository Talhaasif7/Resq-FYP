"""Standalone loopback mock, never mounted in the ResQ application.

Run: python -m uvicorn mock_official_feeds:app --app-dir Backend/scripts --host 127.0.0.1 --port 8090
"""
from datetime import datetime, timedelta, timezone
from fastapi import FastAPI

app = FastAPI(title="ResQ MOCK feeds - not official government data")


@app.get("/{agency}.json")
def mock_events(agency: str):
    now = datetime.now(timezone.utc)
    # Stable timestamps across polls avoid generating a new revision every request.
    issued = now.replace(minute=0,second=0,microsecond=0)
    return {"events":[{"event_id":f"mock-{agency}-{issued.isoformat()}",
        "title":"MOCK flood advisory for development", "description":"MOCK: flood water has covered the road approach. This is a development fixture, not a real emergency.",
        "event_type":"flood", "severity":"high", "location":"Lahore (MOCK)",
        "latitude":31.52,"longitude":74.35,"timestamp":issued.isoformat(),
        "expires_at":(issued+timedelta(hours=2)).isoformat(),"confirmed":True},
        {"event_id":f"incomplete-{agency}","description":"MOCK advisory missing coordinates and severity"}]}
