# Enable Google sign-in for ResQ

ResQ now includes **Continue with Google** on both sign-in and sign-up. The same flow signs in an existing account or creates an account when your Supabase project allows new registrations. It requests basic identity scopes (`openid email profile`); it does not request Gmail inbox access.

The code is implemented and tested with controlled provider responses. Live activation requires an active Supabase project and a Google OAuth web client. The latest live check confirms that Google is enabled. The local frontend and backend return HTTP 200, `/auth/google/start` returns HTTP 200, and Supabase returns a Google authorization redirect using the supplied Client ID and the expected Supabase callback URL. No real Google account consent or token exchange was performed during this readiness check. Provider settings were applied outside the codebase; no Google secret is stored in the source files.

## Google Cloud configuration

1. Open the [Google Auth Platform](https://console.cloud.google.com/auth/overview) for your project. Configure the app's branding and audience. If the app is in testing mode, add the Google accounts you intend to use as test users.
2. Create an OAuth client with application type **Web application**.
3. Add these local **Authorized JavaScript origins** while developing:
   - `http://localhost:8080`
   - `http://127.0.0.1:8080`
4. Add your **Supabase callback URL** as the Google client's Authorized redirect URI. Copy the exact callback displayed on the Supabase Google provider page. For a standard hosted project it is `https://<project-ref>.supabase.co/auth/v1/callback`.
5. Save the Client ID and Client Secret in the Supabase Google provider configuration. Keep the Client Secret out of frontend variables and source control.

## Supabase configuration

1. Open **Authentication → Sign In / Providers → Google**, enable Google, and enter the web Client ID and Client Secret. Preserve the provider's normal token and nonce validation settings.
2. Under **Authentication → URL Configuration**, set the Site URL to the frontend URL you actually use.
3. Add these frontend redirect patterns for local development. The state query binds the callback to the initiating browser tab:
   - `http://localhost:8080/auth/callback?state=*`
   - `http://127.0.0.1:8080/auth/callback?state=*`
4. In production, replace development origins with the exact HTTPS frontend origin and its `/auth/callback?state=*` redirect pattern. Avoid broad domain or path wildcards.

| Setting | Destination |
| --- | --- |
| Google client's Authorized redirect URI | The Supabase `/auth/v1/callback` URL |
| Supabase's redirect allowlist | The ResQ `/auth/callback?state=*` URL |
| Backend `SUPABASE_URL` and `SUPABASE_ANON_KEY` | The same active Supabase project |
| Backend `FRONTEND_URL` and `CORS_ORIGINS` | The actual frontend origin(s) |
| Frontend `VITE_API_URL` | The running FastAPI backend |

No new Google secret is required in `Frontend/.env` or `Backend/.env`; the provider credentials belong in Supabase. Keep the existing email verification and recovery redirects configured if you also use password accounts.

## Check the integration

Start the backend and frontend using the root README, then open `/signin` or `/signup` and choose **Continue with Google**. Use the same tab throughout the redirect. An approved member returns to the requested protected route or `/dashboard`. A new, pending or rejected account goes to `/account-approval`.

If Google is disabled or the account provider cannot be reached, ResQ displays an error and keeps email sign-in available. If storage is blocked, the flow explains that it cannot keep the sign-in transaction across the redirect. Cancelled, expired, mismatched or replayed callbacks require a fresh sign-in attempt.

Google registration does not approve a ResQ account or grant moderation privileges. New Google users must provide name, city, phone and requested role and submit an application. An administrator or authorized existing member reviews citizen applications; volunteer KYC requires an administrator. Public safety information remains readable. See [the account approval workflow](ACCOUNT_APPROVAL.md).

## Implementation and validation

- `/auth/google/start` accepts only configured callback origins and constructs the Supabase authorize URL with an S256 PKCE challenge.
- A random state and verifier are stored in browser session storage for up to ten minutes. The verifier is not sent in the authorize URL.
- `/auth/callback` validates and consumes the tab's transaction, removes callback details from the address bar, and exchanges the one-time code through `/auth/google/exchange`. React StrictMode effect replay does not repeat the exchange.
- The backend filters the response to the ResQ access session. Google provider tokens and refresh tokens are neither returned by the exchange endpoint nor saved in browser session records.
- Existing access credentials are omitted from public OAuth requests, so a failed Google attempt cannot expire an unrelated current session.

Automated tests cover proof forwarding, callback allowlists, missing/mismatched/expired transactions, cancellation, single-use handling, safe return paths, unavailable providers, blocked storage, and both sign-in and sign-up. These tests do not establish that a real Google client or Supabase project has been configured correctly. Complete a real account sign-in after the cloud settings above are saved.

Provider references: [Supabase Google sign-in](https://supabase.com/docs/guides/auth/social-sign-in/auth-google), [Supabase PKCE flow](https://supabase.com/docs/guides/auth/sessions/pkce-flow), and [Google sign-in branding](https://developers.google.com/identity/branding-guidelines).
