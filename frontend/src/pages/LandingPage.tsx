import { useEffect, useRef, useState } from "react";
import type { Navigate } from "../App";
import { Brand } from "../components/Brand";
import { RouteLink } from "../components/RouteLink";
import { InviteLinkEntry } from "../components/InviteLinkEntry";
import { useAuth } from "../auth/AuthContext";

const requests = [
  {
    space: "North wing · 204",
    issue: "Tap running after use",
    category: "PLUMBING",
    status: "Assigned",
    statusTone: "teal",
    initials: "ML",
  },
  {
    space: "Ground floor · Lobby",
    issue: "Light above entry is out",
    category: "ELECTRICAL",
    status: "In progress",
    statusTone: "amber",
    initials: "JR",
  },
  {
    space: "West building · 3F",
    issue: "Window latch feels loose",
    category: "GENERAL",
    status: "New",
    statusTone: "slate",
    initials: "",
  },
];

const environments = [
  ["01", "Student housing"],
  ["02", "Residential"],
  ["03", "Commercial"],
  ["04", "Co-living"],
  ["05", "Hospitality"],
];

function Arrow({ diagonal = false }: { diagonal?: boolean }) {
  return (
    <svg
      aria-hidden="true"
      className="arrow-icon"
      viewBox="0 0 20 20"
      focusable="false"
    >
      {diagonal ? (
        <path d="M5 15 15 5M6 5h9v9" />
      ) : (
        <path d="M3 10h13m-5-5 5 5-5 5" />
      )}
    </svg>
  );
}

function ProductPreview() {
  return (
    <div className="preview-wrap">
      <div className="preview-caption">
        <span className="preview-caption-line" />
        <span>AN ILLUSTRATIVE HARBOUR VIEW</span>
      </div>
      <section className="product-preview" aria-label="Illustrative Harbour operations view">
        <aside className="preview-sidebar">
          <div className="preview-brand">
            <span className="mini-brand-mark" aria-hidden="true">H</span>
            <span>Harbour</span>
          </div>
          <span className="preview-org">NORTH HOUSE</span>
          <div className="preview-nav-item preview-nav-active">
            <span className="nav-square" aria-hidden="true" />
            Overview
          </div>
          <div className="preview-nav-item">
            <span className="nav-square nav-square-outline" aria-hidden="true" />
            Maintenance
            <span className="preview-count">3</span>
          </div>
          <div className="preview-nav-item">
            <span className="nav-square nav-square-outline" aria-hidden="true" />
            Spaces
          </div>
          <div className="preview-sidebar-bottom">
            <span className="preview-avatar">AM</span>
            <span><strong>Alex Morgan</strong><small>Property manager</small></span>
          </div>
        </aside>

        <div className="preview-main">
          <div className="preview-topbar">
            <span>WORKSPACE / OVERVIEW</span>
            <span className="preview-date">MONDAY, OCT 14</span>
          </div>
          <div className="preview-heading">
            <div>
              <span className="preview-property">NORTH HOUSE</span>
              <h2>Good morning, Alex</h2>
              <p>Here’s what needs your attention today.</p>
            </div>
            <span className="preview-icon-button" aria-hidden="true">···</span>
          </div>

          <div className="preview-summary" aria-label="Illustrative summary">
            <div>
              <span className="summary-label">OPEN REQUESTS</span>
              <strong>08</strong>
              <small>Across your property</small>
            </div>
            <div className="summary-spaces">
              <span className="summary-label">SHARED SPACES</span>
              <strong>12 <small>spaces</small></strong>
              <div className="space-bars" aria-hidden="true">
                <i /><i /><i /><i /><i /><i /><i /><i /><i /><i /><i /><i />
              </div>
            </div>
            <div className="summary-activity">
              <span className="summary-label">LATEST UPDATE</span>
              <strong>Request assigned</strong>
              <small>Room 204 · 18 min ago</small>
            </div>
          </div>

          <div className="preview-table-heading">
            <div>
              <strong>Maintenance requests</strong>
              <span>Illustrative sample</span>
            </div>
            <span className="preview-view-all">View all <Arrow diagonal /></span>
          </div>
          <div className="preview-requests">
            {requests.map((request) => (
              <div className="preview-request" key={request.space}>
                <div className="request-marker" aria-hidden="true" />
                <div className="request-copy">
                  <strong>{request.issue}</strong>
                  <span>{request.space} <i>·</i> {request.category}</span>
                </div>
                <span className={`request-status status-${request.statusTone}`}>
                  <i aria-hidden="true" />{request.status}
                </span>
                <span className="request-assignee" aria-label={request.initials ? `Assigned to ${request.initials}` : "Not yet assigned"}>
                  {request.initials || "—"}
                </span>
              </div>
            ))}
          </div>
        </div>
      </section>
    </div>
  );
}

export function LandingPage({ navigate }: { navigate: Navigate }) {
  const [menuOpen, setMenuOpen] = useState(false);
  const menuToggleRef = useRef<HTMLButtonElement>(null);
  const { status } = useAuth();
  const accountPath = status === "authenticated" ? "/app" : "/login";

  useEffect(() => {
    if (!menuOpen) return;
    function closeOnEscape(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setMenuOpen(false);
        menuToggleRef.current?.focus();
      }
    }
    document.addEventListener("keydown", closeOnEscape);
    return () => document.removeEventListener("keydown", closeOnEscape);
  }, [menuOpen]);

  function closeMenu() {
    setMenuOpen(false);
  }

  // "/#get-started" from the door pages: jump to the doors.
  useEffect(() => {
    if (window.location.hash === "#get-started") {
      document.getElementById("get-started")?.scrollIntoView?.({ block: "start" });
    }
  }, []);

  return (
    <div className="marketing-page">
      <a className="skip-link" href="#main-content">Skip to content</a>
      <header className="site-header">
        <div className="site-header-inner">
          <Brand navigate={navigate} />
          <button
            ref={menuToggleRef}
            className="menu-toggle"
            type="button"
            aria-label={menuOpen ? "Close navigation menu" : "Open navigation menu"}
            aria-expanded={menuOpen}
            aria-controls="primary-navigation"
            onClick={() => setMenuOpen((open) => !open)}
          >
            <span /><span />
          </button>
          <nav
            className={`site-navigation${menuOpen ? " navigation-open" : ""}`}
            id="primary-navigation"
            aria-label="Main navigation"
          >
            <a href="#platform" onClick={closeMenu}>Platform</a>
            <a href="#workflow" onClick={closeMenu}>How it works</a>
            <a href="#solutions" onClick={closeMenu}>For your spaces</a>
            <div className="mobile-nav-actions">
              <RouteLink to={accountPath} navigate={navigate} onClick={closeMenu} className="button button-quiet">
                {status === "authenticated" ? "My workspace" : "Log in"}
              </RouteLink>
              {status !== "authenticated" && (
                <RouteLink to="/register" navigate={navigate} onClick={closeMenu} className="button button-primary">
                  Create a workspace <Arrow />
                </RouteLink>
              )}
            </div>
          </nav>
          <div className="header-actions">
            <RouteLink to={accountPath} navigate={navigate} className="header-login">
              {status === "authenticated" ? "My workspace" : "Log in"}
            </RouteLink>
            {status !== "authenticated" && (
              <a href="#get-started" className="button button-primary header-cta">
                Get started <Arrow />
              </a>
            )}
          </div>
        </div>
      </header>

      <main id="main-content">
        <section className="hero-section">
          <div className="hero-copy">
            <span className="hero-kicker"><span /> THE OPERATING LAYER FOR YOUR PROPERTY</span>
            <h1>Every space.<br /><em>Running smoothly.</em></h1>
            <p className="hero-description">
              A clearer way to care for the places people live, work, and gather.
              Bring maintenance and the people behind it into one shared view.
            </p>
            <div className="hero-actions">
              <RouteLink to={status === "authenticated" ? "/app" : "/register"} navigate={navigate} className="button button-primary button-large">
                {status === "authenticated" ? "Open your workspace" : "Create your workspace"} <Arrow />
              </RouteLink>
              {status !== "authenticated" && (
                <a className="text-link" href="#get-started">
                  Who are you? Choose your door <Arrow diagonal />
                </a>
              )}
            </div>
            <div className="hero-footnote">
              <span className="footnote-rule" />
              <p>For the people who keep a place working.</p>
            </div>
          </div>
          <ProductPreview />
        </section>

        <section className="signal-strip" aria-label="Harbour platform principles">
          <span>One place to see the work</span>
          <i aria-hidden="true" />
          <span>Clear ownership, from report to resolution</span>
          <i aria-hidden="true" />
          <span>Built around your organization</span>
        </section>

        <section className="entry-section section-pad" id="get-started" aria-labelledby="entry-title">
          <div className="entry-intro">
            <p className="section-overline">GET STARTED</p>
            <h2 id="entry-title">Who are you?</h2>
            <p>
              Pick your door. Each one explains how you get in. Whichever you choose, Harbour opens
              the right workspace for your role.
            </p>
          </div>
          <div className="entry-grid entry-grid-doors">
            <article className="entry-card entry-card-primary">
              <span className="entry-step">Owner · Co-admin</span>
              <h3>I run an organization</h3>
              <p>
                Start a free trial for your building, hostel, co-living or office. You become its
                <strong> Owner</strong> and invite your managers.
              </p>
              <div className="entry-actions">
                <RouteLink to="/register" navigate={navigate} className="button button-primary">
                  Start free trial <Arrow />
                </RouteLink>
                <RouteLink to="/login?door=owner" navigate={navigate} className="button button-quiet">
                  Owner sign in
                </RouteLink>
              </div>
            </article>
            <article className="entry-card">
              <span className="entry-step">Manager · Staff</span>
              <h3>I work at one</h3>
              <p>
                Your owner or manager sends you an invitation link with your post and area. After
                that, sign in on your workspace’s own page.
              </p>
              <div className="entry-actions">
                <RouteLink to="/work" navigate={navigate} className="button button-quiet">
                  Open my workspace
                </RouteLink>
              </div>
              <InviteLinkEntry navigate={navigate} />
            </article>
            <article className="entry-card">
              <span className="entry-step">Resident · Member</span>
              <h3>I live or stay here</h3>
              <p>
                Got an invitation link? Open it. Got a join code from your building? Enter it and
                choose your flat; your manager approves you.
              </p>
              <div className="entry-actions">
                <RouteLink to="/join" navigate={navigate} className="button button-quiet">
                  I have a join code
                </RouteLink>
                <RouteLink to="/login?door=member" navigate={navigate} className="button button-quiet">
                  Sign in
                </RouteLink>
              </div>
            </article>
            <article className="entry-card">
              <span className="entry-step">Anyone on site</span>
              <h3>Report a problem</h3>
              <p>
                Scan the Harbour QR code in the room or on the equipment. No account needed. You get
                a ticket number to follow your report.
              </p>
              <div className="entry-actions">
                <RouteLink to="/track" navigate={navigate} className="button button-quiet">
                  Track my report
                </RouteLink>
              </div>
            </article>
          </div>
          <ol className="entry-hierarchy" aria-label="How roles work in Harbour">
            <li><strong>Owner</strong><span>Owns the workspace: plan, billing, backup owner, transfer, export and deletion. Invites co-admins and managers.</span></li>
            <li><strong>Co-admin</strong><span>Everything the owner does except billing and deletion. Invites managers.</span></li>
            <li><strong>Manager</strong><span>Runs their buildings. Invites staff (with post, area and team) and residents (with their flat); approves join codes.</span></li>
            <li><strong>Staff</strong><span>Works on jobs for their team, in their area.</span></li>
            <li><strong>Resident</strong><span>Reports issues, books spaces and reads notices for their flat and building.</span></li>
          </ol>
        </section>

        <section className="platform-section section-pad" id="platform">
          <div className="section-intro">
            <p className="section-overline">A BETTER WAY TO KEEP UP</p>
            <h2>Good operations are felt<br />in the details.</h2>
          </div>
          <div className="platform-story">
            <p className="large-copy">
              A dripping tap shouldn’t disappear into a message thread. Harbour
              gives a request a place, an owner, and a clear next step.
            </p>
            <div className="story-rule" />
            <p className="supporting-copy">
              Residents can raise an issue. Managers can assign it to the right
              staff member. Everyone with access can follow the work as it moves.
            </p>
            <a className="text-link" href="#workflow">See how the work moves <Arrow /></a>
          </div>
        </section>

        <section className="workflow-section" id="workflow">
          <div className="workflow-head">
            <div>
              <p className="section-overline">ONE CONNECTED WORKFLOW</p>
              <h2>From “something’s wrong”<br />to “that’s taken care of.”</h2>
            </div>
            <p>
              No mystery handoffs. A simple, shared progression keeps the
              request and its context together.
            </p>
          </div>
          <div className="workflow-steps">
            <article className="workflow-step">
              <span className="step-mark">01</span>
              <div className="step-graphic step-report" aria-hidden="true">
                <span className="paper-line line-wide" /><span className="paper-line" />
                <span className="paper-line line-short" /><span className="step-dot" />
              </div>
              <h3>Make it visible</h3>
              <p>A resident reports an issue with the place and details attached.</p>
              <span className="step-state">OPEN</span>
            </article>
            <article className="workflow-step">
              <span className="step-mark">02</span>
              <div className="step-graphic step-assign" aria-hidden="true">
                <span className="person-chip">AM</span><span className="connector" />
                <span className="task-chip"><i /> Assigned</span>
              </div>
              <h3>Give it an owner</h3>
              <p>A manager assigns the request to active staff in their organization.</p>
              <span className="step-state state-teal">ASSIGNED</span>
            </article>
            <article className="workflow-step">
              <span className="step-mark">03</span>
              <div className="step-graphic step-resolve" aria-hidden="true">
                <span className="resolve-line" /><span className="resolve-node" />
                <span className="resolve-line resolve-line-short" /><span className="resolve-check">✓</span>
              </div>
              <h3>Keep work moving</h3>
              <p>Staff update the status and add notes as the work progresses.</p>
              <span className="step-state state-green">COMPLETED</span>
            </article>
          </div>
          <p className="workflow-note">
            The preview above is illustrative. The maintenance workflow is available through Harbour’s API.
          </p>
        </section>

        <section className="spaces-section section-pad">
          <div className="spaces-visual" aria-label="Illustrative building section showing linked spaces">
            <div className="plan-header">
              <span>PROPERTY SECTION</span><span>NORTH HOUSE · SAMPLE</span>
            </div>
            <div className="building-plan" aria-hidden="true">
              <div className="plan-roof"><span /></div>
              <div className="plan-floor"><span className="room-label">LEVEL 03</span><i /><i /><i className="plan-space-active" /></div>
              <div className="plan-floor"><span className="room-label">LEVEL 02</span><i /><i className="plan-space-active"><b /></i><i /></div>
              <div className="plan-floor"><span className="room-label">LEVEL 01</span><i className="plan-shared" /><i /><i /></div>
              <div className="plan-base"><span /> SERVICE ENTRY</div>
              <div className="plan-route"><span /><span /><span /></div>
              <div className="plan-callout callout-top">REQUEST · 204</div>
              <div className="plan-callout callout-bottom">SHARED LOBBY</div>
            </div>
            <div className="plan-legend">
              <span><i className="legend-room" /> Spaces</span>
              <span><i className="legend-request" /> Requests in context</span>
            </div>
          </div>
          <div className="spaces-copy">
            <p className="section-overline">THE PLACE MATTERS</p>
            <h2>Work makes more sense<br />when you know where.</h2>
            <p>
              Rooms and assets belong to a real organization. Harbour keeps
              that context attached to maintenance work, so teams can act with
              a clearer picture of the place.
            </p>
            <a className="text-link" href="#solutions">Find your kind of space <Arrow /></a>
          </div>
        </section>

        <section className="solutions-section section-pad" id="solutions">
          <div className="solutions-heading">
            <p className="section-overline">A FLEXIBLE FOUNDATION</p>
            <h2>Different places.<br /><em>Shared essentials.</em></h2>
          </div>
          <div className="solutions-list">
            {environments.map(([number, name]) => (
              <div className="solution-row" key={name}>
                <span>{number}</span>
                <h3>{name}</h3>
                <span className="solution-note">A product direction, not a separate module</span>
                <Arrow diagonal />
              </div>
            ))}
            <p className="solutions-disclaimer">
              These are the environments Harbour is designed to serve. Specialized workflows are added as the platform grows.
            </p>
          </div>
        </section>

        <section className="closing-section">
          <div className="closing-grid" aria-hidden="true"><i /><i /><i /><i /><i /></div>
          <div className="closing-content">
            <p className="section-overline">A GOOD PLACE TO START</p>
            <h2>Bring the work<br />into view.</h2>
            <p>Create a new Harbour workspace for your property and team.</p>
            <RouteLink to={status === "authenticated" ? "/app" : "/register"} navigate={navigate} className="button button-light button-large">
              {status === "authenticated" ? "Open your workspace" : "Create a workspace"} <Arrow />
            </RouteLink>
            <span className="closing-note">Registration creates a new organization workspace.</span>
          </div>
          <div className="closing-mark" aria-hidden="true">
            <svg viewBox="0 0 160 160" focusable="false">
              <path d="M18 137V23h124v114M18 61h124M50 137V61m60 76V61M18 101h124" />
            </svg>
          </div>
        </section>
      </main>

      <footer className="site-footer">
        <Brand navigate={navigate} />
        <span>Spaces, running smoothly.</span>
        <div>
          <a href="#main-content">Back to top <Arrow diagonal /></a>
          <RouteLink to="/login" navigate={navigate}>Log in</RouteLink>
          <RouteLink to="/hq" navigate={navigate}>Harbour staff</RouteLink>
        </div>
      </footer>
    </div>
  );
}
