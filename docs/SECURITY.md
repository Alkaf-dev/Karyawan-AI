# Security Model

## 1. Authentication

- Email/password login issues a JWT access token (default 12 hours) and refresh token
  (default 7 days).
- Passwords are hashed with Argon2 (`pwdlib`). Plaintext passwords are never logged or
  stored.
- The frontend stores tokens in `localStorage` (`karyawan.access_token`,
  `karyawan.refresh_token`) and attaches the access token to API calls. A 401 triggers one
  refresh attempt; failure clears tokens and redirects to `/login`.
- `POST /auth/refresh` validates the refresh token type; access tokens cannot be used as
  refresh tokens.
- Change password requires the current password. Self-update cannot change roles or
  deactivate the account.

Deployment note: `localStorage` is vulnerable to XSS. The app renders no untrusted HTML
(no `dangerouslySetInnerHTML`); CSP headers should be added at the reverse proxy. For
higher-assurance deployments, migrate tokens to HttpOnly cookies with CSRF protection.

## 2. Authorization and tenancy

Two layers:

1. **System roles** (`owner`, `admin`, `manager`, `editor`, `viewer`) gate global feature
   areas. Superuser flag gates user administration, provider keys and integration checks.
2. **Business membership** (`owner`, `admin`, `manager`, `viewer`) gates tenant actions
   through `require_business_access`.

Rules:

- Every business-scoped endpoint resolves the business and verifies owner/membership.
- Cross-tenant access returns `404 not_found` to avoid existence leaks.
- Audit log listing is scoped to the caller's businesses unless superuser.
- Deletes are soft for businesses; finance records are append-only.

## 3. Approval gates (Level 3 actions)

Actions with external or irreversible impact require approval by default:

| Action type | Trigger |
| --- | --- |
| `budget_override` | Spend above policy or budget exceptions |
| `social_publish` | Publishing content unless policy + platform allow |
| `task_execution` / `content_generation` | Risky or high-cost generation |
| `sponsorship_outreach` | Contacting sponsors / commitments |
| Publishing / upload | YouTube upload, platform posts |

Approval requests store requester, action type, risk level, payload, status, decider,
note and decision time. Approving resumes the paused workflow/task; rejecting records the
reason.

Business policy may allowlist platforms or auto-publishing, but the default remains
human-controlled. Agents never receive Level 3 permission.

## 4. Secrets

- Provider API keys in the database are encrypted with Fernet
  (`APP_ENCRYPTION_KEY`) and are write-only through the API.
- Social OAuth access/refresh tokens are encrypted in `social_account_tokens`.
- JWT signing uses `APP_SECRET_KEY`.
- Environment variables are the recommended source for production keys.
- `.env` files are gitignored; `.env.example` contains placeholders only.
- The API never returns secrets, token values or full provider keys. Status endpoints
  expose booleans only.

Key management:

- Generate a Fernet key:
  `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`
- Rotating the encryption key requires re-encrypting stored secrets (provider keys,
  social tokens, OAuth PKCE verifiers) with the old key before switching; there is no
  automatic rotation endpoint.
- Rotate `APP_SECRET_KEY` carefully: it invalidates existing JWTs.

## 5. Network and API hardening

- CORS is restricted to `APP_CORS_ORIGINS` (comma-separated exact origins).
- All API routes except `/health`, `/`, `/docs`, `/openapi.json` and auth endpoints require
  a bearer token.
- Rate limiting middleware enforces `APP_RATE_LIMIT_PER_MINUTE` per client (default 120).
- Request validation uses Pydantic v2; ORM queries are parameterized by SQLAlchemy.
- Errors use a stable envelope; internal exception details are hidden in production and
  logged server-side with a request id (`X-Request-ID`).
- OAuth state is signed and expires; X uses PKCE. Callback platform must match the state.

Recommended at the edge (not bundled):

- TLS termination and HSTS.
- Security headers (CSP, X-Content-Type-Options, frame-ancestors).
- Request body size limits.
- WAF/rate limiting for `/auth/login`.

## 6. Audit and observability

- `audit_logs`: actor, business, action, entity, details, IP; written for privileged
  changes (business/user/agent/budget/approval/publishing/provider actions).
- `integration_logs`: external call, status, message and response summary.
- `ai_usage_logs`: provider, model, tokens, estimated cost, latency, error.
- `publishing_logs`: per-job progress and platform responses.
- No secrets or full tokens are written to logs.

## 7. Data handling

- Revenue/analytics data is sourced from official APIs or owner-entered ledger rows.
- AI-generated content is labeled by origin; assumptions in research reports are explicit.
- Deleting a business soft-deletes it (`deleted_at`); dependent records remain for audit
  unless a dedicated purge process is implemented.
- Backups are the operator's responsibility (see deployment guide).

## 8. Threat considerations

| Threat | Mitigation |
| --- | --- |
| Credential theft via XSS | No untrusted HTML rendering; CSP recommended; HttpOnly cookie migration path |
| Cross-tenant data access | Membership checks on every business route; 404 on unauthorized |
| Secret leakage in API/UI | Write-only secrets, encrypted at rest, boolean status only |
| Prompt injection from web content | Research sources are treated as data; agents cannot bypass approval/budget gates |
| Runaway AI spend | Pre-call budget check, monthly caps, notifications, usage logs |
| Duplicate external actions | Approval gating, publishing job state, external id records |
| Abuse of auth endpoints | Rate limiting; strong passwords; Argon2 |

## 9. Production checklist

- [ ] Set strong `APP_SECRET_KEY`, `APP_ENCRYPTION_KEY`, owner password.
- [ ] Configure PostgreSQL with a dedicated least-privilege user; enable backups.
- [ ] Set `APP_ENV=production`, `APP_DEBUG=false`.
- [ ] Restrict `APP_CORS_ORIGINS` and `APP_FRONTEND_URL`.
- [ ] Serve API and web behind TLS; add CSP/HSTS.
- [ ] Store provider/OAuth secrets in a secrets manager where possible.
- [ ] Keep Redis private; require auth/TLS if exposed.
- [ ] Run Alembic migrations before starting new API versions.
- [ ] Monitor failed logins, audit trail, AI spend, publishing failures.
- [ ] Test approval gating and budget limits with a staging business.
- [ ] Document credential rotation and incident response.
