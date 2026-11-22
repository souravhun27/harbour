"""Update Harbour Capstone Presentation using python-pptx.
Updates all 10 slides natively in Harbour_Capstone_Presentation_NavyTeal.pptx:
- 5 User Roles (Platform Admin, Org Admin, Manager, Staff, Resident)
- Organisation Administrator Control Centre & MTTR Repair Analytics
- 4-Tab Resident Experience Management & Live Resident Preview
- Section-Wise Drag-and-Drop Navigation & Instant Sidebar Sync
- React ErrorBoundaries & Safe UI Fallbacks
- 375 Total Tests (288 Backend pytest + 87 Frontend vitest)
- Updated November 2026 milestone date
"""
import copy
from pathlib import Path
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor

SRC = Path("D:/Capstone/deliverables/Harbour_Capstone_Presentation_NavyTeal.pptx")
DST = Path("D:/Capstone/deliverables/Harbour_Capstone_Presentation_Updated.pptx")


def replace_text_in_paragraph(p, old_text, new_text):
    if old_text in p.text:
        # Try replacing in individual runs first to keep styles
        replaced = False
        for r in p.runs:
            if old_text in r.text:
                r.text = r.text.replace(old_text, new_text)
                replaced = True
        if not replaced and old_text in p.text:
            p.text = p.text.replace(old_text, new_text)


def process_shape(shape, replacements):
    if shape.has_text_frame:
        for p in shape.text_frame.paragraphs:
            for old_t, new_t in replacements.items():
                replace_text_in_paragraph(p, old_t, new_t)
    if shape.has_table:
        for row in shape.table.rows:
            for cell in row.cells:
                for p in cell.text_frame.paragraphs:
                    for old_t, new_t in replacements.items():
                        replace_text_in_paragraph(p, old_t, new_t)


def main():
    prs = Presentation(str(SRC))

    # =========================================================================
    # SLIDE 1: Title & Scope
    # =========================================================================
    s1 = prs.slides[0]
    s1_replacements = {
        "249 Backend + 69 Frontend tests": "288 Backend + 87 Frontend tests (375 total)",
        "15 October 2026": "20 November 2026",
        "Resident, Staff, Manager, Admin": "Platform, Org Admin, Manager, Staff, Resident",
        "Triage, assignments & audit trail": "Strict state machine, timers, hold notes & audit",
        "Announcements, notifications & hub": "4-Tab resident manager, live preview & DND",
    }
    for shp in s1.shapes:
        process_shape(shp, s1_replacements)

    # =========================================================================
    # SLIDE 4: Existing Solutions Table
    # =========================================================================
    s4 = prs.slides[3]
    s4_replacements = {
        "Unified organization-aware workspace for maintenance, bookings, info hub, QR codes, and analytics.":
            "Unified organization-aware workspace for maintenance, bookings, info hub, QR codes, executive control centre, and MTTR analytics."
    }
    for shp in s4.shapes:
        process_shape(shp, s4_replacements)

    # =========================================================================
    # SLIDE 5: Stakeholders & System Requirements
    # =========================================================================
    s5 = prs.slides[4]
    s5_replacements = {
        "Five distinct personas governed by strict tenant boundaries":
            "Six distinct personas governed by strict tenant boundaries",
        "Triage & assign maintenance; manage members & invitations; administer spaces, bookings, QR codes, announcements, info sections, dashboards, and org analytics/CSV exports.":
            "Triage & assign maintenance; manage members & invitations; configure 4-tab resident experience, live resident preview, space bookings, QR codes, announcements, and personal drag-and-drop dashboard.",
        "• Sliding-Window Rate Limiting (HTTP 429)":
            "• React ErrorBoundaries & Safe UI Fallbacks   • Sliding-Window Rate Limiting (HTTP 429)",
    }
    for shp in s5.shapes:
        process_shape(shp, s5_replacements)

    # Check if table exists on Slide 5 and update/add Organisation Administrator
    for shp in s5.shapes:
        if shp.has_table:
            tbl = shp.table
            # Look for manager row and update
            for row_idx, row in enumerate(tbl.rows):
                if len(row.cells) >= 3 and "Organization Manager" in row.cells[0].text:
                    # Update manager text
                    row.cells[2].text = (
                        "Triage & assign maintenance; manage members & invitations; "
                        "configure 4-tab resident experience, live resident preview, space bookings, "
                        "QR codes, announcements, and personal drag-and-drop dashboard."
                    )
                elif len(row.cells) >= 3 and "Platform Administrator" in row.cells[0].text:
                    # Update platform admin
                    row.cells[2].text = (
                        "Review cross-organization summaries, suspend/reactivate orgs & users, "
                        "inspect platform audit logs, invite new organization admins with secure token links, "
                        "and configure global flags."
                    )

    # =========================================================================
    # SLIDE 6: Capabilities (6 Cards)
    # =========================================================================
    s6 = prs.slides[5]
    s6_replacements = {
        "implemented across 17 repository phases": "implemented across 17+ repository phases",
        "Residents submit issues; managers triage priority (LOW–URGENT) and assign active staff; staff start, hold, resume, or complete work with an append-only status & note timeline.":
            "Residents submit issues; managers triage priority (LOW–URGENT) and assign active staff; staff start, hold, resume, or complete work with an append-only status & note timeline and resolution timers.",
        "Configurable Dashboards & Chat": "4-Tab Manager & Live Preview",
        "Publishable building profiles, contacts, and structured FAQ/policy sections; customizable role dashboard layouts; direct resident-to-manager organization conversations.":
            "4-tab resident customization engine: (A) Layout & Order, (B) 7 Resident Sections Directory, (C) Appearance & Presets, and (D) Live Resident Preview simulator with private draft vs. published state isolation.",
        "Deterministic Insights & Auth": "Executive Oversight & Analytics",
        "Role-scoped analytics (completion rate, resolution time, backlog comparisons) with formula-safe CSV exports; password reset tokens, token-version logout, and Docker/backup scripts.":
            "Organisation Admin Control Centre with 13 modular sections; real-time MTTR tracking (acknowledgment, assignment, active repair duration, total resolution); building performance and staff workload distribution.",
    }
    for shp in s6.shapes:
        process_shape(shp, s6_replacements)

    # =========================================================================
    # SLIDE 7: Architecture
    # =========================================================================
    s7 = prs.slides[6]
    s7_replacements = {
        "Resident   ·   Maintenance Staff   ·   Organization Manager   ·   Platform Administrator":
            "Resident   ·   Maintenance Staff   ·   Organization Manager   ·   Organisation Admin   ·   Platform Admin",
        "Role-Scoped Views (/app/resident, /staff, /manager, /platform)  ·  Typed API Client  ·  Tab SessionStorage Auth":
            "Role-Scoped Views (/app/resident, /staff, /manager, /admin-center, /platform)  ·  Section-Wise DND Builder  ·  React ErrorBoundary",
        "auth  |  maintenance  |  bookings  |  information  |  announcements  |  members/invitations  |  QR/files  |  experience  |  analytics  |  admin":
            "auth  |  maintenance  |  bookings  |  info  |  announcements  |  invitations  |  QR/files  |  experience  |  org_admin_center  |  analytics",
        "Server-Side Dependencies: get_current_user · require_organization_role · require_platform_admin · Sliding Rate Limiter":
            "Server Dependencies: get_current_user · require_organization_role · require_org_admin · require_platform_admin · Sliding Rate Limiter",
        "harbour.db · PRAGMA foreign_keys=1 · Composite FKs":
            "harbour.db · PRAGMA foreign_keys=1 · Composite FKs · CheckConstraints",
        "Multi-stage Dockerfile (non-root), Docker Compose, backup.py & restore.py.":
            "UI Resilience: Global React ErrorBoundary eliminates white screens. Deployment: Multi-stage Docker, backup.py & restore.py.",
    }
    for shp in s7.shapes:
        process_shape(shp, s7_replacements)

    # =========================================================================
    # SLIDE 8: Feasibility & Risks
    # =========================================================================
    s8 = prs.slides[7]
    s8_replacements = {
        "249 backend pytest tests, 69 frontend tests":
            "288 backend pytest tests, 87 frontend vitest tests (375 total tests)",
        "Broad 17-phase scope can dilute validation; no live user study yet.":
            "Unhandled component runtime exceptions or dynamic layout mismatches; broad multi-role scope.",
        "Prioritize core maintenance lifecycle & tenant security; conduct resident, staff, and manager walkthroughs and accessibility checks.":
            "Global React ErrorBoundary with recovery action; defensive fallback defaults; section-wise drag-and-drop navigation manager with full keyboard accessibility.",
    }
    for shp in s8.shapes:
        process_shape(shp, s8_replacements)

    # =========================================================================
    # SLIDE 9: Timeline & Milestones
    # =========================================================================
    s9 = prs.slides[8]
    s9_replacements = {
        "Project Timeline (Suggested 8-Week Plan)": "Project Timeline & Implemented Milestones",
        "Proposed validation and milestone baseline — adjust to supervisor review dates":
            "Phased engineering delivery across core operations, administration, experience, and hardening",
        "Exercise migrations, backup.py, restore.py, and clean Docker deployment.":
            "13-section Executive Control Centre, MTTR analytics, recurring problem room flags, and technician workload reports.",
        "Deliverable: Deploy & restore notes": "Deliverable: Org Admin Centre & MTTR",
        "Conduct usability and accessibility evaluation and fix priority issues.":
            "4-tab resident experience manager, live resident preview, presets, and section-wise drag-and-drop personal navigation.",
        "Deliverable: Revised UI & findings": "Deliverable: Experience & Personalization",
        "Consolidate test evidence, limitations, live demo, and final report.":
            "Integrate React ErrorBoundaries, consolidate 375 automated tests (288 backend + 87 frontend), live demo, and final report.",
        "Deliverable: Final submission package": "Deliverable: Final Verified Capstone",
    }
    for shp in s9.shapes:
        process_shape(shp, s9_replacements)

    # =========================================================================
    # SLIDE 10: Expected Outcomes & Evaluation
    # =========================================================================
    s10 = prs.slides[9]
    s10_replacements = {
        "Managers gain unified oversight of maintenance queues, shared-space bookings, QR assets, and deterministic analytics within strict tenant boundaries.":
            "Managers and Organisation Admins gain unified oversight of maintenance queues, shared-space bookings, QR assets, and deterministic MTTR repair analytics within strict tenant boundaries.",
        "Compare baseline vs. pilot workflows across median time to acknowledge and complete requests, reopened/overdue work, and booking utilization.":
            "Compare baseline vs. pilot workflows across median time to acknowledge, assign, and complete requests (MTTR), reopened/overdue work, and booking utilization.",
        "Evaluate keyboard navigation, responsive layouts (375px–1440px), error recovery paths, and participant satisfaction.":
            "Validate React ErrorBoundary recovery, defensive data fallbacks, full keyboard navigation (arrow key DND), responsive layouts (375px–1440px), and participant satisfaction.",
        "(1) Establish clean repeatable deployment  →  (2) Run automated suites (249 backend + 69 frontend tests)  →  (3) Complete tenant-boundary review  →  (4) Conduct stakeholder walkthroughs.":
            "(1) Establish clean repeatable deployment  →  (2) Run automated suites (288 backend + 87 frontend tests = 375 total)  →  (3) Complete tenant-boundary review  →  (4) Conduct stakeholder walkthroughs.",
    }
    for shp in s10.shapes:
        process_shape(shp, s10_replacements)

    prs.save(str(DST))
    print(f"[+] Successfully saved clean updated PPTX: {DST}")


if __name__ == '__main__':
    main()
