# Integration Guide

All external integrations are real adapters against official APIs. When credentials,
scopes or platform approvals are missing, the system reports the true state and fails
explicitly. It never simulates a successful publish, analytics pull, or revenue figure.

## 1. AI providers

Supported: OpenAI, Anthropic, Google Gemini.

Configuration options, in priority order:

1. Environment variables: `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`,
   `GOOGLE_GEMINI_API_KEY`.
2. Encrypted database keys set by a superuser:
   `PUT /ai/providers/{provider_key}/key`.
3. Defaults: `DEFAULT_LLM_PROVIDER` / `DEFAULT_LLM_MODEL` (fallback when an agent has no
   explicit provider/model).

Behavior:

- Keys are Fernet-encrypted at rest and never returned.
- `GET /ai/providers/status` shows configured state, env/DB presence, enabled flag.
- `POST /ai/providers/test` performs a minimal completion to verify connectivity.
- Every call is budget-checked and logged (`ai_usage_logs`) with tokens, latency and
  estimated cost.
- No key → `503 provider_not_configured`; over budget → `402 budget_exceeded`.

Startup provider test (optional):

```powershell
python -c "from app.services.ai import AIService; print(AIService().test_provider('openai'))"
```

(Or use the UI at Settings → Integrations → provider “Test”.)

## 2. Web research (optional)

- `WEB_SEARCH_PROVIDER=tavily|serper|none`, `WEB_SEARCH_API_KEY=…`
- Without it, research projects still run but reports mark assumptions explicitly and
  confidence is lower. No search results are fabricated.
- Sources returned by the provider are stored on report source lists.

## 3. OAuth callback behavior

Start OAuth:

```http
POST /api/v1/businesses/{business_id}/social/connect/youtube
```

Response contains `authorization_url`; the frontend redirects the browser. The provider
redirects to:

```
{APP_BASE_URL}/api/v1/integrations/{platform}/callback?code=…&state=…
```

The callback verifies signed state (and PKCE for X), exchanges the code, encrypts tokens,
and redirects the browser to:

```
{APP_FRONTEND_URL}/settings/integrations?status=connected&platform=…
```

or `status=error&message=…`. Errors are also recorded in `integration_logs` and on the
account (`status=error`, `error_note`).

Each platform's callback URI must be registered exactly in the provider console. Set the
matching env var (see below) to the public API URL + path.

## 4. Platform setup

### YouTube (Google Cloud)

1. Create a Google Cloud project and OAuth consent screen.
2. Enable **YouTube Data API v3** and **YouTube Analytics API**.
3. Create OAuth client credentials (Web application).
4. Add authorized redirect URI:
   `https://api.example.com/api/v1/integrations/youtube/callback`
5. Set `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`, `YOUTUBE_REDIRECT_URI`.

Scopes requested:

- `youtube.upload`
- `youtube.readonly`
- `yt-analytics.readonly`
- `yt-analytics-monetary.readonly`

Notes: monetary analytics may require additional platform approval; if unavailable,
revenue is reported as `estimated` or absent. Native scheduling uploads as private with
`publish_at`.

### Meta (Facebook Pages + Instagram)

1. Create a Meta app (Business type).
2. Add Facebook Login and the required products.
3. Configure the OAuth redirect:
   `https://api.example.com/api/v1/integrations/meta/callback`
4. Set `META_APP_ID`, `META_APP_SECRET`, `META_REDIRECT_URI`, `META_GRAPH_VERSION`.

Scopes: `pages_show_list`, `pages_read_engagement`, `pages_manage_posts`,
`read_insights`, `instagram_basic`, `instagram_content_publish`,
`instagram_manage_insights`, `business_management`.

Notes: app review/permissions are required for production. Instagram native scheduling is
not supported by the API; publishing requires public media URLs
(`APP_BASE_URL`). Facebook page scheduling is supported via
`scheduled_publish_time`.

### TikTok

1. Create a TikTok developer app with Content Posting API.
2. Add redirect:
   `https://api.example.com/api/v1/integrations/tiktok/callback`
3. Set `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET`, `TIKTOK_REDIRECT_URI`.

Scopes: `user.info.basic`, `video.publish`, `video.upload`.

Notes: public video posting requires TikTok app audit/approval. Until approved, publishing
fails with the platform error; the UI shows `requires_tiktok_app_audit_approval`. No native
scheduling in this build.

### X (Twitter)

1. Create an X app with OAuth 2.0 (Web App, confidential client).
2. Add callback:
   `https://api.example.com/api/v1/integrations/x/callback`
3. Set `X_CLIENT_ID`, `X_CLIENT_SECRET`, `X_REDIRECT_URI`.

Scopes: `tweet.read`, `tweet.write`, `users.read`, `offline.access`. The adapter uses
OAuth2 PKCE and stores the encrypted verifier between start and callback.

Notes: text publishing is implemented. Media upload is not implemented; media posts fail
honestly.

### Pinterest

1. Create a Pinterest app.
2. Add redirect:
   `https://api.example.com/api/v1/integrations/pinterest/callback`
3. Set `PINTEREST_CLIENT_ID`, `PINTEREST_CLIENT_SECRET`,
   `PINTEREST_REDIRECT_URI`.

Scopes: `boards:read`, `boards:write`, `pins:read`, `pins:write`,
`user_accounts:read`.

Notes: pin creation is implemented; native scheduling is not. Analytics access depends on
Pinterest ads/analytics permissions.

## 5. Capability matrix (honest status)

| Platform | OAuth | Publish | Native schedule | Analytics |
| --- | --- | --- | --- | --- |
| YouTube | implemented | video upload (scope) | private + `publish_at` | channel/analytics scope; monetary may need approval |
| Instagram | implemented | image/reel (scope) | not supported by Meta API | insights scope |
| Facebook Pages | implemented | page post (scope) | via `scheduled_publish_time` | insights scope |
| TikTok | implemented | requires app audit approval | not supported in this build | limited user info |
| X | OAuth2 PKCE | text (scope) | not supported by API | limited public metrics |
| Pinterest | implemented | pin (scope) | not supported in this build | ads/analytics access dependent |

`GET /social/platforms` is the runtime source of truth for these capabilities.

## 6. Media

- `GET /media/capabilities` reports FFmpeg/FFprobe, public media base, image/TTS
  provider configuration and storage backend.
- Video render/voiceover without tools returns an explicit error; no placeholder video is
  produced.
- For platforms that download media from a URL (Meta/Instagram/Pinterest), set
  `APP_BASE_URL` to a public URL that serves `STORAGE_LOCAL_DIR`.
- This build supports local storage only. `STORAGE_BACKEND=s3` and `S3_*` variables are
  reserved and fail explicitly until an S3 driver is implemented.

## 7. Web search

Research sources are attached to reports with URL and title when available. Without a
provider, the report contains assumptions and a lower confidence; the UI labels it. Do
not treat generated claims as verified facts.

## 8. Troubleshooting

| Symptom | Check |
| --- | --- |
| `awaiting_credentials` | Client id/secret env vars and app status |
| OAuth callback error | Redirect URI exact match, state expiry, app permissions |
| `provider_not_configured` | Env/DB key presence; `GET /ai/providers/status` |
| `budget_exceeded` | Monthly AI budget and current spend |
| Publish fails without platform error | Account not connected, media URL not public, or approval pending |
| 401 after long idle | Access token expired; client refresh should retry automatically |
| Video render fails | FFmpeg/FFprobe missing or input invalid |

Integration checks are available via `POST /integrations/{key}/check` (superuser) and
the Settings → Integrations page.
