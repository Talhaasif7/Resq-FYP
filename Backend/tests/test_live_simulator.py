from datetime import datetime, timedelta, timezone
from time import monotonic, sleep

from fastapi.testclient import TestClient
import pytest
from pydantic import ValidationError

from app.api.agency_simulator import generate_events
from app.core.config import settings
from app.db.official_feeds import SQLiteOfficialRepository, get_official_repository
from app.models.official_feeds import OfficialEvent, OfficialSource
from app.services.official_feeds import get_feed_sources, prepare


@pytest.fixture
def simulation(monkeypatch):
    monkeypatch.setattr(settings,"OFFICIAL_FEED_SOURCES",[])
    monkeypatch.setattr(settings,"NDMA_FEED_URL","")
    monkeypatch.setattr(settings,"PDMA_FEED_URL","")
    return get_feed_sources()[0]


def test_fallback_is_active_and_external_urls_take_precedence(simulation,monkeypatch):
    assert simulation.simulation and simulation.auto_publish
    monkeypatch.setattr(settings,"NDMA_FEED_URL","https://ndma.gov.pk/feed.json")
    assert not get_feed_sources()[0].simulation
    assert get_feed_sources()[0].auto_publish


def test_dynamic_events_are_stable_per_cycle_and_change_next_cycle():
    now=datetime.now(timezone.utc).replace(second=0,microsecond=0)
    issued=datetime.fromtimestamp(int(now.timestamp())//300*300,timezone.utc)
    first=generate_events(issued)
    repeat=generate_events(issued+timedelta(seconds=20))
    later=generate_events(issued+timedelta(minutes=5))
    assert first['events']==repeat['events']
    assert first['events']!=later['events']
    for event in first['events']:
        assert event['title'].startswith('Simulation:')
        assert 31.49<event['latitude']<31.56 and 74.28<event['longitude']<74.36
        assert OfficialEvent.model_validate(event)


def test_actual_trust_pipeline_publishes_labelled_samples_and_queues_uncertain(simulation):
    prepared=[prepare(simulation,event) for event in generate_events()['events']]
    published=[incident for record,incident in prepared if incident]
    assert len(published)==2
    assert all(incident.source=='demo' and incident.verified and incident.trustScore>=60 for incident in published)
    pending=[record for record,incident in prepared if not incident]
    assert len(pending)==1 and pending[0].is_simulation
    assert pending[0].analysis and pending[0].analysis['flags']


def test_server_startup_populates_feed_and_queue_without_external_server(app,repository,simulation):
    inbox=SQLiteOfficialRepository(repository.path)
    app.dependency_overrides[get_official_repository]=lambda:inbox
    app.dependency_overrides.pop(get_feed_sources)
    with TestClient(app) as client:
        assert client.get('/api/v1/mock/agency-feed').headers['cache-control']=='no-store'
        deadline=monotonic()+8
        while monotonic()<deadline:
            rows=client.get('/verify/feed').json()
            if len(rows)==2 and inbox.pending():
                break
            sleep(0.05)
        assert len(rows)==2
        assert all(row['source']=='demo' and row['title'].startswith('Simulation:') for row in rows)
        assert len(inbox.pending())==1
        assert app.state.official_feed_poller.health['resq-simulator']=='ok'
        assert client.get('/verify/health').json()['official_feeds_enabled'] is True


@pytest.mark.parametrize('change',[{'id':'fake-source'},{'url':'https://example.com/feed'},{'is_mock':False}])
def test_arbitrary_feeds_cannot_claim_builtin_simulation_privileges(simulation,change):
    with pytest.raises(ValidationError):
        OfficialSource.model_validate({**simulation.model_dump(),**change})


def test_admin_approval_preserves_simulation_labels(app,repository,simulation):
    from app.services.auth_provider import CurrentUser,get_current_user
    inbox=SQLiteOfficialRepository(repository.path)
    app.dependency_overrides[get_official_repository]=lambda:inbox
    app.dependency_overrides[get_current_user]=lambda:CurrentUser(id='fixture-admin',app_metadata={'role':'admin'})
    record,incident=prepare(simulation,generate_events()['events'][-1])
    inbox.ingest(record,incident)
    corrected={**record.raw,'confirmed':True,'title':'Reviewed sample road closure'}
    with TestClient(app) as client:
        response=client.post(f'/api/v1/admin/official-feeds/{record.id}/decision',json={
            'action':'approve','revision':1,'reason':'Verified as an exercise only','corrected_event':corrected})
        assert response.status_code==200
        saved=repository.list_reports()[0]
        assert saved.source=='demo' and saved.title.startswith('Simulation:')


@pytest.mark.skipif(__import__('os').getenv('RESQ_RUN_POSTGIS_TESTS')!='1',reason='Opt-in PostGIS rollback simulation')
def test_postgis_simulation_publication_is_labelled_and_routing_ignores_it(simulation):
    from pathlib import Path
    from sqlalchemy import text
    from test_safe_routing import run_spatial,seed_network,calculate
    async def scenario(session):
        from uuid import uuid4
        connection=await session.connection()
        raw=await connection.get_raw_connection()
        async with raw.driver_connection.cursor() as cursor:
            await cursor.execute((Path(__file__).parents[1]/'app/db/migrations/06_live_agency_simulator.sql').read_text(encoding='utf-8'),prepare=False)
        await seed_network(session)
        event=generate_events()['events'][0]
        event.update(latitude=31.5,longitude=74.3,event_id=f'rollback-{uuid4()}')
        record,incident=prepare(simulation,event)
        assert incident is not None
        await session.execute(text("SET LOCAL ROLE service_role"))
        saved=(await session.execute(text('SELECT public.ingest_official_event(CAST(:r AS jsonb),CAST(:i AS jsonb))'),
            {'r':record.model_dump_json(),'i':incident.model_dump_json()})).scalar_one()
        assert saved['status']=='PUBLISHED'
        row=(await session.execute(text('SELECT payload,position IS NOT NULL AS spatial FROM public.incidents WHERE id=CAST(:id AS uuid)'),{'id':record.id})).one()
        assert row.spatial and row.payload['source']=='demo'
        route=await calculate(session)
        assert route.status=='SAFE_ROUTE_FOUND'
        assert route.hazards.coordinates==[]
    run_spatial(scenario)
