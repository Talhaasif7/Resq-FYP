import asyncio
import threading
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import httpx
import pytest
from pydantic import ValidationError

from app.db.official_feeds import SQLiteOfficialRepository, get_official_repository
from app.models.official_feeds import OfficialSource
from app.services.auth_provider import CurrentUser, get_current_user
from app.services.official_feeds import OfficialFeedPoller, parse_official_html, prepare
from app.services.verification import verification_engine


@pytest.fixture
def source():
    return OfficialSource(id="ndma",agency="NDMA",url="https://ndma.gov.pk/fixture.json",is_mock=False,auto_publish=True)


@pytest.fixture
def event():
    now = datetime.now(timezone.utc)
    return {"event_id":"alert-1","title":"Flood advisory near Lahore bridge", "description":"Flood water has covered the bridge approach in Lahore. The road is currently blocked.",
        "event_type":"flood", "severity":"high", "location":"Lahore", "latitude":31.52,"longitude":74.35,
        "timestamp":now.isoformat(),"expires_at":(now+timedelta(hours=2)).isoformat(),"confirmed":True}


@pytest.fixture
def trusted(monkeypatch):
    check = Mock(return_value={"flags":[],"ai_trust_rating":85})
    monkeypatch.setattr(verification_engine,"verify_report",check)
    return check


@pytest.fixture
def inbox(repository,app):
    store = SQLiteOfficialRepository(repository.path)
    app.dependency_overrides[get_official_repository] = lambda: store
    return store


@pytest.fixture
def admin(app):
    user = CurrentUser(id="admin-fixture",app_metadata={"role":"admin"})
    app.dependency_overrides[get_current_user] = lambda: user
    return user


def test_valid_official_event_publishes_once_and_runs_existing_trust_check(source,event,trusted,inbox,repository):
    record,incident = prepare(source,event)
    saved = inbox.ingest(record,incident)
    assert saved.status=="PUBLISHED"
    assert repository.list_reports()[0].source=="official"
    inbox.ingest(*prepare(source,event))
    assert len(repository.list_reports())==1
    with inbox.connect() as db:
        assert db.execute("SELECT count(*) FROM official_audit").fetchone()[0]==1
    assert trusted.call_args.kwargs["reporter_trust_score"]==100


@pytest.mark.parametrize("missing",["latitude","severity","timestamp","description"])
def test_incomplete_events_are_queued_without_fabricated_incidents(source,event,trusted,inbox,repository,missing):
    del event[missing]
    record,incident=prepare(source,event)
    assert incident is None
    inbox.ingest(record,incident)
    assert inbox.pending()[0].status=="PENDING_ADMIN_REVIEW"
    assert repository.list_reports()==[]


def test_revised_and_cross_source_duplicate_events_require_review(source,event,trusted,inbox,repository):
    inbox.ingest(*prepare(source,event))
    other=source.model_copy(update={"id":"pdma"})
    duplicate=inbox.ingest(*prepare(other,event))
    assert duplicate.status=="PENDING_ADMIN_REVIEW"
    assert "duplicate" in duplicate.reasons[-1]
    event["severity"]="critical"
    changed=inbox.ingest(*prepare(source,event))
    assert changed.revision==2 and changed.status=="PENDING_ADMIN_REVIEW"
    assert repository.list_reports()[0].severity=="high"


@pytest.mark.parametrize("change",[{"confirmed":False},{"timestamp":"2000-01-01T00:00:00Z"},{"latitude":999},{"expires_at":"2000-01-01T00:00:00Z"},{"confirmed":"true"}])
def test_unconfirmed_invalid_stale_and_expired_events_fail_closed(source,event,trusted,change):
    assert prepare(source,{**event,**change})[1] is None


def test_trust_flags_force_admin_review(source,event,trusted):
    trusted.return_value={"flags":["contradictory text"],"ai_trust_rating":90}
    assert prepare(source,event)[0].status=="PENDING_ADMIN_REVIEW"


def test_admin_can_correct_approve_and_cannot_replay_decision(client,admin,inbox,source,event,trusted,repository):
    incomplete={"event_id":"missing-geo","title":event["title"]}
    saved=inbox.ingest(*prepare(source,incomplete))
    assert client.get("/api/v1/admin/official-feeds/pending").json()[0]["id"]==saved.id
    path=f"/api/v1/admin/official-feeds/{saved.id}/decision"
    data={"action":"approve","revision":1,"reason":"Confirmed with issuing authority"}
    assert client.post(path,json=data).status_code==422
    data["corrected_event"]=event
    response=client.post(path,json=data)
    assert response.status_code==200
    assert response.headers["cache-control"]=="no-store"
    assert repository.list_reports()[0].verified
    assert repository.list_reports()[0].trustScore==50
    assert client.post(path,json=data).status_code==409


def test_unauthenticated_and_nonadmin_users_cannot_read_queue(client,inbox,citizen,app):
    assert client.get("/api/v1/admin/official-feeds/pending").status_code==403
    app.dependency_overrides.pop(get_current_user)
    assert client.get("/api/v1/admin/official-feeds/pending").status_code==401


def test_mock_can_only_be_discarded(client,admin,inbox,event,trusted,repository):
    source=OfficialSource(id="mock",agency="NDMA",url="http://127.0.0.1:8090/ndma.json")
    record=inbox.ingest(*prepare(source,event))
    path=f"/api/v1/admin/official-feeds/{record.id}/decision"
    assert client.post(path,json={"action":"approve","revision":1,"reason":"Reviewed mock alert"}).status_code==422
    assert client.post(path,json={"action":"discard","revision":1,"reason":"Development fixture discarded"}).status_code==200
    assert repository.list_reports()==[]


@pytest.mark.parametrize("url",["http://ndma.gov.pk/feed","https://example.com/feed","https://ndma.gov.pk/feed?key=secret"])
def test_invalid_official_source_configuration(url):
    with pytest.raises(ValidationError):
        OfficialSource(id="bad",agency="NDMA",url=url,is_mock=False,auto_publish=True)


def test_public_agency_page_links_enter_review_without_map_publication(inbox, repository):
    source = OfficialSource(id="ndma-page", agency="NDMA", url="https://ndma.gov.pk/alerts",
                            is_mock=False, auto_publish=False, format="html")
    html = b'<a href="/alerts/flood-lahore">Flood alert Lahore</a>' \
           b'<a href="https://evil.example/alert">Fake flood alert</a>' \
           b'<a href="/alerts/flood-lahore">Flood alert Lahore</a>'
    records = parse_official_html(source, html)
    assert len(records) == 1
    assert records[0]["source_url"] == "https://ndma.gov.pk/alerts/flood-lahore"
    record, incident = prepare(source, records[0])
    assert incident is None
    assert inbox.ingest(record, incident).status == "PENDING_ADMIN_REVIEW"
    assert repository.list_reports() == []
    async def poll_page():
        async with httpx.AsyncClient(transport=httpx.MockTransport(
            lambda request: httpx.Response(200, content=html, headers={"content-type": "text/html"})
        )) as client:
            poller = OfficialFeedPoller([source], inbox, client)
            await poller.poll_once()
            assert poller.health[source.id] == "ok"
    asyncio.run(poll_page())
    assert len(inbox.pending()) == 1
    with pytest.raises(ValidationError):
        OfficialSource(id="unsafe", agency="NDMA", url="https://ndma.gov.pk/alerts",
                       is_mock=False, auto_publish=True, format="html")


def test_poll_isolates_source_failures_and_recovers(source,event,trusted,inbox):
    bad=source.model_copy(update={"id":"bad","url":"https://ndma.gov.pk/bad.json"})
    state={"bad":True}
    def handle(request):
        if "bad.json" in str(request.url) and state["bad"]:
            return httpx.Response(200,text="{broken",headers={"content-type":"application/json"})
        return httpx.Response(200,json={"events":[event,{"event_id":"incomplete"}]})
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            poller=OfficialFeedPoller([bad,source],inbox,client)
            await poller.poll_once()
            assert poller.health["bad"]=="source_unavailable_or_invalid"
            assert poller.health["ndma"]=="ok"
            state["bad"]=False
            await poller.poll_once()
            assert poller.health["bad"]=="ok"
    asyncio.run(run())


def test_network_downtime_is_retryable(source,inbox):
    def handle(request):
        raise httpx.ConnectTimeout("unavailable")
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            poller=OfficialFeedPoller([source],inbox,client)
            await poller.poll_once()
            assert poller.health[source.id]=="source_unavailable_or_invalid"
    asyncio.run(run())


def test_expiry_removes_public_incident_and_official_cannot_be_community_moderated(source,event,trusted,inbox,repository):
    record=inbox.ingest(*prepare(source,event))
    with pytest.raises(ValueError,match="administrator"):
        repository.vote(record.id,"volunteer-1","downvote")
    with inbox.connect() as db:
        db.execute("UPDATE official_lifecycle SET expires_at='2000-01-01T00:00:00Z'")
    assert repository.list_reports()==[]


def test_lifespan_runs_poll_in_background_and_closes_client(app,source,event,trusted,inbox,repository,monkeypatch):
    from fastapi.testclient import TestClient
    from app.core.config import settings
    from app.db import official_feeds as storage
    from app.services.official_feeds import get_feed_sources
    app.dependency_overrides.pop(get_feed_sources)
    monkeypatch.setattr(settings,"OFFICIAL_FEED_SOURCES",[source])
    monkeypatch.setattr(storage,"get_official_repository",lambda:inbox)
    completed=threading.Event()
    original_poll=OfficialFeedPoller.poll_once
    original_client=httpx.AsyncClient
    async def poll(self):
        await original_poll(self)
        completed.set()
    monkeypatch.setattr(OfficialFeedPoller,"poll_once",poll)
    def client_factory(**kwargs):
        kwargs['transport']=httpx.MockTransport(lambda request:httpx.Response(200,json={"events":[event]}))
        return original_client(**kwargs)
    monkeypatch.setattr(httpx,"AsyncClient",client_factory)
    with TestClient(app):
        assert completed.wait(5)
        poller=app.state.official_feed_poller
        assert poller.health[source.id]=="ok"
        assert not poller.client.is_closed
    assert poller.client.is_closed
    assert len(repository.list_reports())==1


@pytest.mark.skipif(__import__('os').getenv('RESQ_RUN_POSTGIS_TESTS')!='1',reason="Opt-in rollback PostGIS integration")
def test_postgis_atomic_official_publication_revision_and_dedup(source,event,trusted):
    import json
    from pathlib import Path
    from uuid import uuid4
    from sqlalchemy import text
    from test_safe_routing import run_spatial
    async def scenario(session):
        exists=(await session.execute(text("SELECT to_regprocedure('public.ingest_official_event(jsonb,jsonb)')"))).scalar_one()
        if exists is None:
            connection=await session.connection()
            raw=await connection.get_raw_connection()
            async with raw.driver_connection.cursor() as cursor:
                await cursor.execute((Path(__file__).parents[1]/'app/db/migrations/05_official_feeds.sql').read_text(encoding='utf-8'),prepare=False)
        event['event_id']=str(uuid4())
        record,incident=prepare(source,event)
        async def ingest(record,incident):
            return (await session.execute(text("SELECT public.ingest_official_event(CAST(:record AS jsonb),CAST(:incident AS jsonb))"),
                {'record':record.model_dump_json(),'incident':incident.model_dump_json() if incident else None})).scalar_one()
        await session.execute(text("SET LOCAL ROLE service_role"))
        assert (await ingest(record,incident))['status']=='PUBLISHED'
        assert (await ingest(record,incident))['revision']==1
        row=(await session.execute(text("SELECT reporter_id,verified,expires_at FROM public.incidents WHERE id=CAST(:id AS uuid)"),{'id':record.id})).one()
        assert row.reporter_id is None and row.verified and row.expires_at is not None
        other=source.model_copy(update={'id':'pdma-fixture'})
        duplicate=await ingest(*prepare(other,event))
        assert duplicate['status']=='PENDING_ADMIN_REVIEW'
        event['severity']='critical'
        changed=await ingest(*prepare(source,event))
        assert changed['revision']==2 and changed['status']=='PENDING_ADMIN_REVIEW'
        assert (await session.execute(text("SELECT payload->>'severity' FROM public.incidents WHERE id=CAST(:id AS uuid)"),{'id':record.id})).scalar_one()=='high'
        changed['status']='PUBLISHED'
        changed['reviewed_by']='rollback-admin-fixture'
        changed['review_reason']='Independently checked revision'
        revised_incident=prepare(source,event)[1]
        query=text("SELECT public.review_official_event(CAST(:record AS jsonb),CAST(:incident AS jsonb),2)")
        params={'record':json.dumps(changed),'incident':revised_incident.model_dump_json()}
        assert (await session.execute(query,params)).scalar_one()['status']=='PUBLISHED'
        assert (await session.execute(query,params)).scalar_one() is None
    run_spatial(scenario)
