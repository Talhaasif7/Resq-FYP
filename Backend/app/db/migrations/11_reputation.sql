-- Reporter trust scores and volunteer review counts (FR-07, FR-05 input).
-- Updated by triggers in the same transaction as the report or review insert,
-- so a recorded verdict and its reputation change can never diverge.
CREATE TABLE IF NOT EXISTS public.user_reputation (
    user_id uuid PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
    trust_score integer NOT NULL DEFAULT 50 CHECK (trust_score BETWEEN 0 AND 100),
    reports_submitted integer NOT NULL DEFAULT 0 CHECK (reports_submitted >= 0),
    reports_verified integer NOT NULL DEFAULT 0 CHECK (reports_verified >= 0),
    reports_rejected integer NOT NULL DEFAULT 0 CHECK (reports_rejected >= 0),
    reviews_completed integer NOT NULL DEFAULT 0 CHECK (reviews_completed >= 0),
    updated_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE public.user_reputation ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.user_reputation FROM PUBLIC, anon, authenticated;
GRANT SELECT ON public.user_reputation TO service_role;

CREATE OR REPLACE FUNCTION public.reputation_on_report() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
BEGIN
    IF NEW.reporter_id IS NOT NULL AND COALESCE(NEW.payload->>'source', 'community') = 'community' THEN
        INSERT INTO public.user_reputation(user_id, reports_submitted) VALUES (NEW.reporter_id, 1)
        ON CONFLICT (user_id) DO UPDATE SET reports_submitted = user_reputation.reports_submitted + 1, updated_at = now();
    END IF;
    RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION public.reputation_on_review() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE reporter uuid;
BEGIN
    SELECT reporter_id INTO reporter FROM public.incidents WHERE id = NEW.report_id;
    IF reporter IS NOT NULL THEN
        -- Verified: +10, rejected: -5, clamped to 0..100 (activity diagram 4.5-3).
        INSERT INTO public.user_reputation(user_id, trust_score, reports_verified, reports_rejected)
        VALUES (reporter, CASE WHEN NEW.action = 'upvote' THEN 60 ELSE 45 END,
                (NEW.action = 'upvote')::int, (NEW.action = 'downvote')::int)
        ON CONFLICT (user_id) DO UPDATE SET
            trust_score = LEAST(100, GREATEST(0, user_reputation.trust_score + CASE WHEN NEW.action = 'upvote' THEN 10 ELSE -5 END)),
            reports_verified = user_reputation.reports_verified + (NEW.action = 'upvote')::int,
            reports_rejected = user_reputation.reports_rejected + (NEW.action = 'downvote')::int,
            updated_at = now();
    END IF;
    INSERT INTO public.user_reputation(user_id, reviews_completed) VALUES (NEW.voter_id, 1)
    ON CONFLICT (user_id) DO UPDATE SET reviews_completed = user_reputation.reviews_completed + 1, updated_at = now();
    RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION public.reputation_on_report(), public.reputation_on_review() FROM PUBLIC, anon, authenticated, service_role;

DROP TRIGGER IF EXISTS incident_reputation ON public.incidents;
CREATE TRIGGER incident_reputation AFTER INSERT ON public.incidents
FOR EACH ROW EXECUTE FUNCTION public.reputation_on_report();
DROP TRIGGER IF EXISTS review_reputation ON public.incident_reviews;
CREATE TRIGGER review_reputation AFTER INSERT ON public.incident_reviews
FOR EACH ROW EXECUTE FUNCTION public.reputation_on_review();
