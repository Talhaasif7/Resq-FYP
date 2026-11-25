# Supabase database CA

`supabase-root-ca.crt` is a public trust anchor, not a credential. It was downloaded over HTTPS from Supabase's certificate download bucket:

https://supabase-downloads.s3-ap-southeast-1.amazonaws.com/prod/ssl/prod-ca-2021.crt

SHA-256 of the PEM file: `700723581420dd1ac98fd7e9ac529f0ef210eadcaf87fc868a3ad7d114c2f3b7`.

Subject: Supabase Root 2021 CA. Expires: 26 April 2031.

The migration runner uses this certificate with `sslmode=verify-full`, including hostname validation. Operators can supply `--ssl-root-cert` or `PGSSLROOTCERT` if Supabase rotates the CA. The runtime API uses HTTPS REST and does not require a PostgreSQL client. See the official [Supabase SSL guide](https://supabase.com/docs/guides/platform/ssl-enforcement).
