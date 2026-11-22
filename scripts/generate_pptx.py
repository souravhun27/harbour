"""Harbour Capstone Presentation Generator.
Generates an enterprise-ready PowerPoint (.pptx) deck for the Harbour project.
Requires python-pptx: pip install python-pptx
"""
import sys
from pathlib import Path

try:
    from pptx import Presentation
    from pptx.util import Inches, Pt
    from pptx.enum.text import PP_ALIGN
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
except ImportError:
    print("\n[!] 'python-pptx' is required to generate the PPTX file.")
    print("    Run: pip install python-pptx")
    print("    Then run: python scripts/generate_pptx.py\n")
    sys.exit(1)


# Brand Color Tokens
INK = RGBColor(23, 52, 54)        # #173436 - Primary brand ink
TEAL = RGBColor(40, 75, 61)       # #284b3d - Architectural teal
GOLD = RGBColor(194, 157, 56)     # #c29d38 - Warm accent gold
CREAM = RGBColor(247, 246, 242)   # #f7f6f2 - Warm paper background
WHITE = RGBColor(255, 255, 255)
MUTED = RGBColor(90, 90, 82)      # #5a5a52 - Secondary muted gray


def create_deck(output_path: Path):
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank_layout = prs.slide_layouts[6]

    def set_slide_background(slide, color):
        bg = slide.background
        fill = bg.fill
        fill.solid()
        fill.fore_color.rgb = color

    def add_header(slide, title_text, category_text):
        # Header banner text box
        header_box = slide.shapes.add_textbox(Inches(0.8), Inches(0.5), Inches(11.7), Inches(1.1))
        tf = header_box.text_frame
        tf.word_wrap = True
        tf.margin_left = tf.margin_top = tf.margin_right = tf.margin_bottom = 0

        p_cat = tf.paragraphs[0]
        p_cat.text = f"HARBOUR · {category_text.upper()}"
        p_cat.font.size = Pt(11)
        p_cat.font.bold = True
        p_cat.font.color.rgb = TEAL

        p_title = tf.add_paragraph()
        p_title.text = title_text
        p_title.font.size = Pt(26)
        p_title.font.bold = True
        p_title.font.color.rgb = INK

    def add_card(slide, left, top, width, height, title, text, pill=None, bullets=None):
        shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, left, top, width, height)
        shape.fill.solid()
        shape.fill.fore_color.rgb = WHITE
        shape.line.color.rgb = RGBColor(223, 223, 214)
        shape.line.width = Pt(1)

        tf = shape.text_frame
        tf.word_wrap = True
        tf.margin_left = Inches(0.3)
        tf.margin_right = Inches(0.3)
        tf.margin_top = Inches(0.3)
        tf.margin_bottom = Inches(0.3)

        if pill:
            p_pill = tf.paragraphs[0]
            p_pill.text = pill.upper()
            p_pill.font.size = Pt(9)
            p_pill.font.bold = True
            p_pill.font.color.rgb = TEAL
            p_title = tf.add_paragraph()
        else:
            p_title = tf.paragraphs[0]

        p_title.text = title
        p_title.font.size = Pt(17)
        p_title.font.bold = True
        p_title.font.color.rgb = INK

        if text:
            p_body = tf.add_paragraph()
            p_body.text = text
            p_body.font.size = Pt(12)
            p_body.font.color.rgb = MUTED

        if bullets:
            for b in bullets:
                p_b = tf.add_paragraph()
                p_b.text = f"• {b}"
                p_b.font.size = Pt(11)
                p_b.font.color.rgb = INK

        return shape

    # ==========================================
    # SLIDE 1: Title Slide
    # ==========================================
    s1 = prs.slides.add_slide(blank_layout)
    set_slide_background(s1, CREAM)
    
    # Title Box
    tbox = s1.shapes.add_textbox(Inches(1.5), Inches(1.8), Inches(10.3), Inches(3.8))
    tf1 = tbox.text_frame
    tf1.word_wrap = True
    
    p = tf1.paragraphs[0]
    p.text = "HARBOUR"
    p.alignment = PP_ALIGN.CENTER
    p.font.size = Pt(36)
    p.font.bold = True
    p.font.color.rgb = TEAL

    p2 = tf1.add_paragraph()
    p2.text = "Building & Space Operations Platform"
    p2.alignment = PP_ALIGN.CENTER
    p2.font.size = Pt(40)
    p2.font.bold = True
    p2.font.color.rgb = INK

    p3 = tf1.add_paragraph()
    p3.text = "An enterprise-grade, multi-tenant SaaS application streamlining facility maintenance, staff execution, and resident experience governance."
    p3.alignment = PP_ALIGN.CENTER
    p3.font.size = Pt(16)
    p3.font.color.rgb = MUTED

    p4 = tf1.add_paragraph()
    p4.text = "Capstone Project Presentation · FastAPI | React | SQLAlchemy | TypeScript"
    p4.alignment = PP_ALIGN.CENTER
    p4.font.size = Pt(13)
    p4.font.bold = True
    p4.font.color.rgb = GOLD

    # ==========================================
    # SLIDE 2: Problem Statement
    # ==========================================
    s2 = prs.slides.add_slide(blank_layout)
    set_slide_background(s2, CREAM)
    add_header(s2, "The Problem in Modern Facility Operations", "Industry Challenge")
    add_card(
        s2, Inches(0.8), Inches(1.8), Inches(5.6), Inches(5.0),
        "Fragmented Operational Channels",
        "Facilities rely heavily on informal WhatsApp groups, lost paper logbooks, and disconnected spreadsheets:",
        pill="Operational Chaos",
        bullets=[
            "Zero accountability across contractors and field technicians",
            "Lost tickets and lack of status visibility for residents",
            "No historical audit trail for asset degradation or repeat issues",
            "Frequent tenant complaints due to delayed turnaround"
        ]
    )
    add_card(
        s2, Inches(6.9), Inches(1.8), Inches(5.6), Inches(5.0),
        "Rigid, Non-Scalable Software Tools",
        "Legacy property tools are either inflexible generic forms or excessively complex legacy ERP systems:",
        pill="Enterprise Bottleneck",
        bullets=[
            "No tenant isolation across multi-property portfolios",
            "Inability to customize layouts across different living models",
            "Absence of real-time MTTR & repair duration analytics",
            "High maintenance overhead and brittle architectures"
        ]
    )

    # ==========================================
    # SLIDE 3: The Solution
    # ==========================================
    s3 = prs.slides.add_slide(blank_layout)
    set_slide_background(s3, CREAM)
    add_header(s3, "The Solution: The Harbour Operations Studio", "System Overview")
    add_card(s3, Inches(0.8), Inches(1.8), Inches(3.6), Inches(4.8),
             "Full-Lifecycle Work Orders",
             "A transactional state machine moving requests from triage to technician hold/resume cycles and resolution.",
             pill="Core Workflow")
    add_card(s3, Inches(4.8), Inches(1.8), Inches(3.6), Inches(4.8),
             "Room & Asset QR Network",
             "Manager-generated cryptographic QR codes enabling instant issue submission and staff on-call triage.",
             pill="Smart Hardware Link")
    add_card(s3, Inches(8.8), Inches(1.8), Inches(3.6), Inches(4.8),
             "Dynamic Experience Engine",
             "Section-wise drag-and-drop customization, multi-property terminology presets, and real-time live preview.",
             pill="Tailored UX")

    # ==========================================
    # SLIDE 4: Multi-Tenant Hierarchy
    # ==========================================
    s4 = prs.slides.add_slide(blank_layout)
    set_slide_background(s4, CREAM)
    add_header(s4, "Five-Tier Multi-Tenant Role Hierarchy", "Security & Governance")
    add_card(s4, Inches(0.8), Inches(1.8), Inches(5.6), Inches(2.4),
             "1. Platform Administrator",
             "Global governance across all client organizations, tenant provisioning, system audit logs, and org admin invitations.",
             pill="Tier 1")
    add_card(s4, Inches(6.9), Inches(1.8), Inches(5.6), Inches(2.4),
             "2. Organisation Administrator",
             "Executive Control Centre, overall personnel oversight, building inventory breakdown, and repair-time analytics.",
             pill="Tier 2")
    add_card(s4, Inches(0.8), Inches(4.5), Inches(5.6), Inches(2.3),
             "3. Facility / Property Manager",
             "Operational dispatch, technician assignment, space bookings, announcement broadcasts, and resident portal layout builder.",
             pill="Tier 3")
    add_card(s4, Inches(6.9), Inches(4.5), Inches(5.6), Inches(2.3),
             "4 & 5. Field Staff & Residents",
             "Staff: Real-time work queues, hold/resume notes, repair timers. Residents: Quick photo tickets, space bookings, and notifications.",
             pill="Tier 4 & 5")

    # ==========================================
    # SLIDE 5: Architecture & Stack
    # ==========================================
    s5 = prs.slides.add_slide(blank_layout)
    set_slide_background(s5, CREAM)
    add_header(s5, "System Architecture & Technology Stack", "Engineering Foundation")
    add_card(s5, Inches(0.8), Inches(1.8), Inches(3.6), Inches(4.8),
             "Backend Core",
             "FastAPI & Python 3.13 providing high-concurrency async endpoints, strict Pydantic schemas, and Argon2 JWT auth.",
             pill="High Performance",
             bullets=["Modular service architecture", "Zero global state", "Strict route scoping"])
    add_card(s5, Inches(4.8), Inches(1.8), Inches(3.6), Inches(4.8),
             "Database & ORM",
             "SQLAlchemy 2.0 with Alembic automated migrations, strict check constraints, foreign key isolation, and JSON preference storage.",
             pill="Data Layer",
             bullets=["Tenant isolation", "Check constraints", "Audit log persistence"])
    add_card(s5, Inches(8.8), Inches(1.8), Inches(3.6), Inches(4.8),
             "Frontend Client",
             "React 18 & strict TypeScript with Vite (<3s build), HTML5 drag-and-drop, ErrorBoundaries, and bespoke design tokens.",
             pill="Resilient UX",
             bullets=["Zero white-screen crashes", "Accessible keyboard DND", "Dark mode support"])

    # ==========================================
    # SLIDE 6: Maintenance State Machine & QR
    # ==========================================
    s6 = prs.slides.add_slide(blank_layout)
    set_slide_background(s6, CREAM)
    add_header(s6, "Maintenance State Machine & QR Infrastructure", "Core Module 1")
    add_card(s6, Inches(0.8), Inches(1.8), Inches(11.7), Inches(2.5),
             "Transactional Maintenance Lifecycle",
             "Strict finite-state machine guaranteeing valid ticket transitions: OPEN -> ASSIGNED -> IN_PROGRESS -> ON_HOLD -> COMPLETED / CANCELLED.",
             bullets=[
                 "On Hold requires mandatory justification note (e.g. awaiting parts)",
                 "Completion records technician work notes and calculates exact resolution duration",
                 "All assignments and reassignments are append-only; historical audit records are never deleted"
             ])
    add_card(s6, Inches(0.8), Inches(4.6), Inches(5.6), Inches(2.2),
             "Cryptographic Room & Asset QRs",
             "Instant issue reporting: residents scan room QR codes to pre-fill unit and building hierarchy without manual searching.")
    add_card(s6, Inches(6.9), Inches(4.6), Inches(5.6), Inches(2.2),
             "Secure File Storage Engine",
             "Private local storage with MIME magic-number inspection, SHA-256 deduplication, and authenticated streaming.")

    # ==========================================
    # SLIDE 7: Resident Experience Engine
    # ==========================================
    s7 = prs.slides.add_slide(blank_layout)
    set_slide_background(s7, CREAM)
    add_header(s7, "Resident Experience Management Engine", "Core Module 2")
    add_card(s7, Inches(0.8), Inches(1.8), Inches(2.7), Inches(4.8),
             "Tab A: Layout & Ordering",
             "Drag-and-drop ordering of resident sections. Toggle visibility and edit section display titles live.",
             pill="Tab A")
    add_card(s7, Inches(3.8), Inches(1.8), Inches(2.7), Inches(4.8),
             "Tab B: Resident Sections",
             "Directory of all 7 resident modules (Announcements, Maintenance, Info Hub, Bookings, Messages, Spaces, Buildings).",
             pill="Tab B")
    add_card(s7, Inches(6.8), Inches(1.8), Inches(2.7), Inches(4.8),
             "Tab C: Presets & Styling",
             "One-click terminology presets (Student Housing, Co-living, Residential, Commercial) with custom label retention.",
             pill="Tab C")
    add_card(s7, Inches(9.8), Inches(1.8), Inches(2.7), Inches(4.8),
             "Tab D: Live Preview",
             "Pixel-accurate preview of the resident view based on unpublished drafts before publishing live to tenants.",
             pill="Tab D")

    # ==========================================
    # SLIDE 8: Personalization & DND
    # ==========================================
    s8 = prs.slides.add_slide(blank_layout)
    set_slide_background(s8, CREAM)
    add_header(s8, "Section-Wise Drag-and-Drop Personalization", "Core Module 3")
    add_card(s8, Inches(0.8), Inches(1.8), Inches(5.6), Inches(4.8),
             "Hierarchical Navigation Categories",
             "Transformed flat card lists with Up/Down buttons into a modern section-wise layout manager matching the left sidebar:",
             bullets=[
                 "Section 1: Overview & Operations",
                 "Section 2: Property & Spaces",
                 "Section 3: Communication",
                 "Section 4: People & Access",
                 "Section 5: Configuration & Customization"
             ])
    add_card(s8, Inches(6.9), Inches(1.8), Inches(5.6), Inches(4.8),
             "Engineering & Accessibility",
             "Built for seamless synchronization and accessibility across roles:",
             bullets=[
                 "Instant Sidebar Sync: Saving updates the left sidebar immediately",
                 "Accessible Keyboard DND: Tab navigation and Arrow key reordering",
                 "Scoped User Storage: Preferences stored in user_dashboard_preferences",
                 "Zero cross-account leakage: changes only affect the active user"
             ])

    # ==========================================
    # SLIDE 9: Org Admin Control Centre
    # ==========================================
    s9 = prs.slides.add_slide(blank_layout)
    set_slide_background(s9, CREAM)
    add_header(s9, "Executive Control Centre & Repair Analytics", "Core Module 4")
    add_card(s9, Inches(0.8), Inches(1.8), Inches(3.6), Inches(4.8),
             "Operational KPIs",
             "Real-time counting of active members, buildings, rooms, active complaints, and overdue tickets across the organization.",
             pill="Visibility")
    add_card(s9, Inches(4.8), Inches(1.8), Inches(3.6), Inches(4.8),
             "MTTR Repair Analytics",
             "Calculates average time to acknowledge, average time to assign, active technician repair duration, and total resolution time.",
             pill="Performance")
    add_card(s9, Inches(8.8), Inches(1.8), Inches(3.6), Inches(4.8),
             "Reports & Exports",
             "Highlights top recurring problem rooms, 14-day complaint trends, staff workload, and one-click CSV / JSON export.",
             pill="Intelligence")

    # ==========================================
    # SLIDE 10: Security & Reliability
    # ==========================================
    s10 = prs.slides.add_slide(blank_layout)
    set_slide_background(s10, CREAM)
    add_header(s10, "Multi-Tenancy, Security & Production Rigor", "Quality Assurance")
    add_card(s10, Inches(0.8), Inches(1.8), Inches(5.6), Inches(4.8),
             "Multi-Tenant Isolation",
             "Strict security enforcement across the platform:",
             bullets=[
                 "Server-side scoping: Every SQL query binds to organization_id",
                 "Role guards: require_org_admin enforces active admin membership",
                 "Audit trails: Critical changes logged to audit_logs",
                 "Argon2 hashing & stateless JWT token validation"
             ])
    add_card(s10, Inches(6.9), Inches(1.8), Inches(5.6), Inches(4.8),
             "Frontend Fault Tolerance",
             "Resilient user experience engineering:",
             bullets=[
                 "React ErrorBoundaries: Catches runtime faults and displays recovery UI",
                 "Defensive fallbacks: Component handles missing/loading fields safely",
                 "Automated test coverage: Comprehensive pytest and vitest test suites",
                 "Clean build: 0 TypeScript warnings, Vite build in 2.53s"
             ])

    # ==========================================
    # SLIDE 11: Real-World Workflow Walkthrough
    # ==========================================
    s11 = prs.slides.add_slide(blank_layout)
    set_slide_background(s11, CREAM)
    add_header(s11, "End-to-End Workflow Demonstration", "Live Scenario")
    add_card(s11, Inches(0.8), Inches(1.8), Inches(2.7), Inches(4.8),
             "1. Resident Reports",
             "Resident scans Room 204 QR code, attaches photo of pipe leak, and submits ticket.",
             pill="Step 1")
    add_card(s11, Inches(3.8), Inches(1.8), Inches(2.7), Inches(4.8),
             "2. Manager Triage",
             "Manager receives notification, inspects Operations queue, and dispatches on-duty technician.",
             pill="Step 2")
    add_card(s11, Inches(6.8), Inches(1.8), Inches(2.7), Inches(4.8),
             "3. Staff Execution",
             "Technician starts repair, logs part replacement note, and completes work.",
             pill="Step 3")
    add_card(s11, Inches(9.8), Inches(1.8), Inches(2.7), Inches(4.8),
             "4. Executive Insight",
             "Org Admin Control Centre records 18-min resolution time and updates building health score.",
             pill="Step 4")

    # ==========================================
    # SLIDE 12: Roadmap & Conclusion
    # ==========================================
    s12 = prs.slides.add_slide(blank_layout)
    set_slide_background(s12, CREAM)
    add_header(s12, "Conclusion & Future Roadmap", "Looking Ahead")
    add_card(s12, Inches(0.8), Inches(1.8), Inches(5.6), Inches(4.8),
             "Future Roadmap",
             "Planned enhancements for next release cycles:",
             bullets=[
                 "Cloud Storage: Direct AWS S3 / Cloudflare R2 integration",
                 "AI Triage: Vision models for auto-categorizing repair photos",
                 "Push Alerts: WhatsApp & SMS emergency broadcast delivery",
                 "IoT Integration: Automated sensor alerts triggering work orders"
             ])
    add_card(s12, Inches(6.9), Inches(1.8), Inches(5.6), Inches(4.8),
             "Capstone Summary",
             "Harbour proves that modern facility software can be fast, architecturally disciplined, multi-tenant, and intuitive across all user roles.",
             pill="Project Milestone",
             bullets=[
                 "12 completed development phases",
                 "Production-grade FastAPI + React architecture",
                 "Zero regressions and robust automated test verification",
                 "Thank you! Questions & Discussion"
             ])

    output_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(output_path))
    print(f"\n[+] Successfully generated PowerPoint presentation: {output_path.resolve()}\n")


if __name__ == "__main__":
    out_file = Path("presentation/Harbour_Capstone_Presentation.pptx")
    create_deck(out_file)
