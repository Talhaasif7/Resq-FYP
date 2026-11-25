-- Server-owned official ingestion inbox, atomic publication and review audit.
ALTER TABLE public.incidents ALTER COLUMN reporter_id DROP NOT NULL;
ALTER TABLE public.incidents ADD CONSTRAINT incidents_reporter_or_official CHECK
 (reporter_id IS NOT NULL OR COALESCE(verified AND payload->>'source'='official',false));
CREATE TABLE public.official_events (
 id uuid PRIMARY KEY,payload jsonb NOT NULL CHECK(payload->>'id'=id::text),
 updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX official_events_pending_idx ON public.official_events((payload->>'status'),updated_at);
CREATE TABLE public.official_feed_audit (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,event_id uuid NOT NULL REFERENCES public.official_events(id),
 payload jsonb NOT NULL,created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE public.official_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.official_feed_audit ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.official_events,public.official_feed_audit FROM PUBLIC,anon,authenticated,resq_router;
GRANT SELECT,INSERT,UPDATE ON public.official_events TO service_role;
GRANT SELECT,INSERT ON public.official_feed_audit TO service_role;
GRANT USAGE,SELECT ON SEQUENCE public.official_feed_audit_id_seq TO service_role;

CREATE FUNCTION public.publish_official_incident(p_record jsonb,p_incident jsonb) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,extensions AS $$
BEGIN
 IF (p_record->>'is_mock')::boolean OR p_record->>'status'<>'PUBLISHED'
    OR p_incident->>'source'<>'official' OR NOT (p_incident->>'verified')::boolean
    OR p_incident->>'id'<>p_record->>'id' THEN
   RAISE EXCEPTION 'Invalid official publication' USING ERRCODE='22023';
 END IF;
 INSERT INTO public.incidents(id,reporter_id,payload,verified,latitude,longitude,created_at,expires_at)
 VALUES((p_incident->>'id')::uuid,NULL,p_incident,true,(p_incident->>'latitude')::float8,
   (p_incident->>'longitude')::float8,(p_incident->>'createdAt')::timestamptz,
   (p_record->'candidate'->>'expires_at')::timestamptz)
 ON CONFLICT(id) DO UPDATE SET payload=excluded.payload,verified=true,latitude=excluded.latitude,
 longitude=excluded.longitude,created_at=excluded.created_at,expires_at=excluded.expires_at,resolved_at=NULL
 WHERE incidents.payload->>'source'='official';
 IF NOT FOUND THEN RAISE EXCEPTION 'Incident identity conflict'; END IF;
END $$;

CREATE FUNCTION public.ingest_official_event(p_record jsonb,p_incident jsonb) RETURNS jsonb
LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,extensions AS $$
DECLARE previous jsonb;
BEGIN
 -- Low-volume official ingestion is serialized across workers/sources, including deduplication.
 PERFORM pg_advisory_xact_lock(hashtextextended('resq_official_ingestion',0));
 SELECT payload INTO previous FROM public.official_events WHERE id=(p_record->>'id')::uuid FOR UPDATE;
 IF previous IS NOT NULL THEN
   IF previous->>'fingerprint'=p_record->>'fingerprint' THEN RETURN previous; END IF;
   p_record:=p_record||jsonb_build_object('revision',(previous->>'revision')::int+1,
     'status','PENDING_ADMIN_REVIEW','reasons',(p_record->'reasons')||'"Source event changed; review the revised advisory"'::jsonb);
 END IF;
 IF p_incident IS NOT NULL AND p_record->>'status'='PUBLISHED' AND EXISTS(
   SELECT 1 FROM public.incidents WHERE id<>(p_record->>'id')::uuid
   AND payload->>'category'=p_incident->>'category'
   AND abs(latitude-(p_incident->>'latitude')::float8)<0.01
   AND abs(longitude-(p_incident->>'longitude')::float8)<0.01
   AND abs(extract(epoch FROM(created_at-(p_incident->>'createdAt')::timestamptz)))<3600
   AND (lower(payload->>'title')=lower(p_incident->>'title') OR lower(payload->>'description')=lower(p_incident->>'description'))
 ) THEN
   p_record:=p_record||jsonb_build_object('status','PENDING_ADMIN_REVIEW',
     'reasons',(p_record->'reasons')||'"Possible duplicate of an existing incident"'::jsonb);
 END IF;
 INSERT INTO public.official_events(id,payload) VALUES((p_record->>'id')::uuid,p_record)
 ON CONFLICT(id) DO UPDATE SET payload=excluded.payload,updated_at=now();
 IF p_record->>'status'='PUBLISHED' THEN PERFORM public.publish_official_incident(p_record,p_incident); END IF;
 INSERT INTO public.official_feed_audit(event_id,payload) VALUES((p_record->>'id')::uuid,p_record);
 RETURN p_record;
END $$;

CREATE FUNCTION public.review_official_event(p_record jsonb,p_incident jsonb,p_revision int) RETURNS jsonb
LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,extensions AS $$
DECLARE previous jsonb;
BEGIN
 PERFORM pg_advisory_xact_lock(hashtextextended('resq_official_ingestion',0));
 SELECT payload INTO previous FROM public.official_events WHERE id=(p_record->>'id')::uuid FOR UPDATE;
 IF previous IS NULL OR previous->>'status'<>'PENDING_ADMIN_REVIEW'
   OR (previous->>'revision')::int<>p_revision THEN RETURN NULL; END IF;
 IF (previous->>'is_mock')::boolean AND p_incident IS NOT NULL THEN
   RAISE EXCEPTION 'Mock publication prohibited' USING ERRCODE='22023';
 END IF;
 IF p_incident IS NOT NULL THEN PERFORM public.publish_official_incident(p_record,p_incident); END IF;
 UPDATE public.official_events SET payload=p_record,updated_at=now() WHERE id=(p_record->>'id')::uuid;
 INSERT INTO public.official_feed_audit(event_id,payload) VALUES((p_record->>'id')::uuid,p_record);
 RETURN p_record;
END $$;

REVOKE ALL ON FUNCTION public.publish_official_incident(jsonb,jsonb),public.ingest_official_event(jsonb,jsonb),
 public.review_official_event(jsonb,jsonb,int) FROM PUBLIC,anon,authenticated,resq_router;
GRANT EXECUTE ON FUNCTION public.publish_official_incident(jsonb,jsonb),public.ingest_official_event(jsonb,jsonb),
 public.review_official_event(jsonb,jsonb,int) TO service_role;

-- Ordinary community votes cannot alter an official incident.
CREATE FUNCTION public.protect_official_moderation() RETURNS trigger LANGUAGE plpgsql
SET search_path=public AS $$ BEGIN
 IF EXISTS(SELECT 1 FROM public.incidents WHERE id=NEW.report_id AND payload->>'source'='official') THEN
   RAISE EXCEPTION 'Official alerts require administrator review' USING ERRCODE='22023';
 END IF;
 RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION public.protect_official_moderation() FROM PUBLIC,anon,authenticated,resq_router;
CREATE TRIGGER protect_official_review BEFORE INSERT ON public.incident_reviews
FOR EACH ROW EXECUTE FUNCTION public.protect_official_moderation();
