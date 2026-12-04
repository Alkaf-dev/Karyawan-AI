# Deploy the frontend to cPanel (static export)

Shared cPanel hosting can serve the Next.js frontend as static files. It cannot run the
FastAPI/PostgreSQL/Redis/Celery backend; deploy the backend to a VPS or PaaS and point the
frontend at its public API URL.

## 1. Build with the real API URL

`NEXT_PUBLIC_API_URL` is baked into the static files at build time.

PowerShell:

```powershell
cd frontend
$env:NEXT_PUBLIC_API_URL = "https://api.example.com/api/v1"
npm run build:static
```

Linux/macOS:

```bash
cd frontend
NEXT_PUBLIC_API_URL="https://api.example.com/api/v1" npm run build:static
```

The output is in `frontend/out/`. The build uses `STATIC_EXPORT=1`, which enables
`output: "export"`, `trailingSlash`, and disables server-only cache features.

Do not use the default `npm run build` output for cPanel; it produces a standalone Node
server, not a static site.

## 2. Upload to cPanel

1. Open **cPanel → File Manager**.
2. Open the document root for the domain or subdomain, usually `public_html` or
   `public_html/app`.
3. Upload the **contents** of `frontend/out/`, not the `out` folder itself.
4. Confirm `index.html`, `_next/`, and the route folders (`agents/`, `login/`, etc.) are in
   the document root.

Uploading as a subdirectory (`https://example.com/app/`) requires a matching Next.js
`basePath` at build time. A subdomain such as `https://app.example.com` is simpler.

## 3. Backend CORS and URLs

In the backend production `.env`:

```dotenv
APP_FRONTEND_URL=https://app.example.com
APP_CORS_ORIGINS=https://app.example.com
```

Recreate the API after changing them.

If the frontend is served from `https://example.com` instead, use that exact origin,
including `https://` and without a trailing slash.

## 4. Verify

1. Open the site over HTTPS.
2. Log in with the backend owner account.
3. Confirm browser network requests go to
   `https://api.example.com/api/v1/...`.
4. If the login page loads but requests fail, check CORS and the baked API URL.

## 5. Apache/LiteSpeed notes

- Directory URLs are generated with trailing slashes, so `/agents/` maps to
  `agents/index.html`.
- `404.html` is included for unmatched paths.
- Hashed assets under `_next/static/` can be cached long-term. Do not rewrite all
  requests to `index.html`; this app uses real static route folders and a client-side
  auth guard, not a client-only router.
- If the host blocks `.js` MIME types or serves the site over HTTP, fix that in cPanel
  before testing.

## 6. Rebuilds

Rebuild and re-upload `out/` whenever frontend code or `NEXT_PUBLIC_API_URL` changes.
Never upload `.env.local`; it contains your local API URL and is excluded from the
static build.
