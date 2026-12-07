# Running Harbour locally (Windows, `D:\PROJECTS\Harbour`)

Requirements: **Python 3.11 or newer** (Anaconda's 3.12 works) and **Node.js 20+**.

## 1. Backend API (port 8000) — terminal 1

```powershell
cd D:\PROJECTS\Harbour\backend
# first time only (or if you see "No module named pydantic_core._pydantic_core"):
#   Remove-Item -Recurse -Force .venv
#   C:\ProgramData\anaconda3\python.exe -m venv .venv
#   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m alembic upgrade head
# demo data: see "Demo data: Green Valley" below (only on an empty database)
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

## 2. Website (port 5173) — terminal 2

```powershell
cd D:\PROJECTS\Harbour\frontend
npm install        # first time only
npm.cmd run dev
```

Open http://127.0.0.1:5173. The dev server forwards `/api` to the backend on port 8000,
so the website and API share one address (no CORS setup needed). Keep both terminals open.

## Demo data: Green Valley (one clear story)

Your database holds the **Green Valley** demo. To start it fresh again (e.g. before showing it):

```powershell
cd D:\PROJECTS\Harbour\backend
Rename-Item harbour.db harbour.db.old-$(Get-Date -Format yyyyMMdd-HHmm)   # keep the old one
.\.venv\Scripts\python.exe -m alembic upgrade head      # creates a new, empty harbour.db
.\.venv\Scripts\python.exe scripts\seed_green_valley.py  # fills it and prints the join code, ticket and links
```

**Password for every account: `GreenValley-2026`**

| Who | Email | What they are |
|---|---|---|
| Harbour HQ (you) | hq@harbour.test | App owner; signs in at `/hq` with a phone code. Password: `DEMO_HQ_PASSWORD`, or the random one the seed prints once |
| Anita Sharma | owner@greenvalley.test | Owner of Green Valley |
| Vikram Rao | coadmin@greenvalley.test | Co-admin and backup owner |
| Priya Nair | manager.a@greenvalley.test | Manager, Tower A only |
| Arjun Mehta | manager.b@greenvalley.test | Manager, Tower B only |
| Ramesh Yadav | plumber@greenvalley.test | Technician, Plumbing team, Tower A |
| Suresh Patil | electrician@greenvalley.test | Technician, Electrical team; also works at Sunshine Hostel |
| Ananya Gupta | resident.a101@greenvalley.test | Resident, flat A-101 |
| Kabir Khan | resident.b201@greenvalley.test | Resident, flat B-201 |
| Meera Joshi | new.resident@greenvalley.test | Used the join code; waiting for Priya's approval |
| Meena Iyer | owner@sunshinehostel.test | Owner of the second workspace, Sunshine Hostel |

Workspace page: http://127.0.0.1:5173/w/green-valley · Rohan Das (invited.resident@greenvalley.test)
has a pending invitation for flat B-202. The old data is in `backend\harbour.db.before-green-valley`.

Automatic check of the whole story: `.\.venv\Scripts\python.exe -m pytest tests\test_demo_story.py -v`

## Sending invitation emails

Harbour only sends email when an email service is set in `backend\.env`. Without one, invites
still work: the app shows the link to copy and share. With Gmail (needs 2-step verification and an
**app password** from https://myaccount.google.com/apppasswords, not your normal password):

```
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USERNAME=yourname@gmail.com
SMTP_PASSWORD=your16letterapppassword
SMTP_FROM_EMAIL=Harbour <yourname@gmail.com>
PUBLIC_APP_BASE_URL=http://127.0.0.1:5173
```

Restart the backend, then test: `.\.venv\Scripts\python.exe scripts\send_test_email.py you@gmail.com`.
After each invite the Members page says whether the email was sent, failed, or isn't set up.

## Who is who, and how people join

The start page (http://127.0.0.1:5173) asks **"Who are you?"** and has four doors:

| Door | For | How they get in |
|---|---|---|
| I run an organization | Owner, co-admins | *Start free trial* creates a workspace (14-day trial); you become its **Owner**. |
| I work at one | Managers, staff | An invitation link, then the workspace's own page `/w/<workspace>` (or `/work` to find it). |
| I live or stay here | Residents | An invitation link, **or** a join code at `/join` (choose your flat; a manager approves). |
| Report a problem | Anyone on site | Scan a room/asset QR code; no account. A ticket number lets them follow it at `/track`. |

1. **Owner** – one per workspace: plan, billing, backup owner, export, deletion, ownership
   transfer. Invites co-admins and managers.
2. **Co-admin** – everything the owner does except billing, deletion and transfer. Invites managers.
3. **Manager** – runs their buildings (their *area*). Invites staff and residents inside that area,
   approves join requests, makes join codes, links residents to their flat.
4. **Staff** – works on jobs for their team, in their area.
5. **Resident** – reports issues (pre-filled with their flat), books spaces, reads notices.

Every invite says what the person gets when they accept:
* manager: position + working area (e.g. *Tower A only*),
* staff: post (Plumber, Technician…) + working area + team,
* resident: their flat (and name). "+ Add a resident" on the Members page is the quick way.

Nobody can hand out more than they have: a Tower A manager can only invite into Tower A, and a
staff invite from them gets Tower A even if no area is picked.

People in several workspaces see a **workspace picker** after signing in; the workspace's own
page (`/w/<workspace>`) opens that workspace straight away.

## Harbour HQ (you, the app owner) — `/hq`

HQ has its own door and its own session; the normal sign-in refuses HQ accounts.
Sign-in is two steps: password, then a 6-digit code from an authenticator app (Google
Authenticator, Microsoft Authenticator, 1Password…). The first time, `/hq` shows a QR code to
scan with your phone. Lost the phone? On the server:
`.\.venv\Scripts\python.exe scripts\reset_hq_two_step.py <your HQ email>`

HQ sees workspace names, plans and counts only (privacy wall). Sections: Overview,
Organizations (create a workspace + invite its owner, suspend/reactivate), **Plans & billing**
(set plan and payment status by hand, extend trials — no online payment yet), Operations,
Audit log, Settings. Inside a workspace only while its owner switches on support access.

## Room QR codes (public complaint form)

Managers generate a QR code per room or asset (*Room and asset QR codes*). Scanning it opens a
form at `/qr/<code>` where **anyone** can report a problem with name, phone/email and an optional
photo — no account needed. Reports land in the maintenance queue marked "via QR" and managers
are notified. Revoking a code disables its form immediately.

To test with a real phone on the same Wi-Fi:

1. Find your PC's IP (`ipconfig`, e.g. `192.168.1.20`).
2. In `backend\.env` set `PUBLIC_APP_BASE_URL=http://192.168.1.20:5173` and restart the backend
   (QR codes created afterwards contain that address).
3. Start the website with `npm.cmd run dev -- --host 0.0.0.0` and allow it through Windows Firewall.

## Production (Docker)

`docker compose up --build` serves the website and API together on port 8000
(`FRONTEND_DIST_DIR` makes the API serve the built site). Set `PUBLIC_APP_BASE_URL` to your
public address so QR codes point to it.

## Tests

```powershell
cd D:\PROJECTS\Harbour\backend;  .\.venv\Scripts\python.exe -m pytest -q
cd D:\PROJECTS\Harbour\frontend; npm test; npm run build
```

Invitation and password-reset emails are only sent when `RESEND_API_KEY` or `SMTP_HOST` is
configured. Without one, invite links are shown to the inviter in the app and password-reset
links are printed in the backend terminal.
