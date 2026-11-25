-- SOS lifecycle for FR-15: senders can cancel or update their location, and
-- verified volunteers/administrators acknowledge and resolve signals.
ALTER TABLE public.sos_signals DROP CONSTRAINT IF EXISTS sos_signals_status_check;
-- Signals recorded before this migration were never routed to responders.
UPDATE public.sos_signals SET status = CASE WHEN created_at > now() - interval '24 hours' THEN 'active' ELSE 'resolved' END
WHERE status = 'recorded';
ALTER TABLE public.sos_signals
    ALTER COLUMN status SET DEFAULT 'active',
    ADD CONSTRAINT sos_signals_status_check CHECK (status IN ('active', 'acknowledged', 'resolved', 'cancelled')),
    ADD COLUMN IF NOT EXISTS accuracy_m double precision CHECK (accuracy_m IS NULL OR accuracy_m BETWEEN 0 AND 100000),
    ADD COLUMN IF NOT EXISTS location_source text NOT NULL DEFAULT 'gps' CHECK (location_source IN ('gps', 'last_known')),
    ADD COLUMN IF NOT EXISTS updated_at timestamptz NOT NULL DEFAULT now(),
    ADD COLUMN IF NOT EXISTS acknowledged_by uuid REFERENCES auth.users(id),
    ADD COLUMN IF NOT EXISTS acknowledged_at timestamptz,
    ADD COLUMN IF NOT EXISTS closed_by uuid REFERENCES auth.users(id),
    ADD COLUMN IF NOT EXISTS closed_at timestamptz;
CREATE INDEX IF NOT EXISTS sos_open_idx ON public.sos_signals (created_at DESC) WHERE status IN ('active', 'acknowledged');
CREATE INDEX IF NOT EXISTS sos_owner_idx ON public.sos_signals (user_id, created_at DESC);
-- At most one open signal per person; repeated taps update it instead.
CREATE UNIQUE INDEX IF NOT EXISTS sos_one_open_per_user ON public.sos_signals (user_id) WHERE status IN ('active', 'acknowledged');
