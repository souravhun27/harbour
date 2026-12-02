# Harbour Phase 6 design brief

## Surface

Responsive public marketing site, account access and new-organization registration, plus a minimal authenticated workspace shell. The public site communicates maintenance coordination without implying that this phase includes a maintenance dashboard or other unimplemented modules.

## Product facts

- Harbour provides organization-scoped identities, memberships, organization profiles, and maintenance APIs.
- Registration creates a new organization and its first `MANAGER`; this interface does not join an existing organization.
- Login exchanges credentials for a bearer token, then verifies the profile through `/auth/me`.
- An authenticated user may have multiple organization memberships; the protected shell displays the returned memberships and profile rather than assuming one.
- This frontend does not implement role-specific operational dashboards, booking, notifications, AI classification, QR workflows, uploads, analytics, invitations, or password reset.
- No customer logos, testimonials, usage figures, photography, or other proof assets were supplied.

## Design direction

**Harbour, the architectural operations studio.** Give the site the calm specificity of a place that is cared for: precise grids and plan-like linework, quiet warm surfaces, a distinctive editorial serif, compact technical labels, and a deep ink-and-teal palette. Keep the tone confident, practical, and human rather than presenting a generic property-tech template.

**Color tokens:** warm paper `#F7F6F2`, paper shade `#EFEEE8`, ink `#173436`, softened ink `#264548`, restrained teal `#36766D`, dark teal `#245E57`, muted text `#586968`, and fine borders `#DFDFD6`. Teal identifies active/product detail; it is not used as a substitute for status text.

**Typography:** editorial serif for prominent headlines, a clear sans-serif for body copy and controls, and monospaced micro-labels for operational context. No color or status is communicated by color alone.

**Original assets:** Harbour’s geometric H mark, architectural section illustration, status/workflow diagrams, and illustrative dashboard are CSS/SVG/UI artwork created for this surface. The illustrative preview is explicitly labeled and uses sample values; it is not connected to live property data.

## Information architecture

1. **Landing:** navigation; value proposition; labeled, illustrative maintenance overview; real maintenance workflow explanation; space-context illustration; supported property environments framed as intended fit rather than shipped niche modules; direct workspace-creation call to action.
2. **Sign in:** email/password form, password visibility control, API error feedback, and explicit link to new-workspace registration.
3. **Create workspace:** manager-only organization creation using the backend’s supported organization types and password length. Successful registration confirms creation, then asks the user to sign in because the API does not issue a token during registration.
4. **Protected workspace:** profile and active organization memberships returned by the API; account view; tab-scoped sign-out. Does not mimic a role-specific or maintenance dashboard.

## Interaction and accessibility

- Use semantic landmarks, a skip link, visible focus rings, keyboard-operable navigation and forms, associated field labels, inline validation descriptions, and announced error/status feedback.
- Provide a mobile menu with `aria-expanded`, a password show/hide button, and disabled/loading form actions to prevent duplicate submission.
- Keep content usable from 320px up; collapse the product illustration and workspace navigation instead of introducing page-level horizontal scrolling.
- Respect `prefers-reduced-motion`; transitions and the loading spinner are nonessential.
- Never render protected profile or organization data until the stored session has been verified through the API.
- Treat API validation and connection errors explicitly; don't claim authentication or registration succeeded before the server confirms it.

## References

The direction is informed by the restraint and product storytelling of Linear’s public design-refresh article, the dashboard information-hierarchy guidance from SaaSUI, and the spatial context in the Ebrus property-platform case study. These are references for hierarchy, clarity, and context—not source layouts or assets. Behance was inaccessible during the initial research pass, so the Ebrus case study could not be independently checked there.

## Known constraints

- Typography: Inter (UI), Newsreader (display serif) and DM Mono (labels) load from Google Fonts, with system fallbacks if they are unavailable.
- The login token remains accessible to same-origin JavaScript. It is held in `sessionStorage` for the current tab, not protected from an XSS event.
- The backend logout endpoint does not revoke its stateless JWT. This UI discards the saved token on sign-out.
- The API smoke script is intentionally restricted to an HTTP loopback host and creates a persistent development organization/account; it does not delete test records.
