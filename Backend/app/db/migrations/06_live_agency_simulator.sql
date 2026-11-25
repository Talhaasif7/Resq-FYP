-- Live labelled simulation publication; real navigation excludes exercise hazards.
ALTER TABLE public.incidents DROP CONSTRAINT incidents_reporter_or_official;
ALTER TABLE public.incidents ADD CONSTRAINT incidents_reporter_or_official CHECK
 (reporter_id IS NOT NULL OR COALESCE(verified AND payload->>'source' IN ('official','demo'),false));
CREATE OR REPLACE FUNCTION public.publish_official_incident(p_record jsonb,p_incident jsonb) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,extensions AS $$
BEGIN
 IF p_record->>'status'<>'PUBLISHED' OR NOT (p_incident->>'verified')::boolean
    OR p_incident->>'id'<>p_record->>'id' THEN
   RAISE EXCEPTION 'Invalid feed publication' USING ERRCODE='22023';
 END IF;
 IF COALESCE((p_record->>'is_simulation')::boolean,false) THEN
   IF p_record->>'source_id'<>'resq-simulator' OR NOT (p_record->>'is_mock')::boolean OR p_incident->>'source'<>'demo' THEN
     RAISE EXCEPTION 'Invalid simulation publication' USING ERRCODE='22023';
   END IF;
 ELSE
   IF (p_record->>'is_mock')::boolean OR p_incident->>'source'<>'official' THEN
     RAISE EXCEPTION 'Untrusted official publication' USING ERRCODE='22023';
   END IF;
 END IF;
 INSERT INTO public.incidents(id,reporter_id,payload,verified,latitude,longitude,created_at,expires_at)
 VALUES((p_incident->>'id')::uuid,NULL,p_incident,true,(p_incident->>'latitude')::float8,
   (p_incident->>'longitude')::float8,(p_incident->>'createdAt')::timestamptz,
   (p_record->'candidate'->>'expires_at')::timestamptz)
 ON CONFLICT(id) DO UPDATE SET payload=excluded.payload,verified=true,latitude=excluded.latitude,
 longitude=excluded.longitude,created_at=excluded.created_at,expires_at=excluded.expires_at,resolved_at=NULL
 WHERE incidents.payload->>'source'=excluded.payload->>'source';
 IF NOT FOUND THEN RAISE EXCEPTION 'Incident identity conflict'; END IF;
END $$;

CREATE OR REPLACE FUNCTION public.review_official_event(p_record jsonb,p_incident jsonb,p_revision int) RETURNS jsonb
LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,extensions AS $$
DECLARE previous jsonb;
BEGIN
 PERFORM pg_advisory_xact_lock(hashtextextended('resq_official_ingestion',0));
 SELECT payload INTO previous FROM public.official_events WHERE id=(p_record->>'id')::uuid FOR UPDATE;
 IF previous IS NULL OR previous->>'status'<>'PENDING_ADMIN_REVIEW'
   OR (previous->>'revision')::int<>p_revision THEN RETURN NULL; END IF;
 IF (previous->>'is_mock')::boolean AND NOT COALESCE((previous->>'is_simulation')::boolean,false) AND p_incident IS NOT NULL THEN
   RAISE EXCEPTION 'Mock publication prohibited' USING ERRCODE='22023';
 END IF;
 IF p_incident IS NOT NULL THEN PERFORM public.publish_official_incident(p_record,p_incident); END IF;
 UPDATE public.official_events SET payload=p_record,updated_at=now() WHERE id=(p_record->>'id')::uuid;
 INSERT INTO public.official_feed_audit(event_id,payload) VALUES((p_record->>'id')::uuid,p_record);
 RETURN p_record;
END $$;

CREATE OR REPLACE FUNCTION public.resq_safe_route(
    origin_lon double precision,origin_lat double precision,
    destination_lon double precision,destination_lat double precision
) RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,extensions AS $$
DECLARE
    origin extensions.geometry := ST_SetSRID(ST_MakePoint(origin_lon,origin_lat),4326);
    destination extensions.geometry := ST_SetSRID(ST_MakePoint(destination_lon,destination_lat),4326);
    hazards extensions.geometry;
    region public.routing_regions;
    origin_edge public.routing_edges;
    destination_edge public.routing_edges;
    base public.routing_edges;
    f_origin double precision;
    f_destination double precision;
    origin_node bigint := 9000000000000001;
    destination_node bigint := 9000000000000002;
    cuts double precision[];
    vertices bigint[];
    virtuals jsonb := '[]'::jsonb;
    piece_id bigint := 9000000000000010;
    piece extensions.geometry;
    segment_source bigint;
    segments extensions.geometry[] := ARRAY[]::extensions.geometry[];
    graph_sql text;
    step record;
    cut integer;
    n_edges integer;
    n_hazards integer;
    length_m double precision;
    geometry extensions.geometry;
    version public.routing_versions;
    no_route jsonb := jsonb_build_object('status','NO_SAFE_ROUTE_FOUND',
      'message','No safe alternative route found. Please stay in place and await updates.','safe_route',NULL);
BEGIN
    IF NOT (origin_lat BETWEEN 23 AND 37.5 AND destination_lat BETWEEN 23 AND 37.5
        AND origin_lon BETWEEN 60 AND 78 AND destination_lon BETWEEN 60 AND 78)
        OR ST_Distance(origin::geography,destination::geography) > 50000
        OR ST_Distance(origin::geography,destination::geography) < 1 THEN
        RAISE EXCEPTION 'Unsupported route endpoints' USING ERRCODE='22023';
    END IF;

    -- An index-assisted superset of every hazard that could touch a <=50km path.
    -- Buffers include the documented 500m default, 50m clearance and a conservative
    -- polygon/projection approximation margin. No client can reduce these radii.
    SELECT count(*) INTO n_hazards FROM (SELECT 1 FROM public.incidents i
      WHERE i.resolved_at IS NULL AND i.payload->>'source' IS DISTINCT FROM 'demo' AND (i.expires_at IS NULL OR i.expires_at>transaction_timestamp())
      AND (i.verified OR upper(i.payload->>'status') IN ('ACTIVE','VERIFIED'))
      AND ST_DWithin(i.position,origin::geography,60200) LIMIT 2049) bounded;
    IF n_hazards>2048 THEN RETURN jsonb_build_object('status','ROUTING_CAPACITY_EXCEEDED'); END IF;
    SELECT COALESCE(ST_Multi(ST_UnaryUnion(ST_Collect(ST_Buffer(i.position,(i.hazard_radius_m+50)*1.005+2,'quad_segs=16')::geometry))),
                    ST_GeomFromText('MULTIPOLYGON EMPTY',4326)) INTO hazards
    FROM public.incidents i
    WHERE i.resolved_at IS NULL AND i.payload->>'source' IS DISTINCT FROM 'demo' AND (i.expires_at IS NULL OR i.expires_at>transaction_timestamp())
      AND (i.verified OR upper(i.payload->>'status') IN ('ACTIVE','VERIFIED'))
      AND ST_DWithin(i.position,origin::geography,60200);

    IF ST_Intersects(origin,hazards) OR ST_Intersects(destination,hazards) THEN RETURN no_route; END IF;
    SELECT * INTO region FROM public.routing_regions r WHERE r.active
      AND ST_Covers(r.coverage,origin) AND ST_Covers(r.coverage,destination)
      ORDER BY r.imported_at DESC LIMIT 1;
    IF NOT FOUND THEN
        RETURN jsonb_build_object('status','ROAD_NETWORK_UNAVAILABLE');
    END IF;
    SELECT * INTO origin_edge FROM public.routing_edges e WHERE e.region_id=region.id AND e.enabled
      AND ST_DWithin(e.position,origin::geography,50) ORDER BY e.position <-> origin::geography LIMIT 1;
    IF NOT FOUND THEN RETURN jsonb_build_object('status','ENDPOINT_NOT_ON_ROAD'); END IF;
    SELECT * INTO destination_edge FROM public.routing_edges e WHERE e.region_id=region.id AND e.enabled
      AND ST_DWithin(e.position,destination::geography,50) ORDER BY e.position <-> destination::geography LIMIT 1;
    IF NOT FOUND THEN RETURN jsonb_build_object('status','ENDPOINT_NOT_ON_ROAD'); END IF;

    f_origin := ST_LineLocatePoint(origin_edge.geom,origin);
    f_destination := ST_LineLocatePoint(destination_edge.geom,destination);
    IF ST_Intersects(ST_MakeLine(origin,ST_LineInterpolatePoint(origin_edge.geom,f_origin)),hazards)
       OR ST_Intersects(ST_MakeLine(destination,ST_LineInterpolatePoint(destination_edge.geom,f_destination)),hazards) THEN
        RETURN no_route;
    END IF;
    IF f_origin<1e-10 THEN origin_node:=origin_edge.source; f_origin:=0;
    ELSIF f_origin>1-1e-10 THEN origin_node:=origin_edge.target; f_origin:=1; END IF;
    IF f_destination<1e-10 THEN destination_node:=destination_edge.source; f_destination:=0;
    ELSIF f_destination>1-1e-10 THEN destination_node:=destination_edge.target; f_destination:=1; END IF;
    IF origin_node=destination_node OR (origin_edge.id=destination_edge.id AND abs(f_origin-f_destination)<1e-10) THEN
        RETURN jsonb_build_object('status','IDENTICAL_ROAD_ENDPOINTS');
    END IF;

    -- Split the real start/end edges at the projected GPS positions. All virtual
    -- segments are substrings of existing roads; none is an invented cross-country link.
    FOR base IN SELECT * FROM public.routing_edges WHERE id IN(origin_edge.id,destination_edge.id) LOOP
        IF origin_edge.id=destination_edge.id THEN
            IF f_origin<=f_destination THEN
                cuts:=ARRAY[0,f_origin,f_destination,1];
                vertices:=ARRAY[base.source,origin_node,destination_node,base.target];
            ELSE
                cuts:=ARRAY[0,f_destination,f_origin,1];
                vertices:=ARRAY[base.source,destination_node,origin_node,base.target];
            END IF;
        ELSIF base.id=origin_edge.id THEN
            cuts:=ARRAY[0,f_origin,1]; vertices:=ARRAY[base.source,origin_node,base.target];
        ELSE
            cuts:=ARRAY[0,f_destination,1]; vertices:=ARRAY[base.source,destination_node,base.target];
        END IF;
        FOR cut IN 1..array_length(cuts,1)-1 LOOP
            IF cuts[cut+1]-cuts[cut]<1e-10 THEN CONTINUE; END IF;
            piece:=ST_LineSubstring(base.geom,cuts[cut],cuts[cut+1]);
            piece_id:=piece_id+1;
            virtuals:=virtuals||jsonb_build_array(jsonb_build_object('id',piece_id,'source',vertices[cut],
                'target',vertices[cut+1],'geom',encode(ST_AsEWKB(piece),'hex'),
                'cost',CASE WHEN base.forward_allowed THEN ST_Length(piece::geography) ELSE -1 END,
                'reverse_cost',CASE WHEN base.reverse_allowed THEN ST_Length(piece::geography) ELSE -1 END));
        END LOOP;
    END LOOP;

    SELECT count(*) INTO n_edges FROM (SELECT 1 FROM public.routing_edges e WHERE e.region_id=region.id AND e.enabled
        AND ST_DWithin(e.position,origin::geography,50050) LIMIT 250001) bounded;
    IF n_edges>250000 THEN RETURN jsonb_build_object('status','ROUTING_CAPACITY_EXCEEDED'); END IF;
    graph_sql:=format($graph$
      WITH candidates AS (
        SELECT e.id,e.source,e.target,
          CASE WHEN e.forward_allowed THEN e.length_m ELSE -1 END AS cost,
          CASE WHEN e.reverse_allowed THEN e.length_m ELSE -1 END AS reverse_cost,e.geom
        FROM public.routing_edges e WHERE e.region_id=%L::uuid AND e.enabled
          AND e.id NOT IN(%s,%s) AND ST_DWithin(e.position,ST_GeomFromEWKB(decode(%L,'hex'))::geography,50050)
        UNION ALL
        SELECT v.id,v.source,v.target,v.cost,v.reverse_cost,ST_GeomFromEWKB(decode(v.geom,'hex'))
        FROM jsonb_to_recordset(%L::jsonb) AS v(id bigint,source bigint,target bigint,cost float8,reverse_cost float8,geom text)
      )
      SELECT id,source,target,cost,reverse_cost FROM candidates
      WHERE NOT ST_Intersects(geom,ST_GeomFromEWKB(decode(%L,'hex')))
    $graph$,region.id,origin_edge.id,destination_edge.id,encode(ST_AsEWKB(origin),'hex'),virtuals::text,
      encode(ST_AsEWKB(hazards),'hex'));

    FOR step IN SELECT * FROM extensions.pgr_dijkstra(graph_sql,origin_node,destination_node,true) ORDER BY seq LOOP
        IF step.edge=-1 THEN CONTINUE; END IF;
        IF step.edge>9000000000000000 THEN
            SELECT ST_GeomFromEWKB(decode(v->>'geom','hex')),(v->>'source')::bigint INTO piece,segment_source
              FROM jsonb_array_elements(virtuals) v WHERE (v->>'id')::bigint=step.edge;
        ELSE
            SELECT e.geom,e.source INTO piece,segment_source FROM public.routing_edges e WHERE e.id=step.edge;
        END IF;
        IF step.node<>segment_source THEN piece:=ST_Reverse(piece); END IF;
        IF array_length(segments,1)>0 AND NOT ST_DWithin(ST_EndPoint(segments[array_length(segments,1)])::geography,
                                                       ST_StartPoint(piece)::geography,0.02) THEN
            RAISE EXCEPTION 'Inconsistent road topology' USING ERRCODE='22000';
        END IF;
        segments:=array_append(segments,piece);
    END LOOP;
    IF COALESCE(array_length(segments,1),0)=0 THEN
        -- A reachable coverage boundary means a detour may exist beyond the
        -- imported map. Missing data must not be presented as proof of entrapment.
        IF EXISTS(SELECT 1 FROM extensions.pgr_drivingDistance(graph_sql,origin_node,50000,true) reachable
          JOIN public.routing_nodes n ON n.region_id=region.id AND n.id=reachable.node
          WHERE NOT ST_Covers(region.coverage,n.geom)
             OR ST_DWithin(n.geom::geography,ST_Boundary(region.coverage)::geography,100)) THEN
            RETURN jsonb_build_object('status','ROAD_NETWORK_UNAVAILABLE');
        END IF;
        RETURN no_route;
    END IF;
    geometry:=ST_MakeLine(segments);
    length_m:=ST_Length(geometry::geography);
    IF length_m>50000 THEN RETURN jsonb_build_object('status','ROUTE_TOO_LONG'); END IF;
    IF ST_Intersects(geometry,hazards) THEN RETURN no_route; END IF;
    -- Independent geography-distance check protects against projection/buffer approximation.
    IF EXISTS(SELECT 1 FROM public.incidents i WHERE i.resolved_at IS NULL AND i.payload->>'source' IS DISTINCT FROM 'demo'
      AND (i.expires_at IS NULL OR i.expires_at>transaction_timestamp())
      AND (i.verified OR upper(i.payload->>'status') IN ('ACTIVE','VERIFIED'))
      AND ST_DWithin(i.position,geometry::geography,i.hazard_radius_m+50)) THEN RETURN no_route; END IF;
    SELECT * INTO version FROM public.routing_versions WHERE singleton;
    RETURN jsonb_build_object('status','SAFE_ROUTE_FOUND','message','Route avoids currently reported hazard zones.',
      'safe_route',ST_AsGeoJSON(geometry,9)::jsonb,'hazards',ST_AsGeoJSON(hazards,9)::jsonb,'distance_m',length_m,
      'snapped_origin',jsonb_build_array(ST_X(ST_StartPoint(geometry)),ST_Y(ST_StartPoint(geometry))),
      'snapped_destination',jsonb_build_array(ST_X(ST_EndPoint(geometry)),ST_Y(ST_EndPoint(geometry))),
      'checked_at',transaction_timestamp(),'expires_at',transaction_timestamp()+interval '15 seconds',
      'hazard_version',version.hazards,'graph_version',version.graph,'network',region.name,'source',region.source);
END $$;

CREATE OR REPLACE FUNCTION public.protect_official_moderation() RETURNS trigger LANGUAGE plpgsql
SET search_path=public AS $$ BEGIN
 IF EXISTS(SELECT 1 FROM public.incidents WHERE id=NEW.report_id AND payload->>'source' IN ('official','demo')) THEN
   RAISE EXCEPTION 'Agency and simulation alerts require administrator review' USING ERRCODE='22023';
 END IF;
 RETURN NEW;
END $$;
