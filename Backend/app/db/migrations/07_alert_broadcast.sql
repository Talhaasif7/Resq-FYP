-- Commit-consistent notification outbox. No old incidents are replayed on deployment.
CREATE TABLE public.alert_outbox (
 event_id text PRIMARY KEY,payload jsonb NOT NULL,created_at timestamptz NOT NULL DEFAULT now(),
 ws_done boolean NOT NULL DEFAULT false,push_done boolean NOT NULL DEFAULT false,
 ws_lease timestamptz NOT NULL DEFAULT '-infinity',push_lease timestamptz NOT NULL DEFAULT '-infinity'
);
CREATE INDEX alert_outbox_ws_idx ON public.alert_outbox(created_at) WHERE NOT ws_done;
CREATE INDEX alert_outbox_push_idx ON public.alert_outbox(created_at) WHERE NOT push_done;
CREATE TABLE public.notification_devices (
 token_hash text PRIMARY KEY,user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
 token text NOT NULL,language text NOT NULL CHECK(language IN('en','ur')),updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX notification_devices_owner_idx ON public.notification_devices(user_id);
ALTER TABLE public.alert_outbox ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.notification_devices ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.alert_outbox,public.notification_devices FROM PUBLIC,anon,authenticated,resq_router;
GRANT SELECT,INSERT,UPDATE ON public.alert_outbox TO service_role;
GRANT SELECT,INSERT,UPDATE,DELETE ON public.notification_devices TO service_role;

CREATE FUNCTION public.enqueue_published_alert() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path=public AS $$
DECLARE key text;
BEGIN
 IF NEW.verified AND (TG_OP='INSERT' OR OLD.payload IS DISTINCT FROM NEW.payload)
    AND NEW.resolved_at IS NULL AND (NEW.expires_at IS NULL OR NEW.expires_at>now()) THEN
   key:=md5(NEW.payload::text);
   INSERT INTO public.alert_outbox(event_id,payload) VALUES(key,jsonb_build_object(
     'type','alert_published','event_id',key,'published_at',clock_timestamp(),'alert',NEW.payload)) ON CONFLICT DO NOTHING;
 END IF;
 RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION public.enqueue_published_alert() FROM PUBLIC,anon,authenticated,service_role,resq_router;
CREATE TRIGGER incident_alert_outbox AFTER INSERT OR UPDATE ON public.incidents
FOR EACH ROW EXECUTE FUNCTION public.enqueue_published_alert();

CREATE FUNCTION public.claim_alert_events(p_channel text) RETURNS SETOF jsonb
LANGUAGE plpgsql SECURITY INVOKER SET search_path=public AS $$ BEGIN
 IF p_channel='ws' THEN
   RETURN QUERY WITH selected AS (SELECT event_id FROM public.alert_outbox WHERE NOT ws_done AND ws_lease<now()
     AND created_at>now()-interval '5 minutes' ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 20)
   UPDATE public.alert_outbox o SET ws_lease=now()+interval '30 seconds' FROM selected s WHERE s.event_id=o.event_id RETURNING o.payload;
 ELSIF p_channel='push' THEN
   RETURN QUERY WITH selected AS (SELECT event_id FROM public.alert_outbox WHERE NOT push_done AND push_lease<now()
     AND created_at>now()-interval '5 minutes' ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 20)
   UPDATE public.alert_outbox o SET push_lease=now()+interval '30 seconds' FROM selected s WHERE s.event_id=o.event_id RETURNING o.payload;
 ELSE RAISE EXCEPTION 'Invalid delivery channel' USING ERRCODE='22023'; END IF;
END $$;
CREATE FUNCTION public.ack_alert_events(p_channel text,p_ids text[]) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=public AS $$ BEGIN
 IF cardinality(p_ids)>20 THEN RAISE EXCEPTION 'Invalid batch'; END IF;
 IF p_channel='ws' THEN UPDATE public.alert_outbox SET ws_done=true WHERE event_id=ANY(p_ids);
 ELSIF p_channel='push' THEN UPDATE public.alert_outbox SET push_done=true WHERE event_id=ANY(p_ids);
 ELSE RAISE EXCEPTION 'Invalid delivery channel' USING ERRCODE='22023'; END IF;
END $$;
CREATE FUNCTION public.register_notification_device(p_user uuid,p_token text,p_language text) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=public,extensions AS $$ BEGIN
 IF length(p_token)<20 OR length(p_token)>4096 OR p_language NOT IN('en','ur') THEN RAISE EXCEPTION 'Invalid device'; END IF;
 DELETE FROM public.notification_devices WHERE user_id=p_user AND updated_at<now()-interval '30 days';
 IF (SELECT count(*) FROM public.notification_devices WHERE user_id=p_user)>=10 THEN
   DELETE FROM public.notification_devices WHERE token_hash=(SELECT token_hash FROM public.notification_devices WHERE user_id=p_user ORDER BY updated_at LIMIT 1);
 END IF;
 INSERT INTO public.notification_devices(token_hash,user_id,token,language) VALUES(encode(digest(p_token,'sha256'),'hex'),p_user,p_token,p_language)
 ON CONFLICT(token_hash) DO UPDATE SET user_id=excluded.user_id,language=excluded.language,updated_at=now();
END $$;
REVOKE ALL ON FUNCTION public.claim_alert_events(text),public.ack_alert_events(text,text[]),public.register_notification_device(uuid,text,text)
 FROM PUBLIC,anon,authenticated,resq_router;
GRANT EXECUTE ON FUNCTION public.claim_alert_events(text),public.ack_alert_events(text,text[]),public.register_notification_device(uuid,text,text) TO service_role;
