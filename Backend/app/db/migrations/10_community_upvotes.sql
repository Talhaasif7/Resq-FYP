-- Idempotent helpful-answer votes. Apply after 08_community.sql.
CREATE TABLE IF NOT EXISTS public.community_upvotes (
    entry_id uuid NOT NULL REFERENCES public.community_entries(id) ON DELETE CASCADE,
    user_id uuid NOT NULL REFERENCES auth.users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (entry_id, user_id)
);
CREATE INDEX IF NOT EXISTS community_upvotes_entry_idx ON public.community_upvotes(entry_id);
ALTER TABLE public.community_upvotes ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.community_upvotes FROM anon, authenticated;
GRANT ALL ON public.community_upvotes TO service_role;

CREATE OR REPLACE FUNCTION public.upvote_community_answer(p_answer uuid, p_user uuid)
RETURNS bigint LANGUAGE plpgsql SECURITY INVOKER SET search_path = public AS $$
DECLARE
    total bigint;
BEGIN
    PERFORM 1 FROM public.community_entries
    WHERE id = p_answer AND kind = 'answer' AND hidden = false FOR UPDATE;
    IF NOT FOUND THEN RETURN NULL; END IF;
    INSERT INTO public.community_upvotes(entry_id, user_id)
    VALUES (p_answer, p_user) ON CONFLICT DO NOTHING;
    SELECT count(*) INTO total FROM public.community_upvotes WHERE entry_id = p_answer;
    RETURN total;
END;
$$;
REVOKE ALL ON FUNCTION public.upvote_community_answer(uuid, uuid) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.upvote_community_answer(uuid, uuid) TO service_role;

CREATE OR REPLACE FUNCTION public.community_answer_counts(p_ids uuid[])
RETURNS TABLE(entry_id uuid, upvotes bigint)
LANGUAGE sql STABLE SECURITY INVOKER SET search_path = public AS $$
    SELECT vote.entry_id, count(*) FROM public.community_upvotes vote
    WHERE vote.entry_id = ANY(p_ids) GROUP BY vote.entry_id;
$$;
REVOKE ALL ON FUNCTION public.community_answer_counts(uuid[]) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.community_answer_counts(uuid[]) TO service_role;
