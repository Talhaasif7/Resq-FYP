# Account approval and Phase 1 authentication

Google or password authentication proves an identity to the account provider. It does **not** approve participation in ResQ. The account review is a separate server-side decision; incident publication still requires its own independent moderation.

## Registration and login

1. Email signup collects name, email, city, password, Pakistani mobile number and requested citizen/volunteer role. Passwords remain with Supabase Auth. Enable email confirmation in Supabase.
2. Confirm email through the provider's confirmation link, or enter the email code at `/verify-email`. To include codes, put `{{ .Token }}` in Supabase's **Confirm signup** email template. Resending is available on the same page. The API checks codes with Supabase, never a local simulated OTP. See [Supabase email templates](https://supabase.com/docs/guides/auth/auth-email-templates) and [OTP verification](https://supabase.com/docs/reference/python/auth-verifyotp).
3. Google sign-in authenticates through PKCE. First-time Google users complete the same profile and application at `/account-approval`; the city and requested role are not skipped.
4. After email/password or Google login, the client reads `/accounts/me`. A missing application is `unsubmitted`; a submitted one is `pending`. Neither state permits reports, location recording, incident moderation or account review, including direct API calls.
5. Approved applicants can contribute. Rejected applicants see the reviewer's reason and may correct/resubmit. Each resubmission increments a revision; old reviews cannot approve a newer application.

The public feed, shelters, safety guide and direct emergency dialler remain accessible. Email authentication, account approval and incident verification are three different states. Five unsuccessful password attempts lock the identifier for 15 minutes; this counter persists in the selected database. Supabase also enforces its own authentication rate limits. Provider tokens control session expiration; the application does not invent a 24-hour token lifetime.

The phone number is validated as `+923XXXXXXXXX` and supplied for independent contact checks. **SMS OTP is not connected.** New applications send a Web Push reminder (no applicant name) to administrators listed in `ACCOUNT_ADMIN_USER_IDS`, and for citizen applications also to KYC-verified volunteers, at most once per 10 minutes; recipients must have enabled device notifications. Email confirmation is the connected OTP/verification channel. Do not describe a contact phone number as SMS-verified. Supabase SMTP/email templates, JWT lifetime and password hashing configuration remain provider deployment settings; this change does not claim the document's bcrypt cost or 24-hour inactivity policy is configured in the hosted project.

## Reviewer authority

| Actor | Authority |
| --- | --- |
| Administrator | Reviews citizen applications and volunteer KYC; may delegate citizen-account review on approval. |
| Approved KYC volunteer | Reviews citizen applications and incident reports. Cannot approve volunteer KYC or delegate access. |
| Approved member explicitly authorized by an administrator | Reviews citizen applications only. |
| Other approved citizen | Submits reports; cannot approve accounts or moderate incidents. |
| Unsubmitted, pending or rejected applicant | Reads public safety information and manages their own application. |

Server-controlled `app_metadata.role=admin` identifies an administrator. Alternatively, an operator may configure a JSON UUID list in backend-only `ACCOUNT_ADMIN_USER_IDS`. Never infer administrator status from signup order, an editable profile field, a client ID, or an email claimed in a browser request. Existing accounts receive no blanket approval from their creation date. Previously provisioned KYC volunteers still require ResQ account approval before using that authority.

The first administrator account selected by the project owner was verified in Supabase and given its server-controlled administrator role on 20 November 2026. No credential is embedded in application source. The administrator can sign in, open `/account-review`, inspect applications and record an approval/rejection reason. Reviewers cannot review their own accounts. New approvals do not automatically grant the ability to approve further accounts; the delegation checkbox is administrator-only.

Review decisions record actor ID, time, revision, reason and delegated access in an append-only application audit table. SQLite decisions use a transaction; Postgres uses a row lock. Concurrent reviews cannot overwrite each other.

## Volunteer KYC and privacy

The volunteer application collects full name, CNIC number (13 digits), coverage area, volunteering reason and an identity document. PDF/JPEG/PNG documents up to 2 MB are validated on both client and server, including file signatures. Selecting a role or supplying metadata does not grant moderation rights. An administrator must approve the application first.

Documents remain in a separate private `account_documents` table in the selected database; they are not public URLs, incident attachments or browser session fields. Profile/permission checks and review queues never load document blobs. Only an administrator can request the document download. Community reviewers receive citizen applications only. The applicant's status response excludes CNIC/document data, private responses use `Cache-Control: no-store`, and private review queries are removed at logout. Identity files are downloaded as attachments rather than rendered as active documents in ResQ. This is not malware scanning or automated identity verification: the administrator performs the actual independent review.

Use synthetic identities for development. Production operators own database access, encryption, backup, retention/deletion and identity-review procedures. The local SQLite database is development storage, ignored by Git and not served over HTTP.

## Database deployment

Local `REPORT_STORE=sqlite` creates the account tables automatically, in the same configured database as reports. Switching to `REPORT_STORE=supabase` requires applying:

1. `Backend/app/db/migrations/01_initial_schema.sql`
2. `Backend/app/db/migrations/02_crisis_intelligence.sql`
3. `Backend/app/db/migrations/03_account_approval.sql`

Migration 03 adds private applications, an account-decision audit, persistent login lockouts and atomic submission/review functions. Browser `anon` and `authenticated` roles cannot read/write these tables or call the functions; only the FastAPI service role can. The API validates a fresh Supabase user for every protected request and checks its own approved account record. Missing database configuration or migrations fail closed, never falling back to automatic approval.

Migrations 01–03 have been applied to the connected Supabase database using the controlled migration runner, with account-operation rollback checks and permission verification. Migration 04 additionally enables private spatial routing; it does not change reviewer authority. The local API is configured with `REPORT_STORE=supabase`. The administrator role was updated in live Supabase Auth. The application is not publicly hosted, and these operations did not complete a Google consent/browser session on the user's behalf. Email delivery and operational identity review still require deployment checks.

## Traceability

The root Phase 1 document's FR-01/UC-01 supplies the profile fields and email/phone verification; FR-02/UC-02 requires active verified accounts, password login and failed-login lockout; FR-13/UC-13 describes administrator-reviewed volunteer KYC and resubmission after rejection. The project owner's additional instruction requires independent account approval for **all new accounts**, including Google registrations. That instruction is implemented for citizens as well as volunteers; the document alone does not explicitly define a general citizen account-review queue.
