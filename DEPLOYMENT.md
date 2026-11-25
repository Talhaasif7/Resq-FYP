# ResQ deployment

ResQ is a Vite/React frontend behind NGINX, a single FastAPI worker, Redis for shared write limits, and a PostGIS/pgRouting container for spatial staging. **The current account and incident store is Supabase Auth + REST + its PostGIS database.** The bundled PostGIS container is isolated and does not replace Supabase or automatically receive incidents and road data. Configure `DATABASE_URL` for the same Supabase project as `SUPABASE_URL` before enabling live routing or expecting `/healthz` to pass.

## Run the stack locally

Install Docker Desktop with the Linux engine and start it. From the repository root in PowerShell:

```powershell
Copy-Item Backend/.env.example Backend/.env
New-Item -ItemType Directory -Force deploy/secrets | Out-Null
[IO.File]::WriteAllText((Join-Path (Get-Location) 'deploy/secrets/postgres_password'), [Convert]::ToBase64String([Security.Cryptography.RandomNumberGenerator]::GetBytes(32)))
docker compose config --quiet
docker compose up --build -d
docker compose ps
Invoke-WebRequest http://127.0.0.1:8080/ -UseBasicParsing
```

If `Backend/.env` already exists, edit it; do not overwrite it with the first command. The Compose frontend binds to `127.0.0.1:8080` by default. It serves the React app and forwards API/WebSocket paths to FastAPI. `docker compose logs --tail=100 backend frontend` shows startup errors. `docker compose down` stops containers; volumes persist. Do not use `docker compose down -v` unless you intend to remove the local spatial and Redis data.

The default `.env.example` starts in development mode with local SQLite reports, an automatic **clearly labeled simulation** feed, and routing disabled. This exercises the UI and backend but `/healthz` intentionally returns HTTP 503 for missing external spatial database access. The container liveness probe uses `/`; `/healthz` is the dependency readiness probe.

## Production configuration

1. Provision a TLS domain and an HTTPS ingress/load balancer. Set `RESQ_HTTP_BIND` to the private ingress-facing address and port (for example, `127.0.0.1:8080` for a host TLS proxy). Terminate HTTPS before NGINX; do not publish the internal backend, Redis, or PostGIS ports. Configure the ingress to forward WebSocket Upgrade, Connection, Host, and client IP headers and limit requests at the edge. Set `RESQ_TRUSTED_PROXY_CIDR` to the ingress's exact private IP/CIDR **as seen by the frontend container**. NGINX trusts client IP headers only from that CIDR and then overwrites `X-Forwarded-For` with the resolved client address for FastAPI. If this CIDR is left at the default `127.0.0.1/32`, proxied clients share the ingress IP quota. FastAPI trusts forwarded headers because its container port is reachable only on the private Compose network; restrict this trust if exposing it in another topology.
2. Put server-only values in ignored `Backend/.env`. Set `ENVIRONMENT=production`, `REPORT_STORE=supabase`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `DATABASE_URL`, `ROUTING_ENABLED=true`, `FRONTEND_URL=https://your-domain.example`, `CORS_ORIGINS=["https://your-domain.example"]`, and `ALLOWED_HOSTS=["your-domain.example","localhost","127.0.0.1"]`. Compose supplies the private `REDIS_URL`; outside Compose set a Redis URL explicitly. The bundled Supabase CA is used for verified PostgreSQL TLS. Keep service role, database password, and the VAPID private key (`WEBPUSH_VAPID_PRIVATE_KEY`) out of the frontend and repository.
3. Apply and audit Supabase migrations with `python Backend/scripts/migrate_supabase.py` and then `python Backend/scripts/migrate_supabase.py --apply` from a trusted operator machine after installing `Backend/requirements-admin.txt`. The runner rejects changed applied migrations. Import and maintain an OSM road graph in that **same** Supabase/PostGIS database per [safe routing documentation](docs/SAFE_ROUTING.md). The local Compose PostGIS service is for separate spatial staging, not a route source for live incidents.
4. Configure Supabase Google provider and allowed redirect URLs for the production domain per [Google auth setup](docs/GOOGLE_AUTH_SETUP.md). Provision the first admin by operator-managed user UUID via `ACCOUNT_ADMIN_USER_IDS`; sign-up does not grant admin rights. Configure genuine NDMA/PDMA URLs when available. Without them, the built-in feed remains a simulation and its map entries stay labeled as such.
5. Run `docker compose up --build -d`, then `Invoke-WebRequest https://your-domain.example/healthz`. Readiness is HTTP 200 only when the configured Supabase PostgreSQL connection, PostGIS extension, Redis, and live alert dispatcher respond. A sanitized HTTP 503 identifies which dependency is unavailable. Check `docker compose logs --tail=100 backend frontend` and `docker compose ps` before routing public traffic.

The single FastAPI worker is intentional: WebSocket subscribers and chat room broadcasts are currently process-local. Redis makes rate limits shared and fail-closed for writes, but it does not yet fan out events among multiple API workers/replicas. Keep one worker/replica until a Redis Pub/Sub or equivalent cross-process broadcast is implemented. Redis and PostGIS are reachable only through the Compose network; the PostGIS password is mounted from ignored `deploy/secrets/postgres_password` using a Compose secret. Back up the spatial and Redis volumes if you use them for persistent staging data.

Incident submissions are capped at five per minute per observed client IP. Chat messages are capped at ten per minute per account and per IP, in addition to the existing two-second spam spacing. Redis Lua increments and sets expiry atomically; failed Redis calls reject writes with HTTP 503. Chat WebSockets require an approved account's token in the first auth frame; public alert sockets remain public and enforce allowed browser Origins. NGINX precompressed `.br` and `.gz` assets reduce transfer size; React routes fall back to `index.html`, and the language bootstrap sets Urdu RTL before the app renders.

## Validation

```powershell
python -m pytest Backend/tests -q
Set-Location Frontend
npm ci
npm run test
npm run lint
npm run build
Set-Location ..
docker compose config --quiet
docker compose build
```

Run the full build against a started Docker Linux engine. The optional real PostGIS routing tests require explicit staging credentials; see [safe routing validation](docs/SAFE_ROUTING.md). Docker [Compose health dependencies](https://docs.docker.com/compose/how-tos/startup-order/), [multi-stage builds](https://docs.docker.com/build/building/multi-stage/), and [Compose secrets](https://docs.docker.com/compose/how-tos/use-secrets/) are used by this stack. Redis quota updates follow the [atomic Lua rate limiter pattern](https://redis.io/docs/latest/develop/use-cases/rate-limiter/redis-py/).
