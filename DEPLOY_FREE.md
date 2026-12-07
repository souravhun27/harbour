# Deploy Harbour for free (and keep your data)

Total cost: ₹0. About 15 minutes. You need a GitHub account.

| Piece | Free service | Why |
|---|---|---|
| App (website + API) | **Render** free web service | Builds the Dockerfile, gives you an `https://…onrender.com` address |
| Database | **Neon** (or Supabase) free PostgreSQL | Render's free disk is wiped whenever the app sleeps, so data must live elsewhere |
| Email | **Brevo** free plan (300 emails/day) | Render's free plan blocks SMTP (Gmail SMTP will never work there); Brevo sends over HTTPS |
| AI assistant (optional) | **Google Gemini** or **Groq** free API key | No card needed; without a key the assistant still works from the built-in help guide |

## Why invites "stopped working after some time"

Render's free plan stops the app after ~15 minutes without visitors, and its disk is
**wiped** each time. With the built-in SQLite file, every restart erased all invites,
new accounts and tickets and re-created the demo, so older invite links showed
"This invitation link isn't valid". A free PostgreSQL database (step 1) fixes this
permanently. The logs now print a warning if you're still on SQLite on Render.

## 1. Create the free database (Neon)

1. Sign up at neon.tech, then **Create project** (any name, nearest region; for India pick Singapore).
2. Copy the **connection string**. It looks like
   `postgresql://user:password@ep-xxx.ap-southeast-1.aws.neon.tech/neondb?sslmode=require`.
   Keep `?sslmode=require` at the end.

Harbour accepts `postgres://` and `postgresql://` URLs as they are. Tables are created
automatically on start-up (`alembic upgrade head`).

## 2. Set up free email (Brevo), optional but recommended

1. Sign up at brevo.com, then go to **Senders, domains & dedicated IPs → Senders** and add and verify your sender email.
2. Go to **SMTP & API → API keys → Generate a new API key**.
3. Keep the key and your sender address for step 3.

Without email, invites still work: Harbour shows the link so you can share it on WhatsApp or SMS.

## 3. Deploy on Render

1. Push this repository to your GitHub.
2. In Render: **New → Blueprint**, then pick the repository. Render reads `render.yaml`.
3. Render asks for the values marked `sync: false`:

| Variable | Value |
|---|---|
| `DATABASE_URL` | the Neon connection string from step 1 |
| `BREVO_API_KEY` | the Brevo key from step 2 (or leave empty) |
| `EMAIL_FROM` | `Harbour <your-verified-sender@example.com>` |
| `GEMINI_API_KEY` | optional, free: see "AI assistant" below |
| `GROQ_API_KEY` | optional, free alternative to Gemini (fill one or the other) |
| `DEMO_HQ_PASSWORD` | a private password for the Harbour HQ platform-admin demo account (keep it secret; if empty, a random one is printed once in the deploy log) |

4. **Apply**. The first build takes about 5 minutes. Open the `onrender.com` link.

With `SEED_DEMO=true`, the Green Valley demo is created **only once**, when the database
is empty. Your real data is never overwritten. Demo password: `GreenValley-2026` (for the Green Valley people; the Harbour HQ
platform admin uses `DEMO_HQ_PASSWORD` instead, so it is never public).

## 4. Check it works

- `https://<your-app>.onrender.com/api/v1/health` returns `{"status":"ok"}`.
- Create an invite, wait 20 minutes (the app sleeps), then open the link: it should still work.
- In Render **Logs**, there should be no `WARNING: using SQLite on Render` line.

## Free-plan limits to know

- **Cold start:** after 15 idle minutes the first visit takes about a minute. On demo day, open the
  site 2 minutes before you present. To keep it awake all the time (free, optional):
  1. Sign up at uptimerobot.com (free).
  2. **+ New monitor** → type **HTTP(s)** → URL `https://<your-app>.onrender.com/api/v1/health`
     → interval **10 minutes** → **Create monitor**.
  This stays within Render's 750 free hours a month for one app.
- **Uploaded photos and QR images** are kept in PostgreSQL as well as on disk, so they survive
  restarts. A demo's photos fit easily in Neon's free 0.5 GB.
- **Neon free** suspends an idle database and wakes it in about a second. Nothing to do.
- **Sign-in** lasts 8 hours (`ACCESS_TOKEN_EXPIRE_MINUTES`), long enough for a full demo.

## What residents and staff get by email (with Brevo set up)

- Invitations and password resets.
- A resident: when their complaint is assigned, in progress, on hold, completed or cancelled.
- A technician: when a job is assigned to them.

Without Brevo, everything still works in the app (bell icon notifications); only the emails are skipped.

## Install it like a phone app

Harbour is an installable web app (PWA):
- **Android (Chrome):** open the site → menu ⋮ → **Install app** / **Add to Home screen**.
- **iPhone (Safari):** open the site → Share → **Add to Home Screen**.
It opens full-screen with the Harbour icon, and shows a friendly page when there's no internet.

## AI assistant (free)

The **Ask** button (bottom-right, in the workspace) answers questions such as "how do I
invite a resident?", "what's the status of my complaints?" or "mera nal kab theek hoga?".

**Get a free key (pick one, no credit card, no subscription):**

- **Google Gemini:** open aistudio.google.com/apikey, sign in with Google, click
  **Create API key**, then put it in `GEMINI_API_KEY`. Default model: `gemini-flash-latest`.
- **Groq:** open console.groq.com/keys, sign up, click **Create API Key**, then put it in `GROQ_API_KEY`.
  Default model: `llama-3.3-70b-versatile`. Very fast replies.

How it behaves:

- **No key:** answers from a built-in guide of Harbour's real workflows, plus the person's
  own data (their reports, jobs assigned to them; owners also see pending counts).
- **With a key:** the AI answers free-form questions in any language, using the same guide and data.
- **Free-tier limit reached, or provider down:** it quietly falls back to the built-in guide, so the
  button never breaks and you're never charged. Free providers don't bill you when you exceed the limit.
- **Model retired:** free model names change often. If the default disappears, Harbour asks the
  provider for its current models and switches to a suitable one automatically. To pin one, set
  `ASSISTANT_MODEL`.
- **Both keys set:** Gemini is used. To choose, set `ASSISTANT_PROVIDER=groq`.
  (`ANTHROPIC_API_KEY` also works, but Claude's API is paid.)
- **Privacy:** only data the asker can already see is sent. Limited to 20 questions per 5 minutes
  per IP, which keeps you well inside the free quotas. Note that free tiers may use prompts to improve
  the provider's models, so the assistant sends no names, emails or phone numbers: only your role, the workspace name and request titles/statuses.
