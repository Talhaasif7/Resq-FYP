-- Private, bounded community discussion storage. Apply after migration 07.
CREATE TABLE public.community_entries (
    id uuid PRIMARY KEY,
    kind text NOT NULL CHECK (kind IN ('chat','question','answer')),
    crisis_id uuid REFERENCES public.incidents(id),
    parent_id uuid REFERENCES public.community_entries(id),
    author_id uuid NOT NULL REFERENCES auth.users(id),
    title text,
    body text NOT NULL,
    authority text NOT NULL CHECK (authority IN ('citizen','volunteer','admin')),
    official_verified boolean NOT NULL DEFAULT false,
    hidden boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (length(body) BETWEEN 2 AND 2000),
    CHECK (official_verified = false OR (kind = 'answer' AND authority IN ('volunteer','admin'))),
    CHECK (
        (kind = 'chat' AND crisis_id IS NOT NULL AND parent_id IS NULL AND title IS NULL AND length(body) <= 500)
        OR (kind = 'question' AND crisis_id IS NULL AND parent_id IS NULL AND title IS NOT NULL
            AND length(title) BETWEEN 8 AND 140 AND length(body) >= 12)
        OR (kind = 'answer' AND crisis_id IS NULL AND parent_id IS NOT NULL AND title IS NULL
            AND length(body) >= 3)
    )
);
CREATE INDEX community_room_idx ON public.community_entries(crisis_id,created_at DESC)
    WHERE kind = 'chat' AND hidden = false;
CREATE INDEX community_questions_idx ON public.community_entries(created_at DESC)
    WHERE kind = 'question' AND hidden = false;
CREATE INDEX community_answers_idx ON public.community_entries(parent_id,created_at DESC)
    WHERE kind = 'answer' AND hidden = false;

CREATE TABLE public.community_flags (
    entry_id uuid NOT NULL REFERENCES public.community_entries(id),
    actor_id uuid NOT NULL REFERENCES auth.users(id),
    reason text NOT NULL CHECK (length(reason) BETWEEN 8 AND 300),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (entry_id,actor_id)
);

ALTER TABLE public.community_entries ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.community_flags ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.community_entries,public.community_flags FROM PUBLIC,anon,authenticated,resq_router;
GRANT SELECT,INSERT,UPDATE ON public.community_entries TO service_role;
GRANT SELECT,INSERT ON public.community_flags TO service_role;

CREATE FUNCTION public.moderate_community_entry(p_id uuid,p_actor uuid,p_reason text)
RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path = public AS $$
DECLARE v_kind text; v_crisis uuid;
BEGIN
    IF length(trim(p_reason)) NOT BETWEEN 8 AND 300 THEN
        RAISE EXCEPTION 'Invalid moderation reason' USING ERRCODE = '22023';
    END IF;
    UPDATE public.community_entries SET hidden = true WHERE id = p_id
        RETURNING kind,crisis_id INTO v_kind,v_crisis;
    IF NOT FOUND THEN RETURN NULL; END IF;
    INSERT INTO public.community_flags(entry_id,actor_id,reason)
        VALUES (p_id,p_actor,trim(p_reason)) ON CONFLICT DO NOTHING;
    RETURN jsonb_build_object('kind',v_kind,'crisis_id',v_crisis);
END $$;
REVOKE ALL ON FUNCTION public.moderate_community_entry(uuid,uuid,text)
    FROM PUBLIC,anon,authenticated,resq_router;
GRANT EXECUTE ON FUNCTION public.moderate_community_entry(uuid,uuid,text) TO service_role;
