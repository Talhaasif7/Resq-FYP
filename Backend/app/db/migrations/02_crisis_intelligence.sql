-- Apply after 01_initial_schema.sql to a Supabase PostgreSQL database.
-- PostGIS must be available on the deployment search_path (public or extensions).
CREATE SCHEMA IF NOT EXISTS extensions;
CREATE EXTENSION IF NOT EXISTS postgis WITH SCHEMA extensions;

CREATE TABLE IF NOT EXISTS public.incidents (
    id uuid PRIMARY KEY,
    reporter_id uuid NOT NULL REFERENCES auth.users(id),
    payload jsonb NOT NULL,
    verified boolean NOT NULL DEFAULT false,
    latitude double precision NOT NULL CHECK (latitude BETWEEN 23 AND 37.5),
    longitude double precision NOT NULL CHECK (longitude BETWEEN 60 AND 78),
    position geography(Point, 4326) GENERATED ALWAYS AS
        (ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)::geography) STORED,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (payload->>'id' = id::text),
    CHECK ((payload->>'verified')::boolean = verified)
);
CREATE INDEX IF NOT EXISTS incidents_feed_idx ON public.incidents (verified, created_at DESC);
CREATE INDEX IF NOT EXISTS incidents_position_idx ON public.incidents USING gist(position);

CREATE TABLE IF NOT EXISTS public.incident_reviews (
    report_id uuid REFERENCES public.incidents(id) ON DELETE CASCADE,
    voter_id uuid REFERENCES auth.users(id),
    action text NOT NULL CHECK (action IN ('upvote', 'downvote')),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (report_id, voter_id)
);

CREATE TABLE IF NOT EXISTS public.shelters (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    payload jsonb NOT NULL,
    active boolean NOT NULL DEFAULT true,
    latitude double precision NOT NULL CHECK (latitude BETWEEN 23 AND 37.5),
    longitude double precision NOT NULL CHECK (longitude BETWEEN 60 AND 78),
    position geography(Point, 4326) GENERATED ALWAYS AS
        (ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)::geography) STORED,
    updated_at timestamptz NOT NULL DEFAULT now(),
    CHECK ((payload->>'capacity')::integer > 0),
    CHECK ((payload->>'occupancy')::integer BETWEEN 0 AND (payload->>'capacity')::integer)
);
CREATE INDEX IF NOT EXISTS shelters_position_idx ON public.shelters USING gist(position);

CREATE TABLE IF NOT EXISTS public.sos_signals (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES auth.users(id),
    latitude double precision NOT NULL CHECK (latitude BETWEEN 23 AND 37.5),
    longitude double precision NOT NULL CHECK (longitude BETWEEN 60 AND 78),
    status text NOT NULL DEFAULT 'recorded' CHECK (status = 'recorded'),
    created_at timestamptz NOT NULL DEFAULT now()
);

-- All database writes and reads go through the authenticated FastAPI boundary.
-- Do not expose SOS GPS locations or pending reports through browser credentials.
ALTER TABLE public.incidents ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.incident_reviews ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.shelters ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.sos_signals ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.incidents, public.incident_reviews, public.shelters, public.sos_signals FROM anon, authenticated;
GRANT ALL ON public.incidents, public.incident_reviews, public.shelters, public.sos_signals TO service_role;

CREATE OR REPLACE FUNCTION public.moderate_incident(p_report_id uuid, p_voter_id uuid, p_action text)
RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path = public, extensions AS $$
DECLARE
    incident public.incidents;
    published boolean;
BEGIN
    IF p_action NOT IN ('upvote', 'downvote') THEN
        RAISE EXCEPTION 'Invalid action' USING ERRCODE = '22023';
    END IF;
    SELECT * INTO incident FROM public.incidents WHERE id = p_report_id FOR UPDATE;
    IF NOT FOUND THEN RETURN NULL; END IF;
    IF incident.reporter_id = p_voter_id THEN
        RAISE EXCEPTION 'Self review is not allowed' USING ERRCODE = '22023';
    END IF;
    -- Unique constraint + row lock provide atomic, auditable moderation.
    INSERT INTO public.incident_reviews(report_id, voter_id, action) VALUES (p_report_id, p_voter_id, p_action);
    published := p_action = 'upvote';
    UPDATE public.incidents SET verified = published,
        payload = payload || jsonb_build_object('verified', published, 'status', CASE WHEN published THEN 'verified' ELSE 'rejected' END)
        WHERE id = p_report_id RETURNING * INTO incident;
    RETURN incident.payload;
END;
$$;
REVOKE ALL ON FUNCTION public.moderate_incident(uuid, uuid, text) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.moderate_incident(uuid, uuid, text) TO service_role;

-- Spatial foundation for a future proximity endpoint. Distances are metres.
CREATE OR REPLACE FUNCTION public.nearby_shelters(p_lat double precision, p_lng double precision, p_radius_m integer DEFAULT 25000)
RETURNS TABLE(payload jsonb, distance_m double precision)
LANGUAGE sql STABLE SECURITY INVOKER SET search_path = public, extensions AS $$
    SELECT s.payload, ST_Distance(s.position, ST_SetSRID(ST_MakePoint(p_lng, p_lat),4326)::geography)
    FROM public.shelters s WHERE s.active AND p_radius_m BETWEEN 1 AND 100000
      AND ST_DWithin(s.position, ST_SetSRID(ST_MakePoint(p_lng, p_lat),4326)::geography, p_radius_m)
    ORDER BY s.position <-> ST_SetSRID(ST_MakePoint(p_lng, p_lat),4326)::geography LIMIT 100;
$$;
REVOKE ALL ON FUNCTION public.nearby_shelters(double precision, double precision, integer) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.nearby_shelters(double precision, double precision, integer) TO service_role;
