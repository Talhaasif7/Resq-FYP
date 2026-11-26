# Hazard-aware road routing (FR-08 / FR-09)

ResQ calculates a road-constrained path against a consistent PostGIS snapshot of current hazards. The map renders the returned GeoJSON as a green line, shows hazard polygons, supports GPS/map endpoint selection, and removes expired or failed results. It never invents a straight-line evacuation route when data or calculations are unavailable.

## API

`POST /routing/safe-route` requires a valid, approved ResQ account and returns `Cache-Control: no-store`. Coordinates are sent in the request body and are not persisted as a route history or written to application logs.

```json
{
  "origin": { "latitude": 31.519984, "longitude": 74.350115 },
  "destination": { "latitude": 31.539313, "longitude": 74.320562 }
}
```

Coordinates must be finite and within the platform's Pakistan bounding box. Requested endpoints must differ and be at most 50 km apart geodesically; the resulting road geometry must also be at most 50 km long. Both points must fall inside an imported region and be within 50 m of a navigable road. The response identifies the snapped road positions; the small GPS-to-road projection is checked for hazard crossings too.

Success returns `status: "SAFE_ROUTE_FOUND"`, a GeoJSON `LineString` in `safe_route`, buffered hazards as a `MultiPolygon`, `distance_m`, snapped endpoint coordinates, network/source, hazard/graph versions, and `checked_at` / `expires_at` timestamps. GeoJSON coordinates use **longitude, latitude** order. The map converts these to Leaflet's latitude/longitude order.

When no path is found in the loaded graph, or an endpoint lies inside a hazard buffer:

```json
{
  "status": "NO_SAFE_ROUTE_FOUND",
  "message": "No safe alternative route found. Please stay in place and await updates.",
  "safe_route": null
}
```

This is HTTP 200. Missing coverage, missing database configuration and calculation failures do **not** produce this response: missing coverage/capacity returns 503, unsupported/off-road endpoints return 422, and a spatial deadline returns 504. If a disconnected component reaches the imported coverage boundary, a possible detour beyond the known map is treated as missing data rather than proof of entrapment.

`GET /routing/coverage` is public and returns available area names, bounding boxes, sources and import dates. The dashboard displays these as map-focus buttons.

## Spatial calculation

Migration `04_safe_routing.sql` enables pgRouting alongside PostGIS and creates indexed, private road region/node/edge tables. Original OSM node IDs preserve topology and grade separation: coordinate proximity does not create intersections.

The calculation:

1. Selects unresolved, unexpired incidents whose `verified` flag is true or whose stored status is `ACTIVE` / `VERIFIED`. Pending/rejected submissions do not become routing hazards. Selection is independent of the UI's feed limit and category filters.
2. Uses the incident geography GiST index and `ST_DWithin` to select a conservative superset of every hazard that could intersect a supported path. `ST_Buffer`, `ST_Collect` and `ST_UnaryUnion` create a multi-polygon. The default incident radius is 500 m, plus 50 m clearance and a conservative projection/polygon approximation margin. Clients cannot reduce the radius. Operators may set a bounded incident `hazard_radius_m`, `resolved_at` or `expires_at`.
3. Projects endpoints onto nearby real edges. Temporary graph segments use `ST_LineSubstring` of those roads; no off-road shortcut is introduced.
4. Removes every edge intersecting the hazard union using `ST_Intersects`, then runs directed `pgr_dijkstra` with distance costs and OSM one-way/access restrictions.
5. Reassembles contiguous, correctly oriented road segments. It verifies the whole resulting line against the polygon union and independently checks geography distances against all eligible incident buffers before returning it.

Statement-level triggers increment hazard/graph versions. Each request uses its own SQLAlchemy `AsyncSession`, a repeatable-read read-only transaction, and the `resq_router` database role. This role can read routing inputs but cannot read KYC, account-review or SOS tables, or mutate records. pgRouting's SQL-accepting helpers and the route function are inaccessible to browser database roles. Connections use verified TLS, a bounded pool and lifecycle cleanup. JIT compilation is disabled within routing transactions to avoid first-request compilation consuming the spatial deadline; this does not alter database-wide settings.

Migration 06 excludes `source=demo` exercise alerts from all hazard selection and final intersection/distance checks. The live agency simulator may show sample markers on the public dashboard, but it never creates hazards for real navigation.

The UI refreshes requested routes every 10 seconds and invalidates them on feed updates. A route expires after 15 seconds unless rechecked. An error or refresh removes the green geometry; stale cached routes are never presented as a successful fallback. No notification or location submission is triggered by requesting a route.

## Road data and initial coverage

The first extract covers **Central Lahore**, longitude `74.28–74.36`, latitude `31.49–31.56`. It contains 33,445 accepted OSM nodes and 38,979 road segments after filtering. This is pilot coverage, not nationwide road coverage. The engine supports networks and routes up to the documented limit; more regions need maintained road extracts.

`scripts/import_osm_roads.py` accepts a complete Overpass JSON extract, filters non-driving/private/inaccessible ways, respects reversed one-way and roundabout direction, and imports a named region atomically. A dry run never opens a database connection. Replacing an existing region requires both `--apply` and `--replace`.

```powershell
python Backend/scripts/import_osm_roads.py Backend/data/routing/lahore.osm.json --name "Central Lahore pilot" --bbox 74.28 31.49 74.36 31.56 --dry-run
# After reviewing the extract and target project:
python Backend/scripts/import_osm_roads.py Backend/data/routing/lahore.osm.json --name "Central Lahore pilot" --bbox 74.28 31.49 74.36 31.56 --pooler-host aws-1-ap-northeast-1.pooler.supabase.com --apply
```

Public source extracts stay under ignored `Backend/data/routing/`. Runtime route requests do not call Overpass or transmit user endpoints to an external routing provider. Dataset use follows [OpenStreetMap attribution/licensing](https://www.openstreetmap.org/copyright); the map includes OSM attribution. Overpass is for controlled imports, not per-user routing; see [the public instance policies](https://wiki.openstreetmap.org/wiki/Overpass_API).

## Configuration and deployment

Install `Backend/requirements.txt` for SQLAlchemy asyncio, greenlet and Psycopg 3. Apply migration 04 through the migration runner after migrations 01–03; do not edit already-applied migration files. Configure:

```dotenv
ROUTING_ENABLED=true
ROUTING_DB_POOLER_HOST=aws-1-ap-northeast-1.pooler.supabase.com
ROUTING_STATEMENT_TIMEOUT_MS=1600
```

The existing `DATABASE_URL` supplies the server-only PostgreSQL credential. The pooler override is optional for environments with direct IPv6 access; the value above is the verified session pooler for this project's configured Supabase database. `ROUTING_SSL_ROOT_CERT` defaults to the public Supabase CA bundled under `Backend/config`; certificate-chain and hostname verification remain enabled. No database password or service key belongs in frontend configuration.

Restart the API after changing environment settings. The supplied Windows development command uses Uvicorn reload mode, which selects a Windows selector event loop suitable for Psycopg asyncio. Tests explicitly use a selector loop on Windows. Linux uses the normal supported asyncio loop. Other Windows launchers must supply a selector event loop.

## Validation and limits

`Backend/tests/test_safe_routing.py` contains API tests and opt-in real PostGIS tests for successful detours, exact FR-09 fallback, surrounded origins, one-way roads, interior edge splitting, hazard lifecycle changes, missing coverage and performance. All synthetic database fixtures run inside transactions that roll back; they are never published as real incidents.

```powershell
python -m pytest Backend/tests/test_safe_routing.py -q
$env:RESQ_RUN_POSTGIS_TESTS="1"
$env:ROUTING_DB_POOLER_HOST="aws-1-ap-northeast-1.pooler.supabase.com"
python -m pytest Backend/tests/test_safe_routing.py -k postgis -q -s
```

Use a staging/test database with migration privileges for integration tests. Before rollout, schema staging also ran inside rollback transactions against the currently empty production incident store. The 49.12 km benchmark contained 9,860 road segments and three active hazards; initial measured calculations were approximately **0.55, 0.58 and 0.74 seconds**, including the query round trip. Later transport-inclusive runs hit the application's deadline, while server profiling measured the calculation at **0.080–0.162 seconds**. The NFR-04 test therefore measures database execution, planning and result serialization using PostgreSQL 17's `EXPLAIN (ANALYZE, SERIALIZE TEXT, FORMAT JSON)`, and logs network round trips separately. The final spatial test passed at **0.147, 0.099 and 0.100 seconds**, with query round trips of approximately **0.342, 0.289 and 0.289 seconds**. It also validates the actual returned route and retains the 1,600 ms database statement deadline. See [PostgreSQL's EXPLAIN measurement documentation](https://www.postgresql.org/docs/17/sql-explain.html).

These measurements are not a concurrency/capacity certification or an end-to-end API latency guarantee. The runtime 1.9-second application calculation deadline remains unchanged and fails closed with HTTP 504 when database/transport delays exceed it. Authentication, connection setup, session preparation and pool admission add separate latency. Native local API checks including session preparation/transport took approximately 1.7–3.0 seconds in observed runs. Measure deployed API and database latency together before making an end-to-end SLA claim.

This feature plans paths on loaded roads and checks reported hazard buffers. It does not establish that every physical road is open, discover unreported hazards, provide live traffic/vehicle-clearance data, model OSM turn-restriction relations, or implement turn-by-turn instructions/ETA. Road datasets and incident lifecycle fields need operational maintenance. Follow local controls and official guidance; the interface labels green routes as checked against reports rather than certifying real-world safety.

## Usual route vs safe alternative (FR-09)

Migration 14 adds `public.resq_route(origin_lon, origin_lat, destination_lon, destination_lat, avoid_hazards)`. With `avoid_hazards=true` it is exactly the previous `resq_safe_route` calculation (which is now a wrapper around it); with `false` it returns the ordinary shortest road route (`ROUTE_FOUND`). `public.resq_route_blockers(route_geojson)` returns the active, non-exercise incidents whose hazard area (radius + 50 m, the same rule as the safe-route check) the route passes through, ordered along the route.

`POST /routing/safe-route` now adds a `direct` object to both answers:

```json
"direct": {
  "route": {"type": "LineString", "coordinates": [[74.3, 31.5], [74.32, 31.5]]},
  "distance_m": 1903.4,
  "blocked": true,
  "blockers": [{"id": "…", "title": "Flood water on Ferozepur Road", "title_ur": "…", "category": "floods",
                "severity": "critical", "location": "Ferozepur Road", "location_ur": "…", "radius_m": 500,
                "latitude": 31.5, "longitude": 74.31}]
}
```

`direct` is `null` when the comparison is unavailable (for example before migration 14 is applied, or if it exceeds its own 1.9 s budget); the safe route is unaffected because the comparison runs afterwards in a savepoint. The dashboard draws a blocked usual route as a red dashed line with the blocking crises marked, the safe alternative in green, and states "Your route is blocked due to an active crisis. Alternative route suggested." or "No active crises on your route." Travel times shown are rough estimates at 25 km/h, not live traffic.
