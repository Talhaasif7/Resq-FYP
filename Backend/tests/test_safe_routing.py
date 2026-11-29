"""API checks plus opt-in, rollback-only tests against actual PostGIS/pgRouting.

RESQ_RUN_POSTGIS_TESTS=1 enables spatial integration and the 50km benchmark.
Synthetic road/hazard fixtures are never committed or broadcast as incidents.
"""
import asyncio
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
from time import perf_counter
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.routing import RoutingDatabase, get_routing_session
from app.models.routing import SafeRouteInput
from app.services.auth_provider import CurrentUser, get_current_user
from app.services.routing import calculate_safe_route, route_adapter

ENDPOINT = "/routing/safe-route"
REQUEST = {"origin": {"latitude": 31.5, "longitude": 74.3},
           "destination": {"latitude": 31.5, "longitude": 74.32}}
NO_ROUTE = {"status": "NO_SAFE_ROUTE_FOUND", "message": "No safe alternative route found. Please stay in place and await updates.", "safe_route": None}


def without_direct(route):
    """The fixed no-route contract; the ordinary-route comparison is checked separately."""
    return {key: value for key, value in route.model_dump().items() if key != "direct"}


def found_payload():
    now = datetime.now(timezone.utc)
    return {"status": "SAFE_ROUTE_FOUND", "message": "Route avoids currently reported hazard zones.",
        "safe_route": {"type": "LineString", "coordinates": [[74.3,31.5],[74.3,31.515],[74.32,31.515],[74.32,31.5]]},
        "hazards": {"type": "MultiPolygon", "coordinates": []}, "distance_m": 5200,
        "snapped_origin": [74.3,31.5], "snapped_destination": [74.32,31.5],
        "checked_at": now.isoformat(), "expires_at": (now+timedelta(seconds=15)).isoformat(),
        "hazard_version": 1, "graph_version": 1, "network": "Test network", "source": "OpenStreetMap"}


@pytest.fixture
def route_session(app):
    session = AsyncMock(spec=AsyncSession)
    session.execute.return_value = Mock(scalar_one=lambda: found_payload())
    async def override():
        yield session
    app.dependency_overrides[get_routing_session] = override
    return session


def test_successful_safe_route_returns_typed_geojson(client, citizen, route_session):
    response = client.post(ENDPOINT, json=REQUEST)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "SAFE_ROUTE_FOUND"
    assert response.json()["safe_route"]["type"] == "LineString"
    assert response.json()["safe_route"]["coordinates"][0] == [74.3,31.5]
    assert response.headers["cache-control"] == "no-store"


def test_no_safe_route_found_fallback_has_exact_contract(client, citizen, route_session):
    route_session.execute.return_value = Mock(scalar_one=lambda: NO_ROUTE)
    response = client.post(ENDPOINT, json=REQUEST)
    assert response.status_code == 200
    assert response.json() == {**NO_ROUTE, "direct": None}


def test_unapproved_and_guest_accounts_cannot_request_private_routes(app, client, route_session):
    assert client.post(ENDPOINT, json=REQUEST).status_code == 401
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(id="unapproved", user_metadata={"account_status":"approved"})
    assert client.post(ENDPOINT, json=REQUEST).status_code == 403
    route_session.execute.assert_not_called()


@pytest.mark.parametrize("payload", [
    {**REQUEST, "origin": {"latitude": 0, "longitude": 74.3}},
    {**REQUEST, "destination": REQUEST["origin"]},
    {**REQUEST, "destination": {"latitude": 34, "longitude": 74.3}},
    {**REQUEST, "avoid_hazards": False},
])
def test_invalid_or_safety_override_inputs_are_rejected(client, citizen, route_session, payload):
    assert client.post(ENDPOINT, json=payload).status_code == 422
    route_session.execute.assert_not_called()


@pytest.mark.parametrize("status,expected", [("ROAD_NETWORK_UNAVAILABLE",503), ("ROUTING_CAPACITY_EXCEEDED",503),
                                            ("ENDPOINT_NOT_ON_ROAD",422), ("ROUTE_TOO_LONG",422)])
def test_data_failures_are_not_reported_as_no_safe_route(client, citizen, route_session, status, expected):
    route_session.execute.return_value = Mock(scalar_one=lambda: {"status": status})
    response = client.post(ENDPOINT, json=REQUEST)
    assert response.status_code == expected
    assert response.json() != NO_ROUTE


def test_timeout_never_falls_back_to_an_unchecked_route(client, citizen, route_session):
    route_session.execute.side_effect = TimeoutError()
    assert client.post(ENDPOINT, json=REQUEST).status_code == 504


def test_database_failure_does_not_expose_coordinates_or_credentials(client, citizen, route_session):
    from sqlalchemy.exc import DBAPIError
    route_session.execute.side_effect = DBAPIError("private-sql", {}, Exception("private-database-password"))
    response = client.post(ENDPOINT, json=REQUEST)
    assert response.status_code == 503
    assert "private-" not in response.text


POSTGIS = pytest.mark.skipif(os.getenv("RESQ_RUN_POSTGIS_TESTS") != "1", reason="Opt-in real PostGIS rollback integration test")


def run_spatial(scenario):
    async def run():
        database = RoutingDatabase()
        original = (settings.ROUTING_ENABLED, settings.ROUTING_DB_POOLER_HOST)
        settings.ROUTING_ENABLED = True
        settings.ROUTING_DB_POOLER_HOST = os.getenv("ROUTING_DB_POOLER_HOST", original[1])
        database.configure()
        try:
            assert database.engine is not None
            async with database.engine.connect() as connection:
                transaction = await connection.begin()
                try:
                    await connection.exec_driver_sql("SET LOCAL search_path=public,extensions")
                    await connection.exec_driver_sql("SET LOCAL jit=off")
                    # Apply new schema only within this rollback transaction when
                    # testing before deployment. Existing migration files are untouched.
                    exists = (await connection.execute(text("SELECT to_regprocedure('public.resq_safe_route(float8,float8,float8,float8)')"))).scalar_one()
                    if exists is None:
                        migration = Path(__file__).parents[1]/"app/db/migrations/04_safe_routing.sql"
                        raw = await connection.get_raw_connection()
                        async with raw.driver_connection.cursor() as cursor:
                            await cursor.execute(migration.read_text(encoding="utf-8"), prepare=False)
                    async with AsyncSession(bind=connection, join_transaction_mode="create_savepoint") as session:
                        await scenario(session)
                finally:
                    await transaction.rollback()
        finally:
            settings.ROUTING_ENABLED, settings.ROUTING_DB_POOLER_HOST = original
            await database.close()
    # Psycopg uses readiness polling; Windows requires a selector event loop.
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(run())


async def seed_network(session: AsyncSession, *, oneway=False):
    region = str(uuid4())
    await session.execute(text("INSERT INTO public.routing_regions(id,name,coverage,imported_at) VALUES(:id,'Rollback road fixture',ST_MakeEnvelope(74.25,31.45,74.36,31.55,4326),now()+interval '1 day')"), {"id": region})
    coords = {1:(74.3,31.5),2:(74.31,31.5),3:(74.32,31.5),4:(74.3,31.515),5:(74.32,31.515)}
    for node,(lon,lat) in coords.items():
        await session.execute(text("INSERT INTO public.routing_nodes(region_id,id,geom) VALUES(:r,:id,ST_SetSRID(ST_MakePoint(:lon,:lat),4326))"), {"r":region,"id":node,"lon":lon,"lat":lat})
    for idx,(source,target) in enumerate([(1,2),(2,3),(1,4),(4,5),(5,3)],1):
        a,b=coords[source],coords[target]
        await session.execute(text("INSERT INTO public.routing_edges(id,region_id,source,target,osm_way_id,segment,geom,reverse_allowed) "
            "VALUES(:id,:r,:s,:t,1,:segment,ST_GeomFromText(:wkt,4326),:reverse)"),
            {"id":8000000000000000+idx,"r":region,"s":source,"t":target,"segment":idx,
             "wkt":f"LINESTRING({a[0]} {a[1]},{b[0]} {b[1]})","reverse":not oneway})
    return region


async def seed_hazard(session, lon=74.31, lat=31.5, *, status="verified", resolved=False, expired=False, category=None):
    report_id = str(uuid4())
    owner = (await session.execute(text("SELECT id FROM auth.users WHERE email_confirmed_at IS NOT NULL LIMIT 1"))).scalar_one()
    verified = status.lower() == "verified"
    payload = json.dumps({"id":report_id,"verified":verified,"status":status,
                          **({"category":category} if category else {})})
    await session.execute(text("INSERT INTO public.incidents(id,reporter_id,payload,verified,latitude,longitude,resolved_at,expires_at) "
        "VALUES(:id,:owner,CAST(:payload AS jsonb),:verified,:lat,:lon,CASE WHEN :resolved THEN now() ELSE NULL END,CASE WHEN :expired THEN now()-interval '1 second' ELSE NULL END)"),
        {"id":report_id,"owner":owner,"payload":payload,"verified":verified,"lat":lat,"lon":lon,"resolved":resolved,"expired":expired})
    return report_id


async def calculate(session, request=REQUEST):
    await session.execute(text("SET LOCAL ROLE resq_router"))
    await session.execute(text("SET LOCAL statement_timeout='1600ms'"))
    return await calculate_safe_route(SafeRouteInput.model_validate(request), session)


@POSTGIS
def test_postgis_route_follows_roads_and_strictly_avoids_hazards():
    async def scenario(session):
        await seed_network(session)
        await seed_hazard(session)
        route = await calculate(session)
        assert route.status == "SAFE_ROUTE_FOUND"
        assert any(lat > 31.51 for lon,lat in route.safe_route.coordinates)
        intersects = (await session.execute(text("SELECT ST_Intersects(ST_GeomFromGeoJSON(:line),ST_GeomFromGeoJSON(:hazards))"),
            {"line":route.safe_route.model_dump_json(),"hazards":route.hazards.model_dump_json()})).scalar_one()
        assert intersects is False
        assert route.distance_m > 3500
    run_spatial(scenario)


@POSTGIS
def test_postgis_origin_in_hazard_returns_no_safe_route():
    async def scenario(session):
        await seed_network(session)
        await seed_hazard(session,74.3,31.5)
        route = await calculate(session)
        assert without_direct(route) == NO_ROUTE
    run_spatial(scenario)


@POSTGIS
def test_postgis_surrounded_origin_has_no_path_even_outside_individual_zones():
    async def scenario(session):
        from math import cos,sin,pi
        await seed_network(session)
        for i in range(8):
            await seed_hazard(session,74.3+0.0105*cos(i*pi/4),31.5+0.009*sin(i*pi/4),status="ACTIVE")
        route=await calculate(session)
        assert without_direct(route) == NO_ROUTE
    run_spatial(scenario)


@POSTGIS
@pytest.mark.parametrize("status,resolved,expired", [("pending",False,False),("rejected",False,False),("verified",True,False),("verified",False,True)])
def test_postgis_ignores_pending_rejected_resolved_and_expired_hazards(status,resolved,expired):
    async def scenario(session):
        await seed_network(session)
        await seed_hazard(session,status=status,resolved=resolved,expired=expired)
        route=await calculate(session)
        assert route.status=="SAFE_ROUTE_FOUND"
        assert route.distance_m<2000
        assert route.hazards.coordinates==[]
    run_spatial(scenario)


@POSTGIS
def test_postgis_respects_one_way_edges():
    async def scenario(session):
        await seed_network(session,oneway=True)
        route=await calculate(session,{"origin":REQUEST["destination"],"destination":REQUEST["origin"]})
        assert without_direct(route) == NO_ROUTE
    run_spatial(scenario)


@POSTGIS
def test_postgis_missing_boundary_coverage_is_not_reported_as_entrapment():
    async def scenario(session):
        from fastapi import HTTPException
        region=await seed_network(session,oneway=True)
        await session.execute(text("UPDATE public.routing_regions SET coverage=ST_MakeEnvelope(74.29,31.49,74.3201,31.53,4326) WHERE id=:id"),{"id":region})
        with pytest.raises(HTTPException) as failure:
            await calculate(session,{"origin":REQUEST["destination"],"destination":REQUEST["origin"]})
        assert failure.value.status_code==503
    run_spatial(scenario)


@POSTGIS
def test_postgis_splits_same_road_at_interior_coordinates():
    async def scenario(session):
        await seed_network(session)
        route=await calculate(session,{"origin":{"latitude":31.5,"longitude":74.302},"destination":{"latitude":31.5,"longitude":74.308}})
        assert route.status=="SAFE_ROUTE_FOUND"
        assert route.safe_route.coordinates[0]==pytest.approx((74.302,31.5))
        assert route.safe_route.coordinates[-1]==pytest.approx((74.308,31.5))
        assert route.distance_m<600
    run_spatial(scenario)


@POSTGIS
def test_postgis_new_hazard_dynamically_changes_the_route():
    async def scenario(session):
        await seed_network(session)
        before=await calculate(session)
        assert before.status=="SAFE_ROUTE_FOUND" and before.distance_m<2000
        await session.execute(text("SET LOCAL ROLE postgres"))
        await seed_hazard(session)
        after=await calculate(session)
        assert after.status=="SAFE_ROUTE_FOUND" and after.distance_m>3500
        assert after.hazard_version>before.hazard_version
        assert after.safe_route.coordinates!=before.safe_route.coordinates
    run_spatial(scenario)


@POSTGIS
def test_postgis_50km_spatial_calculation_budget():
    async def scenario(session):
        region=str(uuid4())
        await session.execute(text("INSERT INTO public.routing_regions(id,name,coverage,imported_at) VALUES(:r,'Rollback 50km benchmark',ST_MakeEnvelope(73.9,31.4,74.7,31.6,4326),now()+interval '1 day')"),{"r":region})
        await session.execute(text("INSERT INTO public.routing_nodes(region_id,id,geom) SELECT :r,1+x+241*y,ST_SetSRID(ST_MakePoint(74.0+x*0.0021,31.5+y*0.0008),4326) FROM generate_series(0,240)x CROSS JOIN generate_series(0,20)y"),{"r":region})
        # Two batched statements keep setup outside the measured spatial calculation.
        for axis,delta,condition in [(0,1,"(a.id-1)%241<240"),(1,241,"a.id<=241*20")]:
            await session.execute(text("INSERT INTO public.routing_edges(id,region_id,source,target,osm_way_id,segment,geom) "
                "SELECT 8100000000000000+a.id*2+:axis,:r,a.id,b.id,2,a.id*2+:axis,ST_MakeLine(a.geom,b.geom) "
                "FROM public.routing_nodes a JOIN public.routing_nodes b ON a.region_id=b.region_id AND b.id=a.id+:delta "
                "WHERE a.region_id=CAST(:r AS uuid) AND "+condition), {"r":region,"axis":axis,"delta":delta})
        await session.execute(text("ANALYZE public.routing_edges"))
        for longitude in [74.12,74.25,74.38]:
            await seed_hazard(session,longitude,31.5)
        request={"origin":{"latitude":31.5,"longitude":74.0},"destination":{"latitude":31.5,"longitude":74.504}}
        await session.execute(text("SET LOCAL ROLE resq_router"))
        await session.execute(text("SET LOCAL statement_timeout='1600ms'"))
        # NFR-04 bounds spatial execution, not the workstation-to-database
        # network. PostgreSQL reports execution + output serialization locally;
        # keep transport measurements separate. API timeout behavior is tested
        # above and the runtime's 1.9-second deadline remains unchanged.
        data=SafeRouteInput.model_validate(request)
        parameters={"olon":data.origin.longitude,"olat":data.origin.latitude,
                    "dlon":data.destination.longitude,"dlat":data.destination.latitude}
        query="SELECT public.resq_safe_route(:olon,:olat,:dlon,:dlat)"
        durations=[]
        round_trips=[]
        # SERIALIZE (output cost) exists from PostgreSQL 17, which Supabase runs.
        version=int((await session.execute(text("SHOW server_version_num"))).scalar_one())
        explain="EXPLAIN (ANALYZE,SERIALIZE TEXT,FORMAT JSON) " if version>=170000 else "EXPLAIN (ANALYZE,FORMAT JSON) "
        for _ in range(3):
            start=perf_counter()
            plan=(await session.execute(text(explain+query),parameters)).scalar_one()[0]
            round_trips.append(perf_counter()-start)
            durations.append((plan["Planning Time"]+plan["Execution Time"])/1000)
            assert plan["Plan"]["Actual Rows"]==1
        route=route_adapter.validate_python((await session.execute(text(query),parameters)).scalar_one())
        assert route.status=="SAFE_ROUTE_FOUND" and 47000<route.distance_m<50000
        assert max(durations)<2.0
        # Whole request: safe route plus the usual-route comparison (FR-09).
        start=perf_counter()
        compared=await calculate_safe_route(data,session)
        comparison_seconds=perf_counter()-start
        assert compared.direct is not None and compared.direct.blocked and len(compared.direct.blockers)==3
        assert compared.direct.distance_m<=compared.distance_m
        print(json.dumps({"routing_spatial_seconds":durations,"query_round_trip_seconds":round_trips,
                          "with_comparison_seconds":comparison_seconds,
                          "edges":9860,"distance_m":route.distance_m,"usual_distance_m":compared.direct.distance_m}))
    run_spatial(scenario)


@POSTGIS
def test_postgis_blocked_usual_route_is_reported_with_its_crisis_and_alternative():
    async def scenario(session):
        await seed_network(session)
        await seed_hazard(session)  # on the short bottom road
        route = await calculate(session)
        assert route.status == "SAFE_ROUTE_FOUND" and route.direct is not None
        assert route.direct.blocked and len(route.direct.blockers) == 1
        assert route.direct.blockers[0].title == "Reported hazard"
        # The usual route is the short bottom road; the safe alternative detours north.
        assert all(lat < 31.501 for lon, lat in route.direct.route.coordinates)
        assert route.direct.distance_m < route.distance_m
        assert any(lat > 31.51 for lon, lat in route.safe_route.coordinates)
    run_spatial(scenario)


@POSTGIS
def test_postgis_clear_usual_route_matches_the_safe_route():
    async def scenario(session):
        await seed_network(session)
        route = await calculate(session)
        assert route.status == "SAFE_ROUTE_FOUND" and route.direct is not None
        assert not route.direct.blocked and route.direct.blockers == []
        assert abs(route.direct.distance_m - route.distance_m) < 1
    run_spatial(scenario)


@POSTGIS
def test_postgis_no_safe_route_still_explains_the_blocked_usual_route():
    async def scenario(session):
        await seed_network(session)
        await seed_hazard(session, 74.3, 31.5)  # covers the origin
        route = await calculate(session)
        assert without_direct(route) == NO_ROUTE
        assert route.direct is not None and route.direct.blocked
    run_spatial(scenario)


@POSTGIS
@pytest.mark.parametrize("category", ["smog", "heatwave"])
def test_postgis_regional_air_hazards_never_close_roads(category):
    async def scenario(session):
        await seed_network(session)
        await seed_hazard(session, category=category)
        route = await calculate(session)
        assert route.status == "SAFE_ROUTE_FOUND" and not route.direct.blocked
        assert all(lat < 31.501 for lon, lat in route.safe_route.coordinates)
    run_spatial(scenario)


@POSTGIS
def test_postgis_verification_sets_lifecycle_and_resolving_reopens_the_road():
    async def scenario(session):
        await seed_network(session)
        pending = await seed_hazard(session, status="pending", category="fire")
        voter = (await session.execute(text("INSERT INTO auth.users(email,email_confirmed_at) VALUES('v@x',now()) RETURNING id"))).scalar_one()
        await session.execute(text("SELECT public.moderate_incident_with_radius(CAST(:id AS uuid),CAST(:voter AS uuid),'upvote',120)"),
                              {"id": pending, "voter": str(voter)})
        radius, hours, payload_radius = (await session.execute(text(
            "SELECT hazard_radius_m, extract(epoch FROM expires_at-now())/3600, payload->>'hazardRadiusM' "
            "FROM public.incidents WHERE id=CAST(:id AS uuid)"), {"id": pending})).one()
        assert radius == 120 and 11.9 < hours <= 12 and payload_radius == "120"
        assert (await session.execute(text("SELECT count(*) FROM public.alert_outbox"))).scalar_one() == 1
        route = await calculate(session)
        assert route.direct.blocked
        await session.execute(text("RESET ROLE"))
        await session.execute(text("UPDATE public.incidents SET resolved_at=now() WHERE id=CAST(:id AS uuid)"), {"id": pending})
        route = await calculate(session)
        assert not route.direct.blocked and all(lat < 31.501 for lon, lat in route.safe_route.coordinates)
    run_spatial(scenario)
