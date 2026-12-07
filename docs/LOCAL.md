# Running the whole stack locally

Same containers as production (Caddy, web, api, Postgres, jobs), on `http://localhost:8080`.
No HTTPS, no backup container, model = Ollama on the host (`qwen3:8b`). Nothing is sent to a server.

Needs: Docker Desktop running, Ollama running, `rates.private.yaml` in the repo root,
`apps/web/.env.local` (Google client id/secret and `ALLOWED_EMAILS` are copied from it).

```
deploy/local.sh up        # first run builds the images (a few minutes) and creates deploy/.env.local
deploy/local.sh status | logs [service] | down
deploy/local.sh reset     # also deletes the local database
deploy/local.sh text S02  # copy an inquiry (S02, S03, A) to the clipboard
```

Google sign-in: add `http://localhost:8080/api/auth/callback/google` to the authorised redirect
URIs of the OAuth client. A client in testing mode lets only the listed test users in.
`AUTH_DEV_LOGIN` does not work here: the web image is a production build.

Production model: set `TOOL_LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY` in `deploy/.env.local`.
