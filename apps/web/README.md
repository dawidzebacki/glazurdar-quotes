# Panel (Next.js)

Polish UI, desktop first. Google sign-in through Auth.js, allowlist in `ALLOWED_EMAILS`.
The browser never sees `API_TOKEN`: it talks to `/api/backend/*`, which checks the session and
forwards to FastAPI. See `.env.example`.

    npm install
    cp .env.example .env.local   # fill in
    npm run dev                  # http://localhost:3100

`AUTH_DEV_LOGIN=1` shows a local sign-in form (never in production builds).
