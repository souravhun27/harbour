# Deploy Harbour for free (and keep your data)

Total cost: ₹0. About 15 minutes. You need a GitHub account.

| Piece | Free service | Why |
|---|---|---|
| App (website + API) | **Render** free web service | Builds the Dockerfile, gives you an `https://…onrender.com` address |
| Database | **Neon** (or Supabase) free PostgreSQL | Render's free disk is wiped whenever the app sleeps, so data must live elsewhere |
| Email | **Brevo** free plan (300 emails/day) | Render's free plan blocks SMTP (Gmail SMTP will never work there); Brevo sends over HTTPS |
| AI assistant (optional) | Anthropic API key | Without it the assistant still works from the built-in help guide |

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
| `ANTHROPIC_API_KEY` | optional, from console.anthropic.com (leave empty to use the free guide mode) |

4. **Apply**. The first build takes about 5 minutes. Open the `onrender.com` link.

With `SEED_DEMO=true`, the Green Valley demo is created **only once**, when the database
is empty. Your real data is never overwritten. Demo password: `GreenValley-2026`.

## 4. Check it works

- `https://<your-app>.onrender.com/api/v1/health` returns `{"status":"ok"}`.
- Create an invite, wait 20 minutes (the app sleeps), then open the link: it should still work.
- In Render **Logs**, there should be no `WARNING: using SQLite on Render` line.

## Free-plan limits to know

- **Cold start:** after 15 idle minutes the first visit takes ~1 minute. Free uptime pingers
  (e.g. UptimeRobot every 10 minutes on `/api/v1/health`) keep it awake within Render's 750 free hours a month.
- **Uploaded photos** are stored on the app's disk, so on the free plan they disappear on restart.
  Text data in PostgreSQL is safe.
- **Neon free** suspends an idle database and wakes it in about a second. Nothing to do.

## AI assistant

The **Ask** button (bottom-right, in the workspace) answers questions such as "how do I
invite a resident?", "what's the status of my complaints?" or "mera nal kab theek hoga?".

- **No key (free):** answers from a built-in guide of Harbour's real workflows, plus the
  person's own data (their reports, jobs assigned to them; owners also see pending counts).
- **With `ANTHROPIC_API_KEY`:** Claude answers free-form questions in any language, using the
  same guide and data. Model: `ASSISTANT_MODEL` (default `claude-opus-5-5`). To lower cost, set
  `ASSISTANT_MODEL=claude-haiku-5-5`. If the API is unreachable, it falls back to the guide.
- Privacy: only data the asker can already see is used. Limited to 20 questions per 5 minutes per IP.
