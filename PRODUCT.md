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

The current backend foundation supports organizations, users and memberships, rooms, assets, maintenance requests, assignments, work notes, status history, and organization settings. Maintenance visibility and actions depend on organization membership and role. Registration currently creates a new organization and initial membership; there is no invitation or join-existing-organization flow.

## Capabilities and Constraints

- Phases 1–5 provide a FastAPI backend with health, authentication, organization, and maintenance APIs.
- Authentication uses bearer JWT access tokens; `/auth/me` returns the authenticated user's profile and memberships; `/auth/logout` is a client-discard contract and does not revoke a token.
- Public registration requires full name, email, password, organization name, organization type, and membership role, and creates a new organization. Phase 6 frontend registration will offer only the manager-created-organization path.
- No booking API, notifications, AI diagnosis, file uploads, analytics, or role-specific dashboard UIs are currently part of the shipped capabilities.
- Browser clients cannot securely protect a bearer token from same-origin script execution; the Phase 6 client is expected to limit persistence and validate a stored token through `/auth/me`.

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
