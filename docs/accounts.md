# Accounts and the personal cabinet

Optional. Without the settings below the site works exactly as before (no sign-in, no cabinet).

## What it does
- "Sign in with Google" (Google Identity Services). No passwords are stored; only Google's account id, e-mail, name
  and avatar URL.
- The cabinet stores **analysed matches**, not game saves, in the app's own `.h3a` format
  (`src/h3analyzer/web/h3a.py`): a match of 37 daily saves (~9 MB) becomes ~45 KB. Users can open, rename, download
  (`.h3a`), delete and import matches. A `.h3a` file can also be opened on the front page without an account.
- Per user (defaults): 30 matches, 30 MB. Change with `MAX_MATCHES_PER_USER` / `MAX_BYTES_PER_USER`.

## Settings (environment variables)
| Variable | Required | What |
|---|---|---|
| `GOOGLE_CLIENT_ID` | yes | OAuth client id (public) from Google Cloud Console |
| `SESSION_SECRET` | yes | random string that signs the session cookie, e.g. `python -c "import secrets;print(secrets.token_urlsafe(48))"` |
| `DATABASE_URL` | yes on a host | Postgres URL (e.g. from Neon). Without it, a local run falls back to `~/.h3analyzer/accounts.db` (SQLite) |
| `ALLOWED_EMAILS` | no | comma-separated list: only these Google accounts may sign in (closed beta) |
| `MAX_MATCHES_PER_USER`, `MAX_BYTES_PER_USER` | no | quotas |

## Google Cloud Console (once)
1. https://console.cloud.google.com -> create a project.
2. Google Auth Platform -> Branding: app name, support e-mail, homepage
   `https://<your-service>.onrender.com`, privacy policy `https://<your-service>.onrender.com/privacy`.
   Audience: External. Data Access scopes: `openid`, `email`, `profile`.
   Publish the app ("In production") so that anyone can sign in; in "Testing" only listed test users can.
   Publishing stays disabled until the homepage and privacy policy URLs are filled in.
3. Clients -> Create client -> **Web application**.
   Authorized JavaScript origins: `https://<your-service>.onrender.com`, and for local tests `http://localhost:8000`
   and `http://127.0.0.1:8000`. (Authorized redirect URIs are not needed for this flow.)
4. Copy the **Client ID** (there is no client secret to configure).

## Database
Render's free web service has no persistent disk, and its free Postgres expires. Use an external free Postgres
(Neon, Supabase ...) and set its connection string as `DATABASE_URL` on Render. Tables are created on first start.

## Security notes
- Session: signed HttpOnly cookie, `SameSite=Lax`, `Secure` on hosted runs. State-changing requests also need the
  custom header `X-H3A-Request: 1`.
- Every cabinet query filters by the signed-in user; other users' matches answer 404.
- `.h3a` files are untrusted: size limits while decompressing, checksum, and fields that the page puts into
  attributes are coerced to numbers before storing or showing.
