"""Step-by-step help content for Harbour Assistant.

Every step uses the exact menu, page and button names people see, per role,
so the assistant can walk someone through a task and the app can highlight
what to click. Text between ** ** is a UI label: the chat shows it as a chip
that opens that menu item or highlights that button on the page.

Role groups: "admin" (owner and co-admins, who use the Control Centre menu),
"manager", "staff" and "resident".
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.db.enums import MembershipRole


def role_group(role: MembershipRole) -> str:
    if role in (MembershipRole.OWNER, MembershipRole.ORGANIZATION_ADMIN):
        return "admin"
    return role.value.lower()


@dataclass(frozen=True)
class Guide:
    key: str
    title: str
    keywords: tuple[str, ...]
    steps: dict[str, tuple[str, ...]]  # role group -> steps
    links: dict[str, str] = field(default_factory=dict)  # role group -> page
    tip: str = ""

    def for_group(self, group: str) -> tuple[str, ...] | None:
        return self.steps.get(group)


REPORT_RESIDENT = (
    "Open **Room issues** in the menu.",
    "Click **New maintenance request**.",
    "Fill in **Request title** (e.g. \"Kitchen tap leaking\") and **Describe the issue**: what, where and since when.",
    "Click **Submit request**.",
    "Your request appears under **Your maintenance requests**. Click **View request** to see its timeline as it moves Open → Assigned → In progress → Completed.",
)

GUIDES: tuple[Guide, ...] = (
    Guide(
        "report",
        "Report a problem",
        ("report", "complaint", "issue", "problem", "broken", "leak", "repair", "fix", "maintenance",
         "not working", "kharab", "shikayat", "raise", "new request"),
        {
            "resident": REPORT_RESIDENT,
            "staff": (
                "Residents report problems from **Room issues** in their menu.",
                "Anyone can also scan the QR code stuck in a room or on equipment and report without signing in.",
                "New requests reach a manager or are routed to your team; you'll see yours under **Assigned work**.",
            ),
            "manager": (
                "Residents report from **Room issues**; visitors can scan a room's QR code.",
                "Every new request lands in your **Operations** queue under **Maintenance queue**.",
                "Click **Open** on a request to read it and assign it.",
            ),
            "admin": (
                "Residents report from **Room issues**; visitors can scan a room's QR code.",
                "See every request in **Maintenance & Complaints**. Use **Search complaints** to find one.",
                "Managers assign them from their **Operations** queue, or **Teams & Routing** sends them to a team automatically.",
            ),
        },
        {"resident": "/app/resident", "staff": "/app/staff", "manager": "/app/manager",
         "admin": "/app/org-admin?section=complaints"},
        tip="Add a clear title and the exact spot (e.g. \"A-101 kitchen sink\") so staff bring the right tools.",
    ),
    Guide(
        "track",
        "Check the status of requests",
        ("status", "track", "update", "progress", "my request", "my complaint", "when", "kab", "ticket",
         "history", "pending", "kab tak"),
        {
            "resident": (
                "Open **Room issues** in the menu.",
                "Find the request under **Your maintenance requests** (use **Search** for older ones).",
                "Click **View request**: the **Request timeline** shows every status change and who handled it.",
                "For a summary of everything you've reported, open **My request history**.",
            ),
            "staff": (
                "Open **Assigned work**.",
                "**Active work** lists jobs in progress; **Completed history** lists finished ones; **Team queue** shows jobs your team can pick up.",
                "Click **Open** on a job to see its details and **Request timeline**.",
            ),
            "manager": (
                "Open **Operations**.",
                "Filter the **Maintenance queue** by **Category** or use **Search**, then click **Apply filters**.",
                "Click **Open** on a request to see its **Assignment**, **Work notes** and **Request timeline**.",
            ),
            "admin": (
                "Open **Maintenance & Complaints** for every request in the workspace.",
                "Use **Search complaints** to find one by title or flat.",
                "**Repair History** shows completed repairs and how long they took.",
            ),
        },
        {"resident": "/app/resident", "staff": "/app/staff", "manager": "/app/manager",
         "admin": "/app/org-admin?section=complaints"},
    ),
    Guide(
        "assign",
        "Assign a job to staff",
        ("assign", "technician", "plumber", "electrician", "allot", "give job", "who will fix", "reassign"),
        {
            "manager": (
                "Open **Operations**.",
                "Click **Open** on the request in the **Maintenance queue**.",
                "In the **Assignment** section, choose the staff member and click **Assign to staff** (use **Review assignment** to change it).",
                "The technician sees it under **Assigned work** straight away.",
                "To assign automatically by category, set up teams in **Members and invitations** under **Teams & routing**.",
            ),
            "admin": (
                "Open **Teams & Routing**.",
                "Type a team name in **New team** and click **Create team**.",
                "Under the team, pick a **Category** and **Where**, then click **Add rule** so matching requests go to that team.",
                "Use **Add staff** to put technicians in the team, and tick **Auto-assign to the least-busy member** if you like.",
                "Click **Route waiting requests now** to send waiting requests to the right team.",
            ),
        },
        {"manager": "/app/manager", "admin": "/app/org-admin?section=teams"},
    ),
    Guide(
        "work",
        "Work on and complete a job",
        ("complete", "finish", "done", "close job", "start work", "work note", "hold", "my job", "jobs",
         "assigned to me", "kaam"),
        {
            "staff": (
                "Open **Assigned work** and stay on **Active work**.",
                "Click **Open** on the job.",
                "Under **Work actions**, click **Start work** when you begin (if shown).",
                "Add progress with **Add a work note** and **Add note**; attach a photo with **Add an attachment**.",
                "Waiting for parts? Click **Put on hold**. When it's fixed, click **Complete work**.",
            ),
            "manager": (
                "Staff progress jobs from **Assigned work** using **Start work**, **Add note** and **Complete work**.",
                "You can follow every step in **Operations** → **Open** → **Request timeline**.",
            ),
        },
        {"staff": "/app/staff", "manager": "/app/manager"},
    ),
    Guide(
        "invite",
        "Invite someone",
        ("invite", "invitation", "add member", "add a member", "add resident", "add a resident", "add staff",
         "new resident", "new member", "onboard", "link", "bulana", "jodna"),
        {
            "manager": (
                "Open **Members and invitations**.",
                "Under **Invite someone**, enter the **Email address** and, optionally, **Their name (optional)**.",
                "Pick the **Position** (resident, staff…) and, for a resident, their **Flat**.",
                "Click **Create invitation**.",
                "If email is set up they get it automatically; otherwise click **Copy link** and send it on WhatsApp or SMS.",
                "Follow it under **Pending and past invitations**, where you can **Resend** or **Revoke** it.",
            ),
            "admin": (
                "Open **Invite & join**.",
                "Under **Invite someone**, enter the **Email address** and, optionally, **Their name (optional)**.",
                "Pick the **Position** and, for a resident, their **Flat**, then click **Create invitation**.",
                "If email is set up they get it automatically; otherwise click **Copy link** and share it.",
                "Track it under **Pending and past invitations** (**Resend** or **Revoke**).",
                "To add another administrator, open **Owner & Co-admins** and click **+ Invite co-admin**.",
            ),
        },
        {"manager": "/app/members", "admin": "/app/members"},
        tip="Invitation links work for 7 days and only once.",
    ),
    Guide(
        "join",
        "Join codes and approving new residents",
        ("join", "join code", "approve", "approval", "waiting", "request to join", "code", "decline"),
        {
            "manager": (
                "Open **Members and invitations** and scroll to **Join codes for residents**.",
                "Choose the building in **For** and click **Create join code**.",
                "Share the code; residents enter it on the Harbour sign-in page under \"Join with a code\".",
                "New joiners appear under **Waiting for your approval**: click **Approve** or **Decline**.",
            ),
            "admin": (
                "Open **Invite & join** and scroll to **Join codes for residents**.",
                "Choose the building in **For** and click **Create join code**, then share the code.",
                "Approve new residents under **Waiting for your approval** with **Approve** or **Decline**.",
            ),
            "resident": (
                "Get the join code from your building office.",
                "On the Harbour sign-in page, click \"Join with a code\" and enter it with your flat and details.",
                "A manager approves you; then you can sign in and see your building.",
            ),
        },
        {"manager": "/app/members", "admin": "/app/members"},
    ),
    Guide(
        "invite-broken",
        "Invite link isn't working",
        ("invalid", "not valid", "expired", "invite link", "link not working", "not working", "doesn't work"),
        {
            group: (
                "Links stop working after 7 days, after they're used once, or when a newer link replaces them.",
                "Ask the person who invited you to click **Resend** in **Pending and past invitations**." if group == "resident"
                else "Open " + ("**Invite & join**" if group == "admin" else "**Members and invitations**")
                + " and find the person under **Pending and past invitations**.",
                "Click **Resend** to create a fresh link, then copy it or let the email go out.",
            )
            for group in ("admin", "manager", "staff", "resident")
        },
        {"manager": "/app/members", "admin": "/app/members"},
    ),
    Guide(
        "announce",
        "Post an announcement",
        ("announce", "announcement", "notice", "news", "circular", "update everyone", "water cut", "suchna"),
        {
            "manager": (
                "Open **Manage announcements**.",
                "Under **Create a draft**, type a **Title** and **Message**; tick **Pin this announcement in the feed** for important ones.",
                "Click **Preview** to check it, then **Save draft**.",
                "Under **Your announcements**, click **Publish**. Everyone gets a notification.",
            ),
            "admin": (
                "Open **Announcements** in the menu and click **Manage Announcements →**.",
                "Under **Create a draft**, add a **Title** and **Message**, then **Save draft**.",
                "Click **Publish** under **Your announcements**.",
            ),
            "resident": ("Open **Announcements** to read the latest notices; pinned ones stay at the top.",),
            "staff": ("Open **Announcements** to read the latest notices; pinned ones stay at the top.",),
        },
        {"manager": "/app/announcements/manage", "admin": "/app/announcements/manage",
         "resident": "/app/announcements", "staff": "/app/announcements"},
    ),
    Guide(
        "booking",
        "Book a common space",
        ("book", "booking", "reserve", "clubhouse", "gym", "slot", "hall", "party", "space"),
        {
            "resident": (
                "Open **Common rooms** (or **Bookings**) in the menu.",
                "Find the space, e.g. the Clubhouse, and click **Request a time**.",
                "Set **Starts**, **Ends** and **Attendees**; add a **Purpose (optional)**.",
                "Click **Check availability**, then **Request booking**.",
                "A manager confirms it; you can **Cancel request** any time before that.",
            ),
            "manager": (
                "Open **Spaces & bookings**.",
                "Booking requests show under each space: click **Confirm** or **Reject**.",
                "To add a space, fill in **Add a shared space** (**Space name**, **Capacity (optional)**, **Floor**) and click **Add space**.",
                "Use **Allow bookings** or **Pause bookings** to control each space.",
            ),
            "admin": (
                "**Bookings & Resources** shows every booking and its status.",
                "Managers confirm requests and add spaces in **Spaces & bookings**.",
            ),
            "staff": ("Open **Shared spaces** to see the common areas and their details.",),
        },
        {"resident": "/app/spaces", "manager": "/app/spaces", "staff": "/app/spaces",
         "admin": "/app/org-admin?section=bookings"},
    ),
    Guide(
        "qr",
        "QR codes for rooms and equipment",
        ("qr", "scan", "sticker", "print", "code for room"),
        {
            "manager": (
                "Open **Room and asset QR codes**.",
                "Under **Create a QR code**, choose the room or equipment and click **Generate QR code**.",
                "Click **View QR image**, then print it and stick it in that place.",
                "Anyone who scans it can report a problem there without signing in. **Revoke code** stops an old sticker working.",
            ),
            "admin": (
                "Click the button below to open **Room and asset QR codes**.",
                "Choose the room or equipment and click **Generate QR code**, then **View QR image** to print it.",
            ),
            "resident": ("Scan the QR sticker in a room or on equipment to report a problem there instantly.",),
            "staff": ("Residents and visitors can scan QR stickers to report problems; they reach your team's queue.",),
        },
        {"manager": "/app/qr-codes", "admin": "/app/qr-codes"},
    ),
    Guide(
        "buildings",
        "Set up towers, floors and flats",
        ("building", "tower", "floor", "flat", "room", "setup", "set up", "unit", "wing", "structure"),
        {
            "manager": (
                "Open **Buildings**.",
                "Click **Add Building**, enter the **Building Name** and click **Save Building**.",
                "Click **View Structure** on the building to add floors and flats.",
                "Link residents to their flat when you invite them (the **Flat** box).",
            ),
            "admin": (
                "**Buildings & Spaces** shows your towers, floors and flats at a glance.",
                "To add or change them, open the building manager with the button below and click **Add Building** or **View Structure**.",
            ),
            "resident": ("Open **Buildings** and click **View Structure** to see the towers and floors.",),
        },
        {"manager": "/app/buildings", "admin": "/app/buildings", "resident": "/app/buildings"},
    ),
    Guide(
        "messages",
        "Message the management",
        ("message", "chat", "contact", "talk", "ask manager", "baat"),
        {
            "resident": (
                "Open **Messages**.",
                "Under **Start a conversation**, add a **Subject** and your **Message**.",
                "Click **Send message**. Replies appear in **Your conversations**.",
            ),
            "manager": (
                "Open **Messages** to see **Resident conversations**.",
                "Open one, type your reply and click **Send reply**.",
                "Click **Mark resolved** when it's done.",
            ),
        },
        {"resident": "/app/messages", "manager": "/app/messages"},
        tip="For repairs, report a maintenance request instead so it gets assigned and tracked.",
    ),
    Guide(
        "information",
        "Building information and contacts",
        ("wifi", "wi-fi", "contact", "phone number", "office", "rules", "parking", "information", "info",
         "address", "emergency number"),
        {
            "resident": ("Open **Building information** for contacts, office hours, Wi-Fi, parking and house rules.",),
            "staff": ("Open **Building information** for contacts and building details.",),
            "manager": (
                "Open **Building information**.",
                "Fill in the **Building profile** (address, contacts, **Office hours**, **Wi-Fi instructions**, **Parking**…).",
                "Click **Save profile**. Residents see it straight away.",
            ),
        },
        {"resident": "/app/information", "staff": "/app/information", "manager": "/app/information"},
    ),
    Guide(
        "reports",
        "Reports and analytics",
        ("analytics", "report", "stats", "statistics", "performance", "how many", "export", "csv", "summary"),
        {
            "manager": (
                "Open **Analytics**.",
                "Pick a period such as **Last 30 days** and click **Apply**.",
                "Switch between **Overview**, **Maintenance**, **Staff & Workload** and **Spaces**; **Reports & Export** downloads the data.",
            ),
            "admin": (
                "Open **Reports & Analytics**.",
                "Review building performance, recurring problem rooms and staff workload.",
                "Click **Export** to download a spreadsheet (CSV) or data file (JSON).",
            ),
            "staff": ("Open **My work summary** and pick a period such as **Last 30 days**.",),
            "resident": ("Open **My request history** to see all your requests; **Export my requests** downloads them.",),
        },
        {"manager": "/app/analytics", "admin": "/app/org-admin?section=reports",
         "staff": "/app/analytics", "resident": "/app/analytics"},
    ),
    Guide(
        "password",
        "Change password or sign-in help",
        ("password", "login", "sign in", "forgot", "reset", "account", "change password"),
        {
            group: (
                "Open **My account**.",
                "Under **Change password**, type your current password and a new one (at least 12 characters).",
                "Click **Change password**. You stay signed in on this device.",
                "Forgot it? Sign out and use \"Forgot password?\" on the sign-in page.",
            )
            for group in ("admin", "manager", "staff", "resident")
        },
        {group: "/app/account" for group in ("admin", "manager", "staff", "resident")},
    ),
    Guide(
        "team",
        "Owner, co-admins and workspace settings",
        ("co-admin", "coadmin", "admin", "owner", "backup owner", "transfer", "settings", "workspace name"),
        {
            "admin": (
                "**Owner & Co-admins** lists who runs the workspace; click **+ Invite co-admin** to add one.",
                "**Organization Settings** changes the name, address and contact details (**Save Changes**).",
                "Owners only: **Owner Area** sets a **Backup owner**, transfers ownership, or exports the workspace.",
            ),
        },
        {"admin": "/app/org-admin?section=admins"},
    ),
    Guide(
        "dashboard",
        "Change what's on my dashboard",
        ("dashboard", "customize", "customise", "layout", "menu order", "hide section", "theme", "dark mode"),
        {
            group: (
                "Dashboards and menus are set up by the Harbour team for your workspace.",
                "To request a change, contact Harbour support.",
                "You can switch light or dark mode any time with the moon/sun button at the top right.",
            )
            for group in ("admin", "manager", "staff", "resident")
        },
    ),
    Guide(
        "email",
        "Emails aren't arriving",
        ("email", "mail", "not receiving", "didn't get", "inbox", "spam"),
        {
            group: (
                "Check the Spam folder first and mark Harbour emails as \"Not spam\".",
                "Invitation emails need the email service to be set up on the server; if it isn't, Harbour shows a link to copy instead.",
                "Managers can always click **Copy link** in **Pending and past invitations** and share it on WhatsApp.",
            )
            for group in ("admin", "manager", "staff", "resident")
        },
    ),
)


@dataclass(frozen=True)
class PageHelp:
    pattern: str  # regex on path + query
    title: str
    tip: dict[str, str]  # role group -> what you can do here
    starters: tuple[str, ...]


PAGES: tuple[PageHelp, ...] = (
    PageHelp(r"^/app/members", "Members and invitations",
             {"_": "Invite people, approve new residents and manage join codes here."},
             ("How do I invite a resident?", "How do join codes work?", "Invite link isn't working")),
    PageHelp(r"section=teams", "Teams & Routing",
             {"_": "Create teams and rules so complaints go to the right technicians automatically."},
             ("How do I assign jobs automatically?", "How do I add staff to a team?")),
    PageHelp(r"section=complaints|^/app/manager", "Maintenance",
             {"_": "Every maintenance request: open one to assign it and follow its timeline."},
             ("How do I assign a job?", "How do I find a request?", "What needs my attention?")),
    PageHelp(r"^/app/resident", "Room issues",
             {"_": "Report problems in your home and follow them until they're fixed."},
             ("How do I report a leak?", "What's the status of my complaints?")),
    PageHelp(r"^/app/staff", "Assigned work",
             {"_": "Your jobs: open one to start work, add notes and photos, and complete it."},
             ("What jobs are assigned to me?", "How do I complete a job?")),
    PageHelp(r"^/app/spaces", "Spaces & bookings",
             {"resident": "Book the clubhouse, gym and other shared spaces here.",
              "manager": "Add shared spaces and confirm or reject booking requests here.",
              "_": "Shared spaces and their bookings."},
             ("How do I book the clubhouse?", "How do bookings get confirmed?")),
    PageHelp(r"^/app/announcements/manage", "Manage announcements",
             {"_": "Write a notice, preview it, save it as a draft and publish it to everyone."},
             ("How do I post a notice?", "How do I pin an announcement?")),
    PageHelp(r"^/app/announcements", "Announcements",
             {"_": "The latest notices from your building; pinned ones stay on top."},
             ("How do I post a notice?",)),
    PageHelp(r"^/app/qr-codes", "QR codes",
             {"_": "Create QR stickers for rooms and equipment so anyone can report a problem by scanning."},
             ("How do QR codes work?", "How do I print a QR code?")),
    PageHelp(r"^/app/buildings|section=buildings", "Buildings",
             {"_": "Your towers, floors and flats."},
             ("How do I add a tower and flats?",)),
    PageHelp(r"^/app/messages", "Messages",
             {"_": "Conversations between residents and the management team."},
             ("How do I message the manager?",)),
    PageHelp(r"^/app/information", "Building information",
             {"_": "Contacts, office hours, Wi-Fi, parking and house rules for your building."},
             ("Where is the Wi-Fi password?", "How do I update building details?")),
    PageHelp(r"^/app/analytics|section=reports", "Reports",
             {"_": "Numbers and trends for the period you choose; you can export them too."},
             ("How do I export a report?",)),
    PageHelp(r"^/app/account", "My account",
             {"_": "Your profile and password."},
             ("How do I change my password?",)),
    PageHelp(r"section=admins|section=owner|section=settings", "Workspace administration",
             {"_": "Owners and co-admins manage administrators, settings and ownership here."},
             ("How do I add a co-admin?", "What is a backup owner?")),
)

DEFAULT_STARTERS = {
    "admin": ("What needs my attention?", "How do I invite a resident?", "How do I route complaints to teams?"),
    "manager": ("How do I assign a job?", "How do I invite a resident?", "How do I post a notice?"),
    "staff": ("What jobs are assigned to me?", "How do I complete a job?", "How do I add a photo?"),
    "resident": ("What's the status of my complaints?", "How do I report a leak?", "How do I book the clubhouse?"),
}


def page_help(page: str | None, group: str) -> tuple[PageHelp, str] | None:
    if not page:
        return None
    for item in PAGES:
        if re.search(item.pattern, page):
            return item, item.tip.get(group) or item.tip.get("_", "")
    return None


_WORD = re.compile(r"[a-z0-9]+")


def match(question: str, group: str, limit: int = 3) -> list[Guide]:
    text = question.lower()
    words = set(_WORD.findall(text))
    scored: list[tuple[int, int, Guide]] = []
    for index, guide in enumerate(GUIDES):
        if guide.for_group(group) is None:
            continue
        score = 0
        for keyword in guide.keywords:
            if " " in keyword:
                score += 5 if keyword in text else 0
            elif keyword in words or any(w.startswith(keyword) for w in words if len(keyword) > 4):
                score += 2
        if score:
            scored.append((score, -index, guide))
    scored.sort(reverse=True)
    return [guide for _, _, guide in scored[:limit]]


def guide_text_for_prompt(group: str) -> str:
    """The whole guide for one role, for the AI system prompt."""
    blocks = []
    for guide in GUIDES:
        steps = guide.for_group(group)
        if not steps:
            continue
        numbered = "\n".join(f"  {i}. {step}" for i, step in enumerate(steps, 1))
        page = f" (page: {guide.links[group]})" if group in guide.links else ""
        blocks.append(f"- {guide.title}{page}\n{numbered}")
    return "\n".join(blocks)
