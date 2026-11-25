-- Administrator-tunable platform settings (FR-06: the suspicious-report
-- threshold "is configurable by Admin"). Server access only.
CREATE TABLE IF NOT EXISTS public.app_settings (
    key text PRIMARY KEY CHECK (key ~ '^[a-z_]{3,64}$'),
    value jsonb NOT NULL,
    updated_by uuid REFERENCES auth.users(id),
    updated_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE public.app_settings ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.app_settings FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE ON public.app_settings TO service_role;
