# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- Residents report maintenance problems and use spaces within their organization.
- Staff handle maintenance requests assigned to their active organization membership.
- Organization managers oversee maintenance and organization members.
- Platform administrators manage organization lifecycle, but their platform role alone does not grant organization operations access.

## Product Purpose

Harbour is a building and space operations platform. It gives property organizations a shared place to coordinate maintenance and, as capabilities are added, other space operations. Success means that residents can report issues clearly and the people responsible can understand and progress that work with organization boundaries preserved.

## Positioning

Harbour is designed for multiple property contexts—including student housing, residential, commercial, co-living, and hospitality—while using shared organization-scoped operations rather than claiming that each context already has a separate, complete product module.

## Operating Context

Harbour runs organization-scoped workspaces (societies, hostels, offices) with an owner and co-admins, managers, maintenance staff and residents. Members join by invitation link or by join code with manager approval. Harbour HQ (the platform team) manages workspaces, plans and each workspace's dashboard layout behind a privacy wall.

## Capabilities

- Maintenance: residents report problems (also by scanning room/asset QR codes without an account), managers assign or teams route them automatically, staff progress them with notes and photos; full status timeline.
- People: invitations (email via Brevo, or copy-the-link), join codes with approval, positions, teams and routing rules, areas per manager.
- Spaces: shared spaces with booking requests and confirmation.
- Communication: announcements with pinning, resident–management messages, in-app notifications and update emails.
- Buildings: towers, floors, flats and common areas; building information and contacts.
- Insights: analytics and exports for managers and owners; personal summaries for staff and residents.
- Harbour Assistant: a step-by-step in-app guide that knows each role's menus and the current page; optional free AI (Google Gemini or Groq).
- Installable as a phone app (PWA); light and dark themes; works from 320px wide.

## Demo deployment

Built to run for free: Render (app), Neon (PostgreSQL, also stores uploaded files), Brevo (email). See DEPLOY_FREE.md.

## Brand Commitments

- Product name: Harbour.
- Brand line: “Spaces, Running Smoothly.”
- Phase 6 direction: premium architectural/editorial SaaS, warm light surfaces with deep ink and restrained teal, original geometric mark, responsive and accessible.
- No existing customer logos, testimonials, adoption figures, or external brand assets were supplied.

## Evidence on Hand

Repository source, README setup and API documentation, backend request/response schemas, and isolated backend tests are available. No verified customer stories, commercial claims, metrics, photography, or brand assets are available; do not fabricate them.

## Product Principles

- Tenant boundaries and current backend authorization are authoritative.
- Explain real workflows without presenting planned capabilities as shipped.
- Keep the experience clear to residents and operationally credible to managers and staff.
- Extend across property types without pretending their niche-specific modules already exist.

## Accessibility & Inclusion

Phase 6 requires semantic HTML, keyboard-operable controls, visible focus states, readable contrast, responsive mobile layouts, accessible validation feedback, and reduced-motion support.
