"""Update Harbour Capstone Milestone Presentation PPTX.
Updates all 10 slides in Harbour_Capstone_Presentation_NavyTeal.pptx
with new capabilities:
- 5 User Roles (Platform Admin, Org Admin, Manager, Staff, Resident)
- Organisation Administrator Control Centre & MTTR Repair Analytics
- 4-Tab Resident Experience Management & Live Resident Preview
- Section-Wise Drag-and-Drop Navigation & Instant Sidebar Sync
- React ErrorBoundaries & Safe UI Fallbacks
- 375 Total Tests (288 Backend pytest + 87 Frontend vitest)
- Updated November 2026 milestone date
"""
import copy
import re
import shutil
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

NS = {
    'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
    'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships',
    'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
}

# Register namespaces so serialization preserves 'a:' and 'p:' prefixes
for prefix, uri in NS.items():
    ET.register_namespace(prefix, uri)


def update_deck(src_pptx: Path, dst_pptx: Path):
    temp_dir = Path("d:/Capstone/.tmp_pptx")
    if temp_dir.exists():
        shutil.rmtree(temp_dir)
    temp_dir.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(src_pptx, 'r') as zin:
        zin.extractall(temp_dir)

    # Helper to set text of an element
    def set_t(elem, text):
        elem.text = text

    # =========================================================================
    # SLIDE 1: Title Slide
    # =========================================================================
    s1_path = temp_dir / 'ppt' / 'slides' / 'slide1.xml'
    s1_tree = ET.parse(s1_path)
    s1_root = s1_tree.getroot()

    for t in s1_root.iter(f"{{{NS['a']}}}t"):
        if t.text:
            if '249 Backend + 69 Frontend tests' in t.text:
                t.text = '  288 Backend + 87 Frontend tests (375 total)'
            elif '15 October 2026' in t.text:
                t.text = '20 November 2026'
            elif 'Resident, Staff, Manager, Admin' in t.text:
                t.text = '  Platform, Org Admin, Manager, Staff, Resident'
            elif 'Triage, assignments & audit trail' in t.text:
                t.text = '  Strict state machine, timers, hold notes & audit'
            elif 'Announcements, notifications & hub' in t.text:
                t.text = '  4-Tab resident manager, live preview & DND'
    s1_tree.write(s1_path, encoding='utf-8', xml_declaration=True)

    # =========================================================================
    # SLIDE 4: Existing Solutions Table
    # =========================================================================
    s4_path = temp_dir / 'ppt' / 'slides' / 'slide4.xml'
    s4_tree = ET.parse(s4_path)
    s4_root = s4_tree.getroot()

    for t in s4_root.iter(f"{{{NS['a']}}}t"):
        if t.text and 'Unified organization-aware workspace for maintenance' in t.text:
            t.text = 'Unified organization-aware workspace for maintenance, bookings, info hub, QR codes, executive control centre, and MTTR analytics.'
    s4_tree.write(s4_path, encoding='utf-8', xml_declaration=True)

    # =========================================================================
    # SLIDE 5: Stakeholders & System Requirements
    # =========================================================================
    s5_path = temp_dir / 'ppt' / 'slides' / 'slide5.xml'
    s5_tree = ET.parse(s5_path)
    s5_root = s5_tree.getroot()

    for t in s5_root.iter(f"{{{NS['a']}}}t"):
        if t.text:
            if 'Five distinct personas' in t.text:
                t.text = 'Six distinct personas governed by strict tenant boundaries and non-functional guardrails'
            elif 'Triage & assign maintenance; manage members' in t.text:
                t.text = 'Triage & assign maintenance; manage members & invitations; configure 4-tab resident experience, live resident preview, space bookings, QR codes, announcements, and personal drag-and-drop dashboard.'
            elif 'X-Request-ID & Security Headers' in t.text:
                t.text = '• React ErrorBoundaries & Safe UI Fallbacks   • Sliding-Window Rate Limiting (HTTP 429)   • MIME Signature & Size Upload Checks   • X-Request-ID & Security Headers'

    # Add Organisation Administrator row to table in slide 5
    tbl = s5_root.find(f".//{{{NS['a']}}}tbl")
    if tbl is not None:
        rows = tbl.findall(f"{{{NS['a']}}}tr")
        if len(rows) >= 5:
            # Clone row 3 (Manager) to create Org Admin row
            org_admin_row = copy.deepcopy(rows[3])
            t_elems = list(org_admin_row.iter(f"{{{NS['a']}}}t"))
            if len(t_elems) >= 3:
                t_elems[0].text = 'Organisation Administrator'
                t_elems[1].text = 'ORGANIZATION_ADMIN (Org Member)'
                t_elems[2].text = 'Executive Control Centre: oversee people directory, building performance breakdown, MTTR repair analytics (time to acknowledge/assign/resolve), top recurring problem rooms, and CSV/JSON reporting exports.'
            # Insert after Manager (index 4)
            tbl.insert(4, org_admin_row)

    s5_tree.write(s5_path, encoding='utf-8', xml_declaration=True)

    # =========================================================================
    # SLIDE 6: Capabilities
    # =========================================================================
    s6_path = temp_dir / 'ppt' / 'slides' / 'slide6.xml'
    s6_tree = ET.parse(s6_path)
    s6_root = s6_tree.getroot()

    for t in s6_root.iter(f"{{{NS['a']}}}t"):
        if t.text:
            if 'implemented across 17 repository phases' in t.text:
                t.text = 'A shared, organization-scoped operational workspace implemented across 17+ repository phases'
            elif 'append-only status & note timeline.' in t.text:
                t.text = 'Residents submit issues; managers triage priority (LOW–URGENT) and assign active staff; staff start, hold, resume, or complete work with an append-only status & note timeline and resolution timers.'
            elif 'Configurable Dashboards & Chat' in t.text:
                t.text = '4-Tab Manager & Live Preview'
            elif 'Publishable building profiles, contacts, and structured FAQ/policy sections' in t.text:
                t.text = '4-tab resident customization engine: (A) Layout & Order, (B) 7 Resident Sections Directory, (C) Appearance & Presets, and (D) Live Resident Preview simulator with private draft vs. published state isolation.'
            elif 'Deterministic Insights & Auth' in t.text:
                t.text = 'Executive Oversight & Analytics'
            elif 'Role-scoped analytics (completion rate, resolution time, backlog comparisons)' in t.text:
                t.text = 'Organisation Admin Control Centre with 13 modular sections; real-time MTTR tracking (acknowledgment, assignment, active repair duration, total resolution); building performance and staff workload distribution.'

    s6_tree.write(s6_path, encoding='utf-8', xml_declaration=True)

    # =========================================================================
    # SLIDE 7: System Architecture Diagram
    # =========================================================================
    s7_path = temp_dir / 'ppt' / 'slides' / 'slide7.xml'
    s7_tree = ET.parse(s7_path)
    s7_root = s7_tree.getroot()

    for t in s7_root.iter(f"{{{NS['a']}}}t"):
        if t.text:
            if 'Resident   ·   Maintenance Staff   ·   Organization Manager   ·   Platform Administrator' in t.text:
                t.text = 'Resident   ·   Maintenance Staff   ·   Organization Manager   ·   Organisation Admin   ·   Platform Admin'
            elif 'Role-Scoped Views (/app/resident, /staff, /manager, /platform)' in t.text:
                t.text = 'Role-Scoped Views (/app/resident, /staff, /manager, /admin-center, /platform)  ·  Section-Wise DND Builder  ·  React ErrorBoundary'
            elif 'auth  |  maintenance  |  bookings  |  information  |  announcements  |  members/invitations  |  QR/files  |  experience  |  analytics  |  admin' in t.text:
                t.text = 'auth  |  maintenance  |  bookings  |  info  |  announcements  |  invitations  |  QR/files  |  experience  |  org_admin_center  |  analytics'
            elif 'Server-Side Dependencies: get_current_user · require_organization_role · require_platform_admin' in t.text:
                t.text = 'Server Dependencies: get_current_user · require_organization_role · require_org_admin · require_platform_admin · Sliding Rate Limiter'
            elif 'harbour.db · PRAGMA foreign_keys=1 · Composite FKs' in t.text:
                t.text = 'harbour.db · PRAGMA foreign_keys=1 · Composite FKs · CheckConstraints'
            elif 'Multi-stage Dockerfile (non-root), Docker Compose, backup.py & restore.py.' in t.text:
                t.text = 'UI Resilience: Global React ErrorBoundary eliminates white screens. Deployment: Multi-stage Docker, backup.py & restore.py.'

    s7_tree.write(s7_path, encoding='utf-8', xml_declaration=True)

    # =========================================================================
    # SLIDE 8: Feasibility, Risks & Mitigations
    # =========================================================================
    s8_path = temp_dir / 'ppt' / 'slides' / 'slide8.xml'
    s8_tree = ET.parse(s8_path)
    s8_root = s8_tree.getroot()

    for t in s8_root.iter(f"{{{NS['a']}}}t"):
        if t.text:
            if '249 backend pytest tests, 69 frontend tests' in t.text:
                t.text = 'Coherent React/FastAPI implementation with Alembic migrations, 288 backend pytest tests, 87 frontend vitest tests (375 total tests), container files, and backup/restore scripts.'
            elif 'Broad 17-phase scope can dilute validation' in t.text:
                t.text = 'Unhandled component runtime exceptions or dynamic layout mismatches; broad multi-role scope.'
            elif 'Prioritize core maintenance lifecycle & tenant security' in t.text:
                t.text = 'Global React ErrorBoundary with recovery action; defensive fallback defaults; section-wise drag-and-drop navigation manager with full keyboard accessibility.'

    s8_tree.write(s8_path, encoding='utf-8', xml_declaration=True)

    # =========================================================================
    # SLIDE 9: Project Timeline & Milestones
    # =========================================================================
    s9_path = temp_dir / 'ppt' / 'slides' / 'slide9.xml'
    s9_tree = ET.parse(s9_path)
    s9_root = s9_tree.getroot()

    for t in s9_root.iter(f"{{{NS['a']}}}t"):
        if t.text:
            if 'Project Timeline (Suggested 8-Week Plan)' in t.text:
                t.text = 'Project Timeline & Implemented Milestones'
            elif 'Proposed validation and milestone baseline — adjust to supervisor review dates' in t.text:
                t.text = 'Phased engineering delivery across core operations, administration, experience, and hardening'
            elif 'Exercise migrations, backup.py, restore.py, and clean Docker deployment.' in t.text:
                t.text = '13-section Executive Control Centre, MTTR analytics, recurring problem room flags, and technician workload reports.'
            elif 'Deploy & restore notes' in t.text:
                t.text = 'Org Admin Centre & MTTR'
            elif 'Conduct usability and accessibility evaluation and fix priority issues.' in t.text:
                t.text = '4-tab resident experience manager, live resident preview, presets, and section-wise drag-and-drop personal navigation.'
            elif 'Revised UI & findings' in t.text:
                t.text = 'Experience & Personalization'
            elif 'Consolidate test evidence, limitations, live demo, and final report.' in t.text:
                t.text = 'Integrate React ErrorBoundaries, consolidate 375 automated tests (288 backend + 87 frontend), live demo, and final report.'
            elif 'Final submission package' in t.text:
                t.text = 'Final Verified Capstone'

    s9_tree.write(s9_path, encoding='utf-8', xml_declaration=True)

    # =========================================================================
    # SLIDE 10: Expected Outcomes & Evaluation Plan
    # =========================================================================
    s10_path = temp_dir / 'ppt' / 'slides' / 'slide10.xml'
    s10_tree = ET.parse(s10_path)
    s10_root = s10_tree.getroot()

    for t in s10_root.iter(f"{{{NS['a']}}}t"):
        if t.text:
            if 'Managers gain unified oversight of maintenance queues' in t.text:
                t.text = 'Managers and Organisation Admins gain unified oversight of maintenance queues, shared-space bookings, QR assets, and deterministic MTTR repair analytics within strict tenant boundaries.'
            elif 'Compare baseline vs. pilot workflows across median time to acknowledge' in t.text:
                t.text = 'Compare baseline vs. pilot workflows across median time to acknowledge, assign, and complete requests (MTTR), reopened/overdue work, and booking utilization.'
            elif 'Evaluate keyboard navigation, responsive layouts (375px–1440px)' in t.text:
                t.text = 'Validate React ErrorBoundary recovery, defensive data fallbacks, full keyboard navigation (arrow key DND), responsive layouts (375px–1440px), and participant satisfaction.'
            elif '249 backend + 69 frontend tests' in t.text:
                t.text = '(1) Establish clean repeatable deployment  →  (2) Run automated suites (288 backend + 87 frontend tests = 375 total)  →  (3) Complete tenant-boundary review  →  (4) Conduct stakeholder walkthroughs.'

    s10_tree.write(s10_path, encoding='utf-8', xml_declaration=True)

    # Re-pack into output PPTX
    dst_pptx.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dst_pptx, 'w', compression=zipfile.ZIP_DEFLATED) as zout:
        for f in temp_dir.rglob('*'):
            if f.is_file():
                arcname = f.relative_to(temp_dir).as_posix()
                zout.write(f, arcname)

    shutil.rmtree(temp_dir)
    print(f"[+] Successfully generated updated presentation: {dst_pptx}")


if __name__ == '__main__':
    src = Path("d:/Capstone/deliverables/Harbour_Capstone_Presentation_NavyTeal.pptx")
    dst = Path("d:/Capstone/deliverables/Harbour_Capstone_Presentation_Updated.pptx")
    update_deck(src, dst)
