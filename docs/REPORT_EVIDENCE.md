# Private report evidence (FR-04)

The report page can attach one English voice note, one Urdu voice note, and up to two photos or short videos. Voice capture uses the browser microphone after an explicit tap, stops after 60 seconds, and offers local playback before submission. Browser support and microphone permission are required. Recordings are saved in their spoken language; this feature does not translate or transcribe speech.

The report text and coordinates are still required. A report is created first, then each selected file is uploaded to `POST /verify/report/{id}/media`. If an upload fails, the page keeps the evidence and offers a retry without submitting a duplicate report. A page reload during this partial state requires the author to revisit the report; the existing report remains pending review.

Only the report author can add evidence before a volunteer decision. The author and approved, KYC-verified volunteers or admins can list and retrieve evidence. Public feed responses contain no evidence URLs or storage keys. The reviewer queue loads evidence only when a reviewer opens it. Downloads are authenticated and marked `private, no-store` and `attachment`.

Allowed types are JPEG, PNG, WebP, WebM/OGG/MP4 audio, and WebM/MP4 video. The API checks MIME type and file signatures, caps images/audio at 10 MB and video at 20 MB, allows at most four files per report, and rate-limits uploads. NGINX accepts up to 22 MB for API requests. Virus scanning is not included; operators should add a malware-scanning/quarantine service before accepting evidence from untrusted users at large scale.

Local SQLite stores the evidence bytes in `incident_media`. Supabase stores bytes in the private `report-evidence` Storage bucket and metadata in `public.incident_media`. Apply `Backend/app/db/migrations/09_incident_media.sql` before using this on the connected Supabase project. The bucket must stay private. Do not grant browser `anon` or `authenticated` access to the bucket or metadata table.

The microphone requires HTTPS or localhost in current browsers. This project is still locally hosted; a real TLS domain is needed for production voice capture.

Validation: `Backend/tests/test_report_media.py` checks language tagging, file signatures, size/count limits and authorization. `Frontend/src/test/voice-memo.test.tsx` checks English and Urdu capture. The browser test in `Frontend/e2e/platform.spec.ts` checks authenticated multipart upload and retry without a duplicate report.
