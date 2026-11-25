-- Apply after migrations 01 and 02. These tables/RPCs are service-only.
-- The API validates Supabase identity, reviewer authority and the application schema.
CREATE TABLE IF NOT EXISTS public.account_applications (
    user_id uuid PRIMARY KEY REFERENCES auth.users(id),
    payload jsonb NOT NULL,
    status text NOT NULL CHECK (status IN ('pending','approved','rejected')),
    submitted_at timestamptz NOT NULL,
    CHECK (payload->>'user_id' = user_id::text),
    CHECK (payload->>'status' = status)
);
CREATE INDEX IF NOT EXISTS account_pending_idx ON public.account_applications(status, submitted_at);
CREATE TABLE IF NOT EXISTS public.account_documents (
    user_id uuid PRIMARY KEY REFERENCES public.account_applications(user_id),
    payload jsonb NOT NULL
);
CREATE TABLE IF NOT EXISTS public.account_audit (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES auth.users(id),
    actor_id uuid NOT NULL REFERENCES auth.users(id),
    action text NOT NULL CHECK (action IN ('submitted','approved','rejected')),
    revision integer NOT NULL,
    reason text,
    grant_reviewer boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE public.account_applications ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.account_audit ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.account_documents ENABLE ROW LEVEL SECURITY;
-- Supabase default privileges may grant ALL to service_role on new tables.
-- Revoke those defaults before granting the narrower application privileges.
REVOKE ALL ON public.account_applications, public.account_audit, public.account_documents FROM anon, authenticated, service_role;
GRANT SELECT, INSERT, UPDATE ON public.account_applications TO service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.account_documents TO service_role;
GRANT SELECT, INSERT ON public.account_audit TO service_role;
GRANT USAGE, SELECT ON SEQUENCE public.account_audit_id_seq TO service_role;

CREATE OR REPLACE FUNCTION public.submit_account_application(p_user_id uuid, p_email text, p_application jsonb, p_document jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path = public AS $$
DECLARE previous public.account_applications; result jsonb; stamp timestamptz := now();
BEGIN
    -- Serialize first submissions too, when no application row exists yet.
    PERFORM pg_advisory_xact_lock(hashtextextended(p_user_id::text,0));
    SELECT * INTO previous FROM public.account_applications WHERE user_id=p_user_id FOR UPDATE;
    IF FOUND AND previous.status <> 'rejected' THEN RETURN NULL; END IF;
    result := jsonb_build_object('user_id',p_user_id,'email',p_email,'application',p_application,
        'status','pending','revision',coalesce((previous.payload->>'revision')::integer,0)+1,
        'submitted_at',stamp,'reviewed_at',NULL,'reviewed_by',NULL,'decision_reason',NULL,'can_review_accounts',false);
    INSERT INTO public.account_applications VALUES(p_user_id,result,'pending',stamp)
    ON CONFLICT(user_id) DO UPDATE SET payload=excluded.payload,status=excluded.status,submitted_at=excluded.submitted_at;
    DELETE FROM public.account_documents WHERE user_id=p_user_id;
    IF p_document IS NOT NULL THEN
        INSERT INTO public.account_documents VALUES(p_user_id,p_document);
    END IF;
    INSERT INTO public.account_audit(user_id,actor_id,action,revision)
        VALUES(p_user_id,p_user_id,'submitted',(result->>'revision')::integer);
    RETURN result;
END $$;

CREATE OR REPLACE FUNCTION public.review_account_application(p_user_id uuid, p_reviewer_id uuid, p_decision jsonb, p_admin boolean)
RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path = public AS $$
DECLARE application public.account_applications; result jsonb; verdict text := p_decision->>'decision';
    delegated boolean := coalesce((p_decision->>'grant_reviewer')::boolean,false);
BEGIN
    IF p_user_id=p_reviewer_id OR verdict NOT IN ('approved','rejected')
        OR length(trim(p_decision->>'reason')) NOT BETWEEN 10 AND 1000
        OR (delegated AND verdict <> 'approved') THEN RETURN NULL; END IF;
    SELECT * INTO application FROM public.account_applications WHERE user_id=p_user_id FOR UPDATE;
    IF NOT FOUND OR application.status <> 'pending'
        OR (application.payload->>'revision')::integer <> (p_decision->>'revision')::integer
        OR (NOT p_admin AND (application.payload->'application'->>'role'='volunteer' OR delegated)) THEN RETURN NULL; END IF;
    result := application.payload || jsonb_build_object('status',verdict,'reviewed_by',p_reviewer_id,
        'reviewed_at',now(),'decision_reason',p_decision->>'reason','can_review_accounts',delegated);
    UPDATE public.account_applications SET payload=result,status=verdict WHERE user_id=p_user_id;
    INSERT INTO public.account_audit(user_id,actor_id,action,revision,reason,grant_reviewer)
        VALUES(p_user_id,p_reviewer_id,verdict,(p_decision->>'revision')::integer,p_decision->>'reason',delegated);
    RETURN result;
END $$;
REVOKE ALL ON FUNCTION public.submit_account_application(uuid,text,jsonb,jsonb) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.review_account_application(uuid,uuid,jsonb,boolean) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.submit_account_application(uuid,text,jsonb,jsonb) TO service_role;
GRANT EXECUTE ON FUNCTION public.review_account_application(uuid,uuid,jsonb,boolean) TO service_role;

-- Five failed password attempts lock that identifier for fifteen minutes (UC-02).
CREATE TABLE IF NOT EXISTS public.login_attempts (
    identifier text PRIMARY KEY, failures integer NOT NULL DEFAULT 0, locked_until double precision NOT NULL DEFAULT 0
);
ALTER TABLE public.login_attempts ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.login_attempts FROM anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.login_attempts TO service_role;
CREATE OR REPLACE FUNCTION public.track_login(p_identifier text, p_action text, p_now double precision)
RETURNS boolean LANGUAGE plpgsql SECURITY INVOKER SET search_path = public AS $$
DECLARE attempt public.login_attempts;
BEGIN
    INSERT INTO public.login_attempts(identifier) VALUES(p_identifier) ON CONFLICT DO NOTHING;
    SELECT * INTO attempt FROM public.login_attempts WHERE identifier=p_identifier FOR UPDATE;
    IF attempt.locked_until > p_now THEN RETURN false; END IF;
    IF attempt.locked_until > 0 THEN attempt.failures := 0; END IF;
    IF p_action='success' THEN
        DELETE FROM public.login_attempts WHERE identifier=p_identifier;
    ELSIF p_action='failure' THEN
        attempt.failures := attempt.failures+1;
        UPDATE public.login_attempts SET failures=attempt.failures,
            locked_until=CASE WHEN attempt.failures >= 5 THEN p_now+900 ELSE 0 END WHERE identifier=p_identifier;
    END IF;
    RETURN true;
END $$;
REVOKE ALL ON FUNCTION public.track_login(text,text,double precision) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.track_login(text,text,double precision) TO service_role;
