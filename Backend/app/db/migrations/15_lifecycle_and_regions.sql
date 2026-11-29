-- Phase 1 follow-up: crisis lifecycle, categories, hazard size, regional alerts, trust statistics.

-- 1. Lifecycle: who resolved a crisis and why.
ALTER TABLE public.incidents
    ADD COLUMN IF NOT EXISTS resolved_by uuid REFERENCES auth.users(id),
    ADD COLUMN IF NOT EXISTS resolution_note text CHECK (resolution_note IS NULL OR length(resolution_note) <= 300);

CREATE OR REPLACE FUNCTION public.resq_active_hours(category text) RETURNS integer
LANGUAGE sql IMMUTABLE AS $$ SELECT CASE category WHEN 'floods' THEN 48 WHEN 'earthquakes' THEN 72 WHEN 'landslide' THEN 48 WHEN 'smog' THEN 72 WHEN 'heatwave' THEN 72 WHEN 'other' THEN 24 ELSE 12 END $$;
CREATE OR REPLACE FUNCTION public.resq_default_radius(category text) RETURNS integer
LANGUAGE sql IMMUTABLE AS $$ SELECT CASE category WHEN 'floods' THEN 500 WHEN 'earthquakes' THEN 1000 WHEN 'fire' THEN 200 WHEN 'roadblock' THEN 150 WHEN 'smog' THEN 50 WHEN 'heatwave' THEN 50 ELSE 300 END $$;

-- When a community report becomes verified, the same UPDATE sets how long it is
-- active and its routing radius (reviewer's choice via resq.hazard_radius_m, else
-- the category default). Doing it in one statement keeps the alert outbox to a
-- single event for the published payload.
CREATE OR REPLACE FUNCTION public.incident_lifecycle_defaults() RETURNS trigger
LANGUAGE plpgsql SET search_path=public AS $$
DECLARE radius integer;
BEGIN
    IF NEW.verified AND NOT COALESCE(OLD.verified, false)
       AND COALESCE(NEW.payload->>'source', 'community') = 'community' THEN
        radius := COALESCE(NULLIF(current_setting('resq.hazard_radius_m', true), '')::integer,
                           public.resq_default_radius(NEW.payload->>'category'));
        radius := LEAST(10000, GREATEST(50, radius));
        NEW.hazard_radius_m := radius;
        NEW.expires_at := COALESCE(NEW.expires_at,
            now() + make_interval(hours => public.resq_active_hours(NEW.payload->>'category')));
        NEW.payload := NEW.payload || jsonb_build_object('hazardRadiusM', radius, 'expiresAt', to_jsonb(NEW.expires_at));
    END IF;
    RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION public.incident_lifecycle_defaults() FROM PUBLIC, anon, authenticated;
DROP TRIGGER IF EXISTS incident_lifecycle_defaults ON public.incidents;
CREATE TRIGGER incident_lifecycle_defaults BEFORE UPDATE ON public.incidents
FOR EACH ROW EXECUTE FUNCTION public.incident_lifecycle_defaults();

-- Verified community crises created before this migration had no end: give each
-- its category period from creation, so stale ones stop blocking routes.
UPDATE public.incidents SET expires_at = created_at + make_interval(hours => public.resq_active_hours(payload->>'category'))
WHERE verified AND expires_at IS NULL AND resolved_at IS NULL
  AND COALESCE(payload->>'source', 'community') = 'community';

-- 6. Reviewer-chosen hazard radius, set in the verifying transaction.
CREATE OR REPLACE FUNCTION public.moderate_incident_with_radius(p_report_id uuid, p_voter_id uuid, p_action text,
                                                                p_radius_m integer)
RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path=public, extensions AS $$
BEGIN
    IF p_radius_m IS NOT NULL AND p_radius_m NOT BETWEEN 50 AND 10000 THEN
        RAISE EXCEPTION 'Invalid hazard radius' USING ERRCODE = '22023';
    END IF;
    PERFORM set_config('resq.hazard_radius_m', COALESCE(p_radius_m::text, ''), true);
    RETURN public.moderate_incident(p_report_id, p_voter_id, p_action);
END $$;
REVOKE ALL ON FUNCTION public.moderate_incident_with_radius(uuid, uuid, text, integer) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.moderate_incident_with_radius(uuid, uuid, text, integer) TO service_role;

-- 2. Smog and heatwave are regional air/temperature hazards: alerts, not road closures.
CREATE OR REPLACE FUNCTION public.resq_route(
    origin_lon double precision,origin_lat double precision,
    destination_lon double precision,destination_lat double precision,
    avoid_hazards boolean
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
      AND (i.verified OR upper(i.payload->>'status') IN ('ACTIVE','VERIFIED')) AND COALESCE(i.payload->>'category','') NOT IN ('smog','heatwave')
      AND ST_DWithin(i.position,origin::geography,60200) LIMIT 2049) bounded;
    IF n_hazards>2048 THEN RETURN jsonb_build_object('status','ROUTING_CAPACITY_EXCEEDED'); END IF;
    SELECT COALESCE(ST_Multi(ST_UnaryUnion(ST_Collect(ST_Buffer(i.position,(i.hazard_radius_m+50)*1.005+2,'quad_segs=16')::geometry))),
                    ST_GeomFromText('MULTIPOLYGON EMPTY',4326)) INTO hazards
    FROM public.incidents i
    WHERE i.resolved_at IS NULL AND i.payload->>'source' IS DISTINCT FROM 'demo' AND (i.expires_at IS NULL OR i.expires_at>transaction_timestamp())
      AND (i.verified OR upper(i.payload->>'status') IN ('ACTIVE','VERIFIED')) AND COALESCE(i.payload->>'category','') NOT IN ('smog','heatwave')
      AND ST_DWithin(i.position,origin::geography,60200);
    IF NOT avoid_hazards THEN
        hazards := ST_GeomFromText('MULTIPOLYGON EMPTY',4326);
        no_route := jsonb_build_object('status','NO_ROUTE_FOUND','message','No road connection was found.','route',NULL);
    END IF;

    IF avoid_hazards AND (ST_Intersects(origin,hazards) OR ST_Intersects(destination,hazards)) THEN RETURN no_route; END IF;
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
    IF avoid_hazards AND (ST_Intersects(ST_MakeLine(origin,ST_LineInterpolatePoint(origin_edge.geom,f_origin)),hazards)
       OR ST_Intersects(ST_MakeLine(destination,ST_LineInterpolatePoint(destination_edge.geom,f_destination)),hazards)) THEN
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
    IF avoid_hazards AND ST_Intersects(geometry,hazards) THEN RETURN no_route; END IF;
    -- Independent geography-distance check protects against projection/buffer approximation.
    IF avoid_hazards AND EXISTS(SELECT 1 FROM public.incidents i WHERE i.resolved_at IS NULL AND i.payload->>'source' IS DISTINCT FROM 'demo'
      AND (i.expires_at IS NULL OR i.expires_at>transaction_timestamp())
      AND (i.verified OR upper(i.payload->>'status') IN ('ACTIVE','VERIFIED')) AND COALESCE(i.payload->>'category','') NOT IN ('smog','heatwave')
      AND ST_DWithin(i.position,geometry::geography,i.hazard_radius_m+50)) THEN RETURN no_route; END IF;
    SELECT * INTO version FROM public.routing_versions WHERE singleton;
    IF NOT avoid_hazards THEN
    RETURN jsonb_build_object('status','ROUTE_FOUND','message','Shortest road route; hazards were not avoided.',
      'route',ST_AsGeoJSON(geometry,9)::jsonb,'hazards',ST_AsGeoJSON(hazards,9)::jsonb,'distance_m',length_m,
      'snapped_origin',jsonb_build_array(ST_X(ST_StartPoint(geometry)),ST_Y(ST_StartPoint(geometry))),
      'snapped_destination',jsonb_build_array(ST_X(ST_EndPoint(geometry)),ST_Y(ST_EndPoint(geometry))),
      'checked_at',transaction_timestamp(),'expires_at',transaction_timestamp()+interval '15 seconds',
      'hazard_version',version.hazards,'graph_version',version.graph,'network',region.name,'source',region.source);
    END IF;
    RETURN jsonb_build_object('status','SAFE_ROUTE_FOUND','message','Route avoids currently reported hazard zones.',
      'safe_route',ST_AsGeoJSON(geometry,9)::jsonb,'hazards',ST_AsGeoJSON(hazards,9)::jsonb,'distance_m',length_m,
      'snapped_origin',jsonb_build_array(ST_X(ST_StartPoint(geometry)),ST_Y(ST_StartPoint(geometry))),
      'snapped_destination',jsonb_build_array(ST_X(ST_EndPoint(geometry)),ST_Y(ST_EndPoint(geometry))),
      'checked_at',transaction_timestamp(),'expires_at',transaction_timestamp()+interval '15 seconds',
      'hazard_version',version.hazards,'graph_version',version.graph,'network',region.name,'source',region.source);
END $$;
REVOKE ALL ON FUNCTION public.resq_route(float8,float8,float8,float8,boolean) FROM PUBLIC,anon,authenticated,service_role;
GRANT EXECUTE ON FUNCTION public.resq_route(float8,float8,float8,float8,boolean) TO resq_router;

CREATE OR REPLACE FUNCTION public.resq_route_blockers(route_geojson text)
RETURNS jsonb LANGUAGE sql STABLE SECURITY INVOKER SET search_path=public,extensions AS $$
    WITH route AS (SELECT ST_SetSRID(ST_GeomFromGeoJSON(route_geojson),4326) AS geom)
    SELECT COALESCE(jsonb_agg(blocker ORDER BY along),'[]'::jsonb) FROM (
      SELECT jsonb_build_object(
          'id',i.id,'title',COALESCE(i.payload->>'title','Reported hazard'),
          'title_ur',COALESCE(i.payload->>'titleUr',i.payload->>'title','رپورٹ شدہ خطرہ'),
          'category',i.payload->>'category','severity',i.payload->>'severity',
          'location',i.payload->>'location','location_ur',COALESCE(i.payload->>'locationUr',i.payload->>'location'),
          'radius_m',i.hazard_radius_m,'latitude',i.latitude,'longitude',i.longitude) AS blocker,
        ST_LineLocatePoint(route.geom,i.position::geometry) AS along
      FROM public.incidents i, route
      WHERE i.resolved_at IS NULL AND i.payload->>'source' IS DISTINCT FROM 'demo'
        AND (i.expires_at IS NULL OR i.expires_at>transaction_timestamp())
        AND (i.verified OR upper(i.payload->>'status') IN ('ACTIVE','VERIFIED')) AND COALESCE(i.payload->>'category','') NOT IN ('smog','heatwave')
        AND ST_DWithin(i.position,route.geom::geography,i.hazard_radius_m+50)
      ORDER BY along LIMIT 20) blockers;
$$;
REVOKE ALL ON FUNCTION public.resq_route_blockers(text) FROM PUBLIC,anon,authenticated,service_role;
GRANT EXECUTE ON FUNCTION public.resq_route_blockers(text) TO resq_router;

-- 4. Regional alerts: an optional approximate area per device (rounded by the app).
ALTER TABLE public.notification_devices
    ADD COLUMN IF NOT EXISTS latitude double precision CHECK (latitude IS NULL OR latitude BETWEEN 23 AND 37.5),
    ADD COLUMN IF NOT EXISTS longitude double precision CHECK (longitude IS NULL OR longitude BETWEEN 60 AND 78),
    ADD COLUMN IF NOT EXISTS radius_km integer CHECK (radius_km IS NULL OR radius_km BETWEEN 5 AND 2000);

CREATE OR REPLACE FUNCTION public.register_notification_device_area(p_user uuid, p_token text, p_language text,
    p_latitude double precision, p_longitude double precision, p_radius_km integer) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=public, extensions AS $$
BEGIN
    PERFORM public.register_notification_device(p_user, p_token, p_language);
    UPDATE public.notification_devices SET latitude = p_latitude, longitude = p_longitude, radius_km = p_radius_km
    WHERE token_hash = encode(digest(p_token, 'sha256'), 'hex') AND user_id = p_user;
END $$;
REVOKE ALL ON FUNCTION public.register_notification_device_area(uuid, text, text, double precision, double precision, integer)
    FROM PUBLIC, anon, authenticated, resq_router;
GRANT EXECUTE ON FUNCTION public.register_notification_device_area(uuid, text, text, double precision, double precision, integer)
    TO service_role;

-- 5. Real verification statistics for the AI Trust Panel (community reports only).
CREATE OR REPLACE FUNCTION public.resq_trust_stats(p_days integer) RETURNS jsonb
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=public AS $$
    WITH window_reports AS (
        SELECT i.id, i.created_at, i.payload->>'status' AS status, (i.payload->>'trustScore')::numeric AS score,
               COALESCE((i.payload->>'aiFlagged')::boolean, (i.payload->>'trustScore')::numeric < 40) AS flagged,
               (SELECT min(r.created_at) FROM public.incident_reviews r WHERE r.report_id = i.id) AS reviewed_at
        FROM public.incidents i
        WHERE COALESCE(i.payload->>'source', 'community') = 'community'
          AND i.created_at > now() - make_interval(days => LEAST(GREATEST(p_days, 1), 365))
    ), reviewed AS (SELECT * FROM window_reports WHERE status IN ('verified', 'rejected'))
    SELECT jsonb_build_object(
        'days', LEAST(GREATEST(p_days, 1), 365),
        'submitted', (SELECT count(*) FROM window_reports),
        'verified', (SELECT count(*) FROM reviewed WHERE status = 'verified'),
        'rejected', (SELECT count(*) FROM reviewed WHERE status = 'rejected'),
        'awaiting_review', (SELECT count(*) FROM window_reports WHERE status IN ('pending', 'suspicious')),
        'flagged_by_ai', (SELECT count(*) FROM window_reports WHERE flagged),
        'ai_agreement', (SELECT round(avg(CASE WHEN flagged = (status = 'rejected') THEN 1.0 ELSE 0.0 END), 3) FROM reviewed),
        'average_score_verified', (SELECT round(avg(score), 1) FROM reviewed WHERE status = 'verified'),
        'average_score_rejected', (SELECT round(avg(score), 1) FROM reviewed WHERE status = 'rejected'),
        'median_review_minutes', (SELECT round((percentile_cont(0.5) WITHIN GROUP (ORDER BY
                                    extract(epoch FROM reviewed_at - created_at) / 60))::numeric, 1)
                                  FROM reviewed WHERE reviewed_at IS NOT NULL),
        'active_now', (SELECT count(*) FROM public.incidents i WHERE i.verified AND i.resolved_at IS NULL
                        AND (i.expires_at IS NULL OR i.expires_at > now())
                        AND COALESCE(i.payload->>'source', 'community') <> 'demo'))
$$;
REVOKE ALL ON FUNCTION public.resq_trust_stats(integer) FROM PUBLIC, anon, authenticated, resq_router;
GRANT EXECUTE ON FUNCTION public.resq_trust_stats(integer) TO service_role;
