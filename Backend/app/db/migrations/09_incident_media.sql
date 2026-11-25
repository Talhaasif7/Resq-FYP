-- Private report evidence. Apply after 02_crisis_intelligence.sql.
CREATE TABLE IF NOT EXISTS public.incident_media (
    id uuid PRIMARY KEY,
    report_id uuid NOT NULL REFERENCES public.incidents(id) ON DELETE CASCADE,
    kind text NOT NULL CHECK (kind IN ('image', 'audio', 'video')),
    content_type text NOT NULL CHECK (content_type IN (
        'image/jpeg', 'image/png', 'image/webp',
        'audio/webm', 'audio/ogg', 'audio/mp4',
        'video/webm', 'video/mp4'
    )),
    size integer NOT NULL CHECK (size > 0 AND size <= 20000000),
    language text CHECK (language IN ('en', 'ur')),
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK ((kind = 'audio') = (language IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS incident_media_report_idx
    ON public.incident_media (report_id, created_at);
ALTER TABLE public.incident_media ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.incident_media FROM anon, authenticated;
GRANT ALL ON public.incident_media TO service_role;

-- Objects are private; all access is through authenticated FastAPI endpoints.
INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES (
    'report-evidence', 'report-evidence', false, 20000000,
    ARRAY['image/jpeg', 'image/png', 'image/webp',
          'audio/webm', 'audio/ogg', 'audio/mp4',
          'video/webm', 'video/mp4']
)
ON CONFLICT (id) DO UPDATE SET
    public = false,
    file_size_limit = EXCLUDED.file_size_limit,
    allowed_mime_types = EXCLUDED.allowed_mime_types;
