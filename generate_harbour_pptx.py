from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from xml.sax.saxutils import escape

OUT_DIR = Path(__file__).parent / "deliverables"
OUT_DIR.mkdir(exist_ok=True)
PPTX_PATH = OUT_DIR / "Harbour_Capstone_Presentation_NavyTeal.pptx"

# Color Palette: Navy Blue, Teal, White, Light Grey
NAVY = "0F2537"
NAVY_DARK = "091724"
NAVY_SOFT = "1E3A52"
TEAL = "147D73"
TEAL_LIGHT = "E6F4F2"
TEAL_ACCENT = "22A699"
WHITE = "FFFFFF"
BG_GREY = "F4F6F9"
CARD_GREY = "F8FAFC"
BORDER_GREY = "CBD5E1"
TEXT_DARK = "0F2537"
TEXT_MUTED = "475569"

def esc(s):
    return escape(str(s), {'"': '&quot;', "'": '&apos;'})

def r_xml(text, sz=1400, color=TEXT_DARK, bold=False, italic=False, font="Aptos"):
    b = ' b="1"' if bold else ''
    i = ' i="1"' if italic else ''
    return (
        f'<a:r><a:rPr lang="en-US" sz="{sz}"{b}{i} dirty="0">'
        f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'
        f'<a:latin typeface="{font}"/><a:ea typeface="{font}"/><a:cs typeface="{font}"/>'
        f'</a:rPr><a:t>{esc(text)}</a:t></a:r>'
    )

def p_xml(runs, align="l", spc_before=0, spc_after=40, line_pct=115000):
    sb = f'<a:spcBef><a:spcPts val="{spc_before}"/></a:spcBef>' if spc_before else ''
    sa = f'<a:spcAft><a:spcPts val="{spc_after}"/></a:spcAft>' if spc_after else ''
    ln = f'<a:lnSpc><a:spcPct val="{line_pct}"/></a:lnSpc>' if line_pct else ''
    return f'<a:p><a:pPr algn="{align}">{ln}{sb}{sa}</a:pPr>{"".join(runs)}<a:endParaRPr lang="en-US" dirty="0"/></a:p>'

def shape_box(sid, x, y, w, h, paragraphs=None, fill=WHITE, border=None, border_w=12700, geom="rect",
              anchor="t", l_ins=110000, r_ins=110000, t_ins=80000, b_ins=80000):
    fill_xml = f'<a:solidFill><a:srgbClr val="{fill}"/></a:solidFill>' if fill else '<a:noFill/>'
    ln_xml = (
        f'<a:ln w="{border_w}"><a:solidFill><a:srgbClr val="{border}"/></a:solidFill></a:ln>'
        if border else '<a:ln><a:noFill/></a:ln>'
    )
    body_content = "".join(paragraphs) if paragraphs else '<a:p><a:endParaRPr lang="en-US"/></a:p>'
    return (
        f'<p:sp>'
        f'<p:nvSpPr><p:cNvPr id="{sid}" name="Shape {sid}"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
        f'<p:spPr>'
        f'<a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{w}" cy="{h}"/></a:xfrm>'
        f'<a:prstGeom prst="{geom}"><a:avLst/></a:prstGeom>'
        f'{fill_xml}{ln_xml}'
        f'</p:spPr>'
        f'<p:txBody>'
        f'<a:bodyPr wrap="square" anchor="{anchor}" lIns="{l_ins}" rIns="{r_ins}" tIns="{t_ins}" bIns="{b_ins}"/>'
        f'<a:lstStyle/>{body_content}'
        f'</p:txBody>'
        f'</p:sp>'
    )

def icon_badge(sid, x, y, size, label, bg_color=TEAL, fg_color=WHITE, geom="ellipse", font_sz=1200):
    return shape_box(
        sid, x, y, size, size,
        [p_xml([r_xml(label, sz=font_sz, color=fg_color, bold=True)], align="ctr", spc_after=0)],
        fill=bg_color, geom=geom, anchor="ctr", l_ins=20000, r_ins=20000, t_ins=20000, b_ins=20000
    )

def table_shape(sid, x, y, w, h, headers, rows, col_widths, header_fill=NAVY, row_sz=1150, hdr_sz=1200):
    grid_cols = "".join(f'<a:gridCol w="{cw}"/>' for cw in col_widths)
    
    # Header row
    h_cells = []
    for h_text in headers:
        h_cells.append(
            f'<a:tc>'
            f'<a:txBody><a:bodyPr wrap="square" anchor="ctr" lIns="95000" rIns="95000" tIns="55000" bIns="55000"/><a:lstStyle/>'
            f'{p_xml([r_xml(h_text, sz=hdr_sz, color=WHITE, bold=True)], spc_after=0)}'
            f'</a:txBody>'
            f'<a:tcPr marL="95000" marR="95000" marT="55000" marB="55000" anchor="ctr">'
            f'<a:lnL w="12700"><a:solidFill><a:srgbClr val="{BORDER_GREY}"/></a:solidFill></a:lnL>'
            f'<a:lnR w="12700"><a:solidFill><a:srgbClr val="{BORDER_GREY}"/></a:solidFill></a:lnR>'
            f'<a:lnT w="12700"><a:solidFill><a:srgbClr val="{ header_fill }"/></a:solidFill></a:lnT>'
            f'<a:lnB w="19050"><a:solidFill><a:srgbClr val="{TEAL}"/></a:solidFill></a:lnB>'
            f'<a:solidFill><a:srgbClr val="{header_fill}"/></a:solidFill>'
            f'</a:tcPr>'
            f'</a:tc>'
        )
    tr_list = [f'<a:tr h="420000">{"".join(h_cells)}</a:tr>']
    
    row_h = max(360000, int((h - 420000) / max(1, len(rows))))
    for r_idx, row in enumerate(rows):
        bg = WHITE if r_idx % 2 == 0 else CARD_GREY
        cells = []
        for c_idx, cell_text in enumerate(row):
            is_first = (c_idx == 0)
            c_color = NAVY if is_first else TEXT_DARK
            cells.append(
                f'<a:tc>'
                f'<a:txBody><a:bodyPr wrap="square" anchor="ctr" lIns="95000" rIns="95000" tIns="50000" bIns="50000"/><a:lstStyle/>'
                f'{p_xml([r_xml(cell_text, sz=row_sz, color=c_color, bold=is_first)], spc_after=0, line_pct=112000)}'
                f'</a:txBody>'
                f'<a:tcPr marL="95000" marR="95000" marT="50000" marB="50000" anchor="ctr">'
                f'<a:lnL w="9525"><a:solidFill><a:srgbClr val="{BORDER_GREY}"/></a:solidFill></a:lnL>'
                f'<a:lnR w="9525"><a:solidFill><a:srgbClr val="{BORDER_GREY}"/></a:solidFill></a:lnR>'
                f'<a:lnT w="9525"><a:solidFill><a:srgbClr val="{BORDER_GREY}"/></a:solidFill></a:lnT>'
                f'<a:lnB w="9525"><a:solidFill><a:srgbClr val="{BORDER_GREY}"/></a:solidFill></a:lnB>'
                f'<a:solidFill><a:srgbClr val="{bg}"/></a:solidFill>'
                f'</a:tcPr>'
                f'</a:tc>'
            )
        tr_list.append(f'<a:tr h="{row_h}">{"".join(cells)}</a:tr>')
        
    return (
        f'<p:graphicFrame>'
        f'<p:nvGraphicFramePr><p:cNvPr id="{sid}" name="Table {sid}"/><p:cNvGraphicFramePr><a:graphicFrameLocks noGrp="1"/></p:cNvGraphicFramePr><p:nvPr/></p:nvGraphicFramePr>'
        f'<p:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{w}" cy="{h}"/></p:xfrm>'
        f'<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/table">'
        f'<a:tbl><a:tblPr firstRow="1" bandRow="1"/>'
        f'<a:tblGrid>{grid_cols}</a:tblGrid>'
        f'{"".join(tr_list)}'
        f'</a:tbl></a:graphicData></a:graphic>'
        f'</p:graphicFrame>'
    )

def header_chrome(slide_num, title, subtitle):
    shapes = []
    # Top Navy Banner
    shapes.append(shape_box(2, 0, 0, 12192000, 980000, fill=NAVY))
    # Teal Accent Strip
    shapes.append(shape_box(3, 0, 980000, 12192000, 45000, fill=TEAL))
    # Title & Subtitle inside Banner
    shapes.append(shape_box(
        4, 550000, 110000, 9600000, 800000,
        [
            p_xml([r_xml(title, sz=2400, color=WHITE, bold=True, font="Georgia")], spc_after=20),
            p_xml([r_xml(subtitle, sz=1250, color="A7F3D0", bold=False)], spc_after=0)
        ],
        fill=None, l_ins=0, r_ins=0, t_ins=0, b_ins=0
    ))
    # Slide Counter Pill
    shapes.append(shape_box(
        5, 10550000, 260000, 1100000, 440000,
        [p_xml([r_xml(f"SLIDE {slide_num:02d} / 10", sz=1100, color=WHITE, bold=True)], align="ctr", spc_after=0)],
        fill=TEAL, geom="roundRect", anchor="ctr"
    ))
    # Bottom Footer Bar
    shapes.append(shape_box(6, 0, 6480000, 12192000, 378000, fill=NAVY_DARK))
    shapes.append(shape_box(
        7, 550000, 6530000, 11092000, 280000,
        [p_xml([
            r_xml("HARBOUR", sz=950, color=TEAL_ACCENT, bold=True),
            r_xml("  |  Building & Space Operations Platform  ·  Capstone Progress Review (Repository-Backed)", sz=950, color="CBD5E1")
        ], spc_after=0)],
        fill=None, l_ins=0, r_ins=0, t_ins=0, b_ins=0
    ))
    return shapes

def wrap_slide(shapes, bg_color=BG_GREY):
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
        f'<p:cSld><p:bg><p:bgPr><a:solidFill><a:srgbClr val="{bg_color}"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>'
        '<p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
        '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
        f'{"".join(shapes)}</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>'
    )

def build_slides():
    slides_xml = []

    # =========================================================================
    # SLIDE 1: TITLE
    # =========================================================================
    s1 = []
    # Left Teal Vertical Bar
    s1.append(shape_box(2, 0, 0, 380000, 6858000, fill=TEAL))
    # Right Decorative Navy Panel
    s1.append(shape_box(3, 8100000, 0, 4092000, 6858000, fill=NAVY_SOFT))
    # Geometric Brand Emblem on Right Panel
    s1.append(shape_box(
        4, 8650000, 1100000, 3000000, 4650000,
        [
            p_xml([r_xml("SYSTEM SCOPE", sz=1300, color="A7F3D0", bold=True)], spc_after=120),
            p_xml([r_xml("• Multi-Tenant RBAC", sz=1350, color=WHITE, bold=True)], spc_after=40),
            p_xml([r_xml("  Resident, Staff, Manager, Admin", sz=1100, color="CBD5E1")], spc_after=110),
            p_xml([r_xml("• Maintenance Lifecycle", sz=1350, color=WHITE, bold=True)], spc_after=40),
            p_xml([r_xml("  Triage, assignments & audit trail", sz=1100, color="CBD5E1")], spc_after=110),
            p_xml([r_xml("• Space Operations", sz=1350, color=WHITE, bold=True)], spc_after=40),
            p_xml([r_xml("  Timezone bookings & QR codes", sz=1100, color="CBD5E1")], spc_after=110),
            p_xml([r_xml("• Communications & Info", sz=1350, color=WHITE, bold=True)], spc_after=40),
            p_xml([r_xml("  Announcements, notifications & hub", sz=1100, color="CBD5E1")], spc_after=110),
            p_xml([r_xml("• Verified Foundation", sz=1350, color=WHITE, bold=True)], spc_after=40),
            p_xml([r_xml("  249 Backend + 69 Frontend tests", sz=1100, color="CBD5E1")], spc_after=0),
        ],
        fill=NAVY_DARK, border=TEAL, border_w=19050, geom="roundRect",
        l_ins=220000, r_ins=220000, t_ins=220000, b_ins=220000
    ))
    # Main Title Content on Left
    s1.append(shape_box(
        5, 850000, 950000, 6900000, 600000,
        [p_xml([r_xml("CAPSTONE PROJECT MILESTONE PRESENTATION", sz=1300, color=TEAL_ACCENT, bold=True)], spc_after=0)],
        fill=None, l_ins=0, t_ins=0
    ))
    s1.append(shape_box(
        6, 850000, 1500000, 6900000, 1900000,
        [
            p_xml([r_xml("HARBOUR", sz=4800, color=WHITE, bold=True, font="Georgia")], spc_after=60),
            p_xml([r_xml("Building and Space Operations Platform", sz=2200, color="E2E8F0", bold=True)], spc_after=80),
            p_xml([r_xml("“Spaces, Running Smoothly.”", sz=1500, color="A7F3D0", italic=True)], spc_after=0)
        ],
        fill=None, l_ins=0, t_ins=0
    ))
    s1.append(shape_box(
        7, 850000, 3750000, 6800000, 1300000,
        [
            p_xml([r_xml("A shared, organization-scoped web platform connecting issue reporting, maintenance triage, shared-space reservations, building communications, and operational analytics across student housing, residential, commercial, co-living, and hospitality properties.", sz=1350, color="CBD5E1")], spc_after=0, line_pct=125000)
        ],
        fill=None, l_ins=0, t_ins=0
    ))
    # Presenter Metadata Box
    s1.append(shape_box(
        8, 850000, 5250000, 6600000, 950000,
        [
            p_xml([
                r_xml("Presented by: ", sz=1250, color="94A3B8"),
                r_xml("Nimish Lohia", sz=1250, color=WHITE, bold=True),
                r_xml("     |     Date: ", sz=1250, color="94A3B8"),
                r_xml("15 October 2026", sz=1250, color=WHITE, bold=True)
            ], spc_after=40),
            p_xml([
                r_xml("Stack: ", sz=1150, color="94A3B8"),
                r_xml("React 19 · TypeScript · Python FastAPI · SQLAlchemy 2.x · Alembic · SQLite · Docker", sz=1150, color="A7F3D0", bold=True)
            ], spc_after=0)
        ],
        fill=NAVY_DARK, border=TEAL, geom="roundRect", anchor="ctr", l_ins=180000
    ))
    slides_xml.append(wrap_slide(s1, bg_color=NAVY))

    # =========================================================================
    # SLIDE 2: PROBLEM STATEMENT
    # =========================================================================
    s2 = header_chrome(2, "Problem Statement", "Operational work in buildings gets fragmented across disconnected channels")
    # Top Context Banner
    s2.append(shape_box(
        10, 550000, 1220000, 11092000, 880000,
        [
            p_xml([r_xml("THE COORDINATION CHALLENGE", sz=1100, color=TEAL, bold=True)], spc_after=30),
            p_xml([r_xml("Building operations routinely spread maintenance requests, staff assignments, resident status updates, shared-space bookings, and handoffs across separate emails, chat threads, and spreadsheets—obscuring ownership and history.", sz=1350, color=TEXT_DARK)], spc_after=0)
        ],
        fill=WHITE, border=BORDER_GREY, geom="roundRect", anchor="ctr", l_ins=180000, r_ins=180000
    ))
    # 3 Problem Pillar Cards
    pillars = [
        ("01", "Unclear Issue Ownership", "Disconnected Channels", [
            "Residents lack visibility into whether a reported fault is open, assigned, on hold, or resolved.",
            "Historical work notes, attachments, and completion timestamps scatter across personal devices."
        ]),
        ("02", "Inefficient Triage & Handoffs", "Manual Coordination", [
            "Managers cannot easily filter organization queues, verify active staff eligibility, or balance workloads.",
            "Shared-space bookings suffer from scheduling conflicts and unclear approval or cancellation rules."
        ]),
        ("03", "Weak Tenant & Role Boundaries", "Access & Privacy Risks", [
            "Ad-hoc spreadsheets and group chats expose records across roles or separate property organizations.",
            "Lack of server-enforced isolation makes auditing sensitive operational actions difficult."
        ])
    ]
    x_pos = 550000
    for idx, (num, p_title, p_sub, p_bullets) in enumerate(pillars):
        base_id = 20 + idx * 5
        s2.append(shape_box(base_id, x_pos, 2300000, 3500000, 2950000, fill=WHITE, border=BORDER_GREY, geom="roundRect"))
        s2.append(shape_box(base_id+1, x_pos, 2300000, 3500000, 90000, fill=NAVY if idx != 1 else TEAL))
        s2.append(icon_badge(base_id+2, x_pos + 180000, 2500000, 520000, num, bg_color=TEAL if idx != 1 else NAVY))
        s2.append(shape_box(
            base_id+3, x_pos + 800000, 2480000, 2550000, 600000,
            [
                p_xml([r_xml(p_title, sz=1450, color=NAVY, bold=True)], spc_after=15),
                p_xml([r_xml(p_sub, sz=1100, color=TEAL, bold=True)], spc_after=0)
            ],
            fill=None, l_ins=0, r_ins=0, t_ins=0, b_ins=0
        ))
        s2.append(shape_box(
            base_id+4, x_pos + 180000, 3200000, 3140000, 1850000,
            [
                p_xml([r_xml("• " + p_bullets[0], sz=1250, color=TEXT_DARK)], spc_after=100, line_pct=120000),
                p_xml([r_xml("• " + p_bullets[1], sz=1250, color=TEXT_DARK)], spc_after=0, line_pct=120000)
            ],
            fill=None, l_ins=0, r_ins=0, t_ins=0, b_ins=0
        ))
        x_pos += 3796000

    # Bottom Scope Guardrail Strip
    s2.append(shape_box(
        40, 550000, 5450000, 11092000, 820000,
        [
            p_xml([
                r_xml("EXPLICIT SCOPE BOUNDARY: ", sz=1200, color=NAVY, bold=True),
                r_xml("Harbour focuses on software workflow coordination and organization-scoped access control. It does not claim to replace emergency services, guarantee physical response times, provide property-hardware integrations, or perform automated AI fault diagnosis.", sz=1200, color=TEXT_DARK)
            ], spc_after=0)
        ],
        fill=TEAL_LIGHT, border=TEAL, geom="roundRect", anchor="ctr", l_ins=180000, r_ins=180000
    ))
    slides_xml.append(wrap_slide(s2))

    # =========================================================================
    # SLIDE 3: SDG MAPPING
    # =========================================================================
    s3 = header_chrome(3, "SDG Mapping (Proposed Alignment)", "Framing building operations around resilient communities and digital infrastructure")
    # Left Card: SDG 11
    s3.append(shape_box(10, 550000, 1250000, 5350000, 3850000, fill=WHITE, border=TEAL, border_w=19050, geom="roundRect"))
    s3.append(icon_badge(11, 800000, 1500000, 850000, "SDG 11", bg_color=TEAL, geom="roundRect", font_sz=1350))
    s3.append(shape_box(
        12, 1800000, 1480000, 3900000, 900000,
        [
            p_xml([r_xml("PRIMARY ALIGNMENT", sz=1050, color=TEAL, bold=True)], spc_after=20),
            p_xml([r_xml("Sustainable Cities and Communities", sz=1650, color=NAVY, bold=True, font="Georgia")], spc_after=0)
        ],
        fill=None, l_ins=0, t_ins=0
    ))
    s3.append(shape_box(
        13, 800000, 2550000, 4850000, 2350000,
        [
            p_xml([r_xml("• Supports inclusive, safe, resilient, and well-maintained human settlements across student housing, residential, and co-living spaces.", sz=1300, color=TEXT_DARK)], spc_after=90),
            p_xml([r_xml("• Improves transparency between residents reporting living-space issues and teams responsible for resolving them.", sz=1300, color=TEXT_DARK)], spc_after=90),
            p_xml([r_xml("• Enables structured governance of shared communal rooms and building safety announcements.", sz=1300, color=TEXT_DARK)], spc_after=0)
        ],
        fill=None, l_ins=0, r_ins=0, t_ins=0
    ))

    # Right Card: SDG 9
    s3.append(shape_box(20, 6292000, 1250000, 5350000, 3850000, fill=WHITE, border=NAVY, border_w=19050, geom="roundRect"))
    s3.append(icon_badge(21, 6542000, 1500000, 850000, "SDG 9", bg_color=NAVY, geom="roundRect", font_sz=1350))
    s3.append(shape_box(
        22, 7542000, 1480000, 3900000, 900000,
        [
            p_xml([r_xml("SECONDARY ALIGNMENT", sz=1050, color=NAVY_SOFT, bold=True)], spc_after=20),
            p_xml([r_xml("Industry, Innovation & Infrastructure", sz=1650, color=NAVY, bold=True, font="Georgia")], spc_after=0)
        ],
        fill=None, l_ins=0, t_ins=0
    ))
    s3.append(shape_box(
        23, 6542000, 2550000, 4850000, 2350000,
        [
            p_xml([r_xml("• Digitizes operational workflows and maintainable asset registries for built environments.", sz=1300, color=TEXT_DARK)], spc_after=90),
            p_xml([r_xml("• Connects physical rooms and equipment to digital workflows through authenticated QR-code resolution.", sz=1300, color=TEXT_DARK)], spc_after=90),
            p_xml([r_xml("• Replaces fragmented paper/spreadsheet tracking with auditable, deterministic operational analytics.", sz=1300, color=TEXT_DARK)], spc_after=0)
        ],
        fill=None, l_ins=0, r_ins=0, t_ins=0
    ))

    # Bottom Validation Banner
    s3.append(shape_box(
        30, 550000, 5300000, 11092000, 980000,
        [
            p_xml([r_xml("VALIDATION & MEASUREMENT REQUIREMENT (NO UNVERIFIED IMPACT CLAIMS)", sz=1100, color=TEAL, bold=True)], spc_after=30),
            p_xml([r_xml("These alignments represent proposed project framing rather than official SDG endorsements or measured city-level outcomes. Future pilot evaluation must define and measure concrete indicators: request-resolution time, overdue-work rate, booking utilization, accessibility, and stakeholder satisfaction.", sz=1200, color=TEXT_DARK)], spc_after=0)
        ],
        fill=WHITE, border=BORDER_GREY, geom="roundRect", anchor="ctr", l_ins=180000, r_ins=180000
    ))
    slides_xml.append(wrap_slide(s3))

    # =========================================================================
    # SLIDE 4: EXISTING SOLUTIONS & GAP
    # =========================================================================
    s4 = header_chrome(4, "Existing Solutions & System Gap", "Many everyday tools handle parts of the workflow, but fragment ownership and access")
    s4.append(table_shape(
        10, 550000, 1220000, 11092000, 3850000,
        ["Approach / Channel", "Typical Usage", "Operational Limitations", "How Harbour Bridges the Gap"],
        [
            [
                "Email & Messaging Apps",
                "Ad-hoc fault reporting and resident status inquiries.",
                "History and ownership scatter across threads; no structured status transitions or workload metrics.",
                "Connects Report -> Triage -> Assignment -> Progress -> History in one auditable record."
            ],
            [
                "Spreadsheets & Paper Logs",
                "Manual maintenance queues and room booking sheets.",
                "Manual handoffs, weak role-based access control, no double-booking locks, easy accidental edits.",
                "Database-enforced tenant boundaries, role-scoped views, and transactional booking interval checks."
            ],
            [
                "Disconnected Property Tools",
                "Separate tools for tickets, announcements, and directory info.",
                "Information silos across systems; inconsistent permissions between residents, staff, and managers.",
                "Unified organization-aware workspace for maintenance, bookings, info hub, QR codes, and analytics."
            ]
        ],
        [2300000, 2300000, 3200000, 3292000],
        row_sz=1150, hdr_sz=1200
    ))
    s4.append(shape_box(
        20, 550000, 5280000, 11092000, 1000000,
        [
            p_xml([r_xml("SYSTEM-LEVEL GAP ADDRESSED BY HARBOUR", sz=1150, color=WHITE, bold=True)], spc_after=30),
            p_xml([r_xml("Harbour provides end-to-end continuity between reporting, triage, staff assignment, progress tracking, and resident communication inside strict organization boundaries. Note: This comparison frames the engineering problem; empirical competitor benchmarking and user interviews remain future validation work.", sz=1200, color="E2E8F0")], spc_after=0)
        ],
        fill=NAVY, border=TEAL, geom="roundRect", anchor="ctr", l_ins=180000, r_ins=180000
    ))
    slides_xml.append(wrap_slide(s4))

    # =========================================================================
    # SLIDE 5: STAKEHOLDERS & REQUIREMENTS
    # =========================================================================
    s5 = header_chrome(5, "Stakeholders & System Requirements", "Five distinct personas governed by strict tenant boundaries and non-functional guardrails")
    s5.append(table_shape(
        10, 550000, 1200000, 11092000, 3950000,
        ["Stakeholder", "System Role / Scope", "Core Functional Needs Represented in Repository"],
        [
            [
                "Resident",
                "RESIDENT (Org Member)",
                "Report & track own maintenance requests; attach files; scan room/asset QR codes; request shared-space bookings; view published announcements & info; message managers."
            ],
            [
                "Maintenance Staff",
                "STAFF (Org Member)",
                "View active assigned queue & completed history; start, hold, resume, or complete work; record append-only work notes; access permitted attachments & personal analytics."
            ],
            [
                "Organization Manager",
                "MANAGER (Org Member)",
                "Triage & assign maintenance; manage members & invitations; administer spaces, bookings, QR codes, announcements, info sections, dashboards, and org analytics/CSV exports."
            ],
            [
                "Platform Administrator",
                "is_platform_admin (System)",
                "Review cross-organization summaries, suspend/reactivate orgs & users, inspect platform audit logs, and configure global flags. Does not grant org membership (403 on tenant routes)."
            ],
            [
                "Operator / Developer",
                "Infrastructure / CLI",
                "Configure production secrets & CORS origins, run Alembic migrations, protect local file storage, execute verified backups/restores, and monitor /health & /ready probes."
            ]
        ],
        [2200000, 2300000, 6592000],
        row_sz=1080, hdr_sz=1150
    ))
    s5.append(shape_box(
        20, 550000, 5320000, 11092000, 960000,
        [
            p_xml([r_xml("NON-FUNCTIONAL & SECURITY GUARDRAILS VISIBLE IN CODE", sz=1100, color=TEAL, bold=True)], spc_after=25),
            p_xml([
                r_xml("• Argon2id Password Hashing   • JWT Bearer Auth + ", sz=1150, color=TEXT_DARK, bold=True),
                r_xml("token_version", sz=1150, color=NAVY, bold=True),
                r_xml(" Session Revocation   • Composite Foreign-Key Tenant Isolation", sz=1150, color=TEXT_DARK, bold=True)
            ], spc_after=20),
            p_xml([
                r_xml("• Sliding-Window Rate Limiting (HTTP 429)   • MIME Signature & Size Upload Checks   • X-Request-ID & Security Headers", sz=1150, color=TEXT_MUTED)
            ], spc_after=0)
        ],
        fill=WHITE, border=TEAL, geom="roundRect", anchor="ctr", l_ins=180000, r_ins=180000
    ))
    slides_xml.append(wrap_slide(s5))

    # =========================================================================
    # SLIDE 6: PROPOSED SOLUTION
    # =========================================================================
    s6 = header_chrome(6, "Proposed Solution & Implemented Capabilities", "A shared, organization-scoped operational workspace implemented across 17 repository phases")
    cards_s6 = [
        ("01", "Maintenance Lifecycle", "End-to-End State Machine",
         "Residents submit issues; managers triage priority (LOW–URGENT) and assign active staff; staff start, hold, resume, or complete work with an append-only status & note timeline."),
        ("02", "Bookings & Space Registry", "Timezone-Safe Reservations",
         "Managers configure rooms & capacities; residents book intervals in organization-local wall-clock time (stored in UTC) with half-open conflict detection and approval workflows."),
        ("03", "Info Hub & Experience", "Configurable Dashboards & Chat",
         "Publishable building profiles, contacts, and structured FAQ/policy sections; customizable role dashboard layouts; direct resident-to-manager organization conversations."),
        ("04", "Announcements & Alerts", "Targeted Internal Comms",
         "Manager draft, preview, publish, pin, and archive workflows with audience targeting; transactional in-app notifications with deduplicated event keys and unread counts."),
        ("05", "Attachments & QR Codes", "Protected Local Storage",
         "Private maintenance file uploads (JPEG, PNG, WebP, PDF) with MIME/size validation & SHA-256 deduplication; manager-generated room/asset QR codes with pre-filled issue links."),
        ("06", "Analytics & Hardened Ops", "Deterministic Insights & Auth",
         "Role-scoped analytics (completion rate, resolution time, backlog comparisons) with formula-safe CSV exports; password reset tokens, token-version logout, and Docker/backup scripts.")
    ]
    for idx, (num, c_title, c_sub, c_desc) in enumerate(cards_s6):
        col = idx % 3
        row = idx // 3
        cx = 550000 + col * 3796000
        cy = 1240000 + row * 2550000
        bid = 10 + idx * 5
        s6.append(shape_box(bid, cx, cy, 3500000, 2350000, fill=WHITE, border=BORDER_GREY, geom="roundRect"))
        s6.append(shape_box(bid+1, cx, cy, 3500000, 75000, fill=TEAL if idx % 2 == 0 else NAVY))
        s6.append(icon_badge(bid+2, cx + 160000, cy + 180000, 460000, num, bg_color=NAVY if idx % 2 == 0 else TEAL, font_sz=1100))
        s6.append(shape_box(
            bid+3, cx + 700000, cy + 160000, 2650000, 520000,
            [
                p_xml([r_xml(c_title, sz=1350, color=NAVY, bold=True)], spc_after=10),
                p_xml([r_xml(c_sub, sz=1000, color=TEAL, bold=True)], spc_after=0)
            ],
            fill=None, l_ins=0, r_ins=0, t_ins=0, b_ins=0
        ))
        s6.append(shape_box(
            bid+4, cx + 160000, cy + 760000, 3180000, 1480000,
            [p_xml([r_xml(c_desc, sz=1130, color=TEXT_DARK)], spc_after=0, line_pct=118000)],
            fill=None, l_ins=0, r_ins=0, t_ins=0, b_ins=0
        ))
    slides_xml.append(wrap_slide(s6))

    # =========================================================================
    # SLIDE 7: ARCHITECTURE DIAGRAM
    # =========================================================================
    s7 = header_chrome(7, "System Architecture Diagram", "Layered, tenant-aware client-server architecture with strict database and storage boundaries")
    
    # Tier 1: Users
    s7.append(shape_box(
        10, 550000, 1180000, 8200000, 680000,
        [
            p_xml([
                r_xml("USER ROLES   |   ", sz=1150, color=WHITE, bold=True),
                r_xml("Resident   ·   Maintenance Staff   ·   Organization Manager   ·   Platform Administrator", sz=1200, color="A7F3D0", bold=True)
            ], align="ctr", spc_after=0)
        ],
        fill=NAVY, geom="roundRect", anchor="ctr"
    ))
    # Down Arrow 1
    s7.append(shape_box(11, 4450000, 1880000, 400000, 220000, [p_xml([r_xml("▼", sz=1200, color=TEAL, bold=True)], align="ctr", spc_after=0)], fill=None, l_ins=0, r_ins=0, t_ins=0, b_ins=0))
    
    # Tier 2: Frontend SPA
    s7.append(shape_box(
        12, 550000, 2100000, 8200000, 820000,
        [
            p_xml([r_xml("FRONTEND PRESENTATION LAYER  —  React 19 + Strict TypeScript + Vite SPA", sz=1200, color=NAVY, bold=True)], align="ctr", spc_after=25),
            p_xml([r_xml("Role-Scoped Views (/app/resident, /staff, /manager, /platform)  ·  Typed API Client  ·  Tab SessionStorage Auth", sz=1100, color=TEXT_MUTED)], align="ctr", spc_after=0)
        ],
        fill=WHITE, border=TEAL, border_w=19050, geom="roundRect", anchor="ctr"
    ))
    # Down Arrow 2
    s7.append(shape_box(13, 3150000, 2940000, 3000000, 240000, [p_xml([r_xml("▼  HTTPS / JSON / Bearer JWT  ▼", sz=1000, color=TEAL, bold=True)], align="ctr", spc_after=0)], fill=None, l_ins=0, r_ins=0, t_ins=0, b_ins=0))

    # Tier 3: FastAPI REST API
    s7.append(shape_box(
        14, 550000, 3180000, 8200000, 1150000,
        [
            p_xml([r_xml("API & DOMAIN SERVICE LAYER  —  Python FastAPI REST Service", sz=1200, color=WHITE, bold=True)], align="ctr", spc_after=30),
            p_xml([r_xml("auth  |  maintenance  |  bookings  |  information  |  announcements  |  members/invitations  |  QR/files  |  experience  |  analytics  |  admin", sz=1050, color="A7F3D0", bold=True)], align="ctr", spc_after=30),
            p_xml([r_xml("Server-Side Dependencies: get_current_user · require_organization_role · require_platform_admin · Sliding Rate Limiter", sz=1000, color="E2E8F0")], align="ctr", spc_after=0)
        ],
        fill=NAVY_SOFT, border=NAVY, border_w=19050, geom="roundRect", anchor="ctr"
    ))
    # Down Arrow 3
    s7.append(shape_box(15, 4450000, 4350000, 400000, 220000, [p_xml([r_xml("▼", sz=1200, color=TEAL, bold=True)], align="ctr", spc_after=0)], fill=None, l_ins=0, r_ins=0, t_ins=0, b_ins=0))

    # Tier 4: Data & Storage Split
    s7.append(shape_box(
        16, 550000, 4580000, 4000000, 820000,
        [
            p_xml([r_xml("ORM & MIGRATION LAYER", sz=1150, color=NAVY, bold=True)], align="ctr", spc_after=20),
            p_xml([r_xml("SQLAlchemy 2.x + Alembic Versions", sz=1080, color=TEXT_DARK)], align="ctr", spc_after=0)
        ],
        fill=TEAL_LIGHT, border=TEAL, geom="roundRect", anchor="ctr"
    ))
    s7.append(shape_box(
        17, 4750000, 4580000, 4000000, 820000,
        [
            p_xml([r_xml("FILE & QR VALIDATION SERVICE", sz=1150, color=NAVY, bold=True)], align="ctr", spc_after=20),
            p_xml([r_xml("MIME Signature Check · SHA-256 Hash", sz=1080, color=TEXT_DARK)], align="ctr", spc_after=0)
        ],
        fill=TEAL_LIGHT, border=TEAL, geom="roundRect", anchor="ctr"
    ))

    # Tier 5: SQLite & Local Storage
    s7.append(shape_box(
        18, 550000, 5520000, 4000000, 780000,
        [
            p_xml([r_xml("RELATIONAL DATABASE (SQLite Default)", sz=1150, color=WHITE, bold=True)], align="ctr", spc_after=15),
            p_xml([r_xml("harbour.db · PRAGMA foreign_keys=1 · Composite FKs", sz=1000, color="CBD5E1")], align="ctr", spc_after=0)
        ],
        fill=NAVY, geom="roundRect", anchor="ctr"
    ))
    s7.append(shape_box(
        19, 4750000, 5520000, 4000000, 780000,
        [
            p_xml([r_xml("PRIVATE LOCAL STORAGE (STORAGE_DIR)", sz=1150, color=WHITE, bold=True)], align="ctr", spc_after=15),
            p_xml([r_xml("Protected Attachments & Room/Asset QR PNGs", sz=1000, color="CBD5E1")], align="ctr", spc_after=0)
        ],
        fill=TEAL, geom="roundRect", anchor="ctr"
    ))

    # Right Side Panel: Cross-Cutting Security & Ops
    s7.append(shape_box(
        25, 9000000, 1180000, 2642000, 5120000,
        [
            p_xml([r_xml("SECURITY & OPS", sz=1300, color=TEAL, bold=True)], spc_after=80),
            p_xml([r_xml("Tenant Isolation", sz=1200, color=NAVY, bold=True)], spc_after=20),
            p_xml([r_xml("Composite DB foreign keys & service checks prevent cross-org access.", sz=1050, color=TEXT_DARK)], spc_after=90),
            p_xml([r_xml("Auth Hardening", sz=1200, color=NAVY, bold=True)], spc_after=20),
            p_xml([r_xml("Argon2id hashes, short-lived JWTs, token_version revocation, 30-min reset tokens.", sz=1050, color=TEXT_DARK)], spc_after=90),
            p_xml([r_xml("Observability", sz=1200, color=NAVY, bold=True)], spc_after=20),
            p_xml([r_xml("/api/v1/health & /ready probes, X-Request-ID tracing, nosniff/DENY headers.", sz=1050, color=TEXT_DARK)], spc_after=90),
            p_xml([r_xml("Deployment Assets", sz=1200, color=NAVY, bold=True)], spc_after=20),
            p_xml([r_xml("Multi-stage Dockerfile (non-root), Docker Compose, backup.py & restore.py.", sz=1050, color=TEXT_DARK)], spc_after=0)
        ],
        fill=WHITE, border=BORDER_GREY, geom="roundRect", l_ins=160000, r_ins=160000, t_ins=160000
    ))
    slides_xml.append(wrap_slide(s7))

    # =========================================================================
    # SLIDE 8: FEASIBILITY & RISKS
    # =========================================================================
    s8 = header_chrome(8, "Feasibility, Risks & Mitigations", "Working full-stack foundation verified by automated tests; deployment validation is the next gate")
    s8.append(shape_box(
        10, 550000, 1180000, 11092000, 720000,
        [
            p_xml([
                r_xml("FEASIBILITY STATUS: ", sz=1150, color=TEAL, bold=True),
                r_xml("Coherent React/FastAPI implementation with Alembic migrations, 249 backend pytest tests, 69 frontend tests, container files, and backup/restore scripts.", sz=1200, color=TEXT_DARK, bold=True)
            ], spc_after=0)
        ],
        fill=TEAL_LIGHT, border=TEAL, geom="roundRect", anchor="ctr", l_ins=180000, r_ins=180000
    ))
    s8.append(table_shape(
        15, 550000, 2040000, 11092000, 4250000,
        ["Risk Area", "Severity", "Assessment & Technical Risk", "Implemented / Planned Mitigation"],
        [
            [
                "Cross-Tenant Data Isolation",
                "HIGH",
                "Unauthorized cross-organization access to requests, exports, or files.",
                "Keep authorization in server-side dependencies/services; test every role boundary; audit CSV exports and file/QR resolution paths."
            ],
            [
                "Authentication & Secrets",
                "HIGH",
                "Misconfigured signing secrets, wildcard CORS, or proxy IP spoofing.",
                "Argon2 hashing, token_version revocation, sliding-window rate limits, and fail-fast startup checks for JWT_SECRET_KEY and FRONTEND_ORIGINS."
            ],
            [
                "Upload & Storage Security",
                "MEDIUM",
                "Local storage durability; lack of cloud object storage or antivirus scan.",
                "Private local storage with MIME/size validation & SHA-256 deduplication; establish retention, backup drills, and malware scanning before production."
            ],
            [
                "Database & External SMTP",
                "MEDIUM",
                "SQLite write contention under concurrency; SMTP depends on external setup.",
                "BEGIN IMMEDIATE booking locks; test PostgreSQL migration path; verify end-to-end SMTP delivery for reset links and invitations."
            ],
            [
                "Adoption, Usability & Scope",
                "MEDIUM",
                "Broad 17-phase scope can dilute validation; no live user study yet.",
                "Prioritize core maintenance lifecycle & tenant security; conduct resident, staff, and manager walkthroughs and accessibility checks."
            ]
        ],
        [2300000, 1100000, 3600000, 4092000],
        row_sz=1060, hdr_sz=1150
    ))
    slides_xml.append(wrap_slide(s8))

    # =========================================================================
    # SLIDE 9: PROJECT TIMELINE
    # =========================================================================
    s9 = header_chrome(9, "Project Timeline (Suggested 8-Week Plan)", "Proposed validation and milestone baseline — adjust to supervisor review dates")
    weeks = [
        ("WEEK 1", "Scope & Traceability", "Freeze scope; map requirements to existing API routes, screens, and tests.", " Deliverable: Approved gap list"),
        ("WEEK 2", "Security & Tenant Audit", "Review tenant isolation, role permissions, and sensitive data flows.", " Deliverable: Role/boundary matrix"),
        ("WEEK 3", "Maintenance Lifecycle", "Validate end-to-end maintenance workflow with representative scenarios.", " Deliverable: Demo checklist & defects"),
        ("WEEK 4", "Workspace Modules", "Verify shared-space bookings, announcements, info hub, and invitations.", " Deliverable: Workflow walkthroughs"),
        ("WEEK 5", "Analytics, QR & Files", "Validate role analytics, CSV exports, QR resolution, and attachment access.", " Deliverable: Access & data review"),
        ("WEEK 6", "Deployment & Recovery", "Exercise migrations, backup.py, restore.py, and clean Docker deployment.", " Deliverable: Deploy & restore notes"),
        ("WEEK 7", "Usability & A11y Review", "Conduct usability and accessibility evaluation and fix priority issues.", " Deliverable: Revised UI & findings"),
        ("WEEK 8", "Final Capstone Package", "Consolidate test evidence, limitations, live demo, and final report.", " Deliverable: Final submission package")
    ]
    # Horizontal Connector Lines behind cards
    s9.append(shape_box(10, 1000000, 2350000, 10200000, 45000, fill=TEAL))
    s9.append(shape_box(11, 1000000, 4750000, 10200000, 45000, fill=NAVY))

    for idx, (w_lbl, w_title, w_desc, w_deliv) in enumerate(weeks):
        col = idx % 4
        row = idx // 4
        wx = 550000 + col * 2847000
        wy = 1280000 + row * 2420000
        bid = 20 + idx * 5
        accent = TEAL if row == 0 else NAVY
        s9.append(shape_box(bid, wx, wy, 2550000, 2150000, fill=WHITE, border=BORDER_GREY, geom="roundRect"))
        s9.append(shape_box(
            bid+1, wx + 140000, wy + 130000, 1100000, 360000,
            [p_xml([r_xml(w_lbl, sz=1050, color=WHITE, bold=True)], align="ctr", spc_after=0)],
            fill=accent, geom="roundRect", anchor="ctr"
        ))
        s9.append(shape_box(
            bid+2, wx + 140000, wy + 560000, 2270000, 1480000,
            [
                p_xml([r_xml(w_title, sz=1300, color=NAVY, bold=True)], spc_after=35),
                p_xml([r_xml(w_desc, sz=1080, color=TEXT_DARK)], spc_after=60, line_pct=115000),
                p_xml([r_xml(w_deliv, sz=1000, color=TEAL, bold=True)], spc_after=0)
            ],
            fill=None, l_ins=0, r_ins=0, t_ins=0, b_ins=0
        ))
    slides_xml.append(wrap_slide(s9))

    # =========================================================================
    # SLIDE 10: EXPECTED OUTCOMES
    # =========================================================================
    s10 = header_chrome(10, "Expected Outcomes & Evaluation Plan", "Expected operational benefits and pilot evaluation metrics to measure before claiming impact")
    # Left Column: Expected Outcomes
    s10.append(shape_box(
        10, 550000, 1220000, 5400000, 4050000,
        [
            p_xml([r_xml("EXPECTED OPERATIONAL OUTCOMES", sz=1200, color=TEAL, bold=True)], spc_after=80),
            p_xml([r_xml("1. Clear Maintenance Ownership & History", sz=1350, color=NAVY, bold=True)], spc_after=25),
            p_xml([r_xml("Every request retains a transparent, chronological record of status transitions, staff assignments, and work notes from creation to completion.", sz=1150, color=TEXT_DARK)], spc_after=90),
            p_xml([r_xml("2. Coordinated Multi-Role Communication", sz=1350, color=NAVY, bold=True)], spc_after=25),
            p_xml([r_xml("Residents, staff, and managers interact through structured announcements, in-app notifications, and organization conversations.", sz=1150, color=TEXT_DARK)], spc_after=90),
            p_xml([r_xml("3. Consolidated Organization-Scoped Views", sz=1350, color=NAVY, bold=True)], spc_after=25),
            p_xml([r_xml("Managers gain unified oversight of maintenance queues, shared-space bookings, QR assets, and deterministic analytics within strict tenant boundaries.", sz=1150, color=TEXT_DARK)], spc_after=0)
        ],
        fill=WHITE, border=BORDER_GREY, geom="roundRect", l_ins=200000, r_ins=200000, t_ins=180000
    ))
    # Right Column: Evaluation Metrics
    s10.append(shape_box(
        20, 6242000, 1220000, 5400000, 4050000,
        [
            p_xml([r_xml("PILOT EVALUATION PLAN & METRICS", sz=1200, color="A7F3D0", bold=True)], spc_after=80),
            p_xml([r_xml("• Workflow & Security Verification", sz=1350, color=WHITE, bold=True)], spc_after=25),
            p_xml([r_xml("Test request creation, assignment, status transitions, booking conflicts, invitations, and explicit cross-organization denial (404/403).", sz=1150, color="E2E8F0")], spc_after=90),
            p_xml([r_xml("• Quantitative Pilot Indicators", sz=1350, color=WHITE, bold=True)], spc_after=25),
            p_xml([r_xml("Compare baseline vs. pilot workflows across median time to acknowledge and complete requests, reopened/overdue work, and booking utilization.", sz=1150, color="E2E8F0")], spc_after=90),
            p_xml([r_xml("• Accessibility & Stakeholder Feedback", sz=1350, color=WHITE, bold=True)], spc_after=25),
            p_xml([r_xml("Evaluate keyboard navigation, responsive layouts (375px–1440px), error recovery paths, and participant satisfaction.", sz=1150, color="E2E8F0")], spc_after=0)
        ],
        fill=NAVY, border=TEAL, border_w=19050, geom="roundRect", l_ins=200000, r_ins=200000, t_ins=180000
    ))
    # Bottom Next Steps Bar
    s10.append(shape_box(
        30, 550000, 5450000, 11092000, 820000,
        [
            p_xml([
                r_xml("RECOMMENDED IMMEDIATE SEQUENCE: ", sz=1150, color=NAVY, bold=True),
                r_xml("(1) Establish clean repeatable deployment  →  (2) Run automated suites (249 backend + 69 frontend tests)  →  (3) Complete tenant-boundary review  →  (4) Conduct stakeholder walkthroughs.", sz=1150, color=TEXT_DARK, bold=True)
            ], align="ctr", spc_after=0)
        ],
        fill=TEAL_LIGHT, border=TEAL, geom="roundRect", anchor="ctr", l_ins=160000, r_ins=160000
    ))
    slides_xml.append(wrap_slide(s10))

    return slides_xml

slides_data = build_slides()

with ZipFile(PPTX_PATH, "w", ZIP_DEFLATED) as z:
    z.writestr(
        "[Content_Types].xml",
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>'
        '<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>'
        '<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>'
        + "".join(
            f'<Override PartName="/ppt/slides/slide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
            for i in range(1, 11)
        )
        + "</Types>"
    )
    z.writestr(
        "_rels/.rels",
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>'
        '</Relationships>'
    )
    z.writestr(
        "ppt/presentation.xml",
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<p:presentation xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
        '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
        '<p:sldIdLst>'
        + "".join(f'<p:sldId id="{256+i}" r:id="rId{i+2}"/>' for i in range(10))
        + '</p:sldIdLst>'
        '<p:sldSz cx="12192000" cy="6858000" type="wide"/>'
        '<p:notesSz cx="6858000" cy="9144000"/>'
        '</p:presentation>'
    )
    z.writestr(
        "ppt/_rels/presentation.xml.rels",
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="slideMasters/slideMaster1.xml"/>'
        + "".join(
            f'<Relationship Id="rId{i+2}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide{i+1}.xml"/>'
            for i in range(10)
        )
        + "</Relationships>"
    )
    z.writestr(
        "ppt/slideMasters/slideMaster1.xml",
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<p:sldMaster xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
        '<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
        '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
        '</p:spTree></p:cSld>'
        '<p:clrMap accent1="147D73" accent2="0F2537" accent3="475569" accent4="E6F4F2" accent5="1E3A52" accent6="CBD5E1" bg1="F4F6F9" bg2="FFFFFF" tx1="0F2537" tx2="475569" folHlink="147D73" hlink="147D73"/>'
        '<p:sldLayoutIdLst><p:sldLayoutId id="1" r:id="rId1"/></p:sldLayoutIdLst>'
        '<p:txStyles><p:titleStyle><a:lvl1pPr algn="l"><a:defRPr sz="2400" b="1"/></a:lvl1pPr></p:titleStyle><p:bodyStyle/><p:otherStyle/></p:txStyles>'
        '</p:sldMaster>'
    )
    z.writestr(
        "ppt/slideMasters/_rels/slideMaster1.xml.rels",
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>'
        '</Relationships>'
    )
    z.writestr(
        "ppt/slideLayouts/slideLayout1.xml",
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<p:sldLayout xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" type="blank" preserve="1">'
        '<p:cSld name="Blank"><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
        '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
        '</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>'
    )
    z.writestr(
        "ppt/slideLayouts/_rels/slideLayout1.xml.rels",
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="../slideMasters/slideMaster1.xml"/>'
        '</Relationships>'
    )
    for idx, s_xml in enumerate(slides_data, 1):
        z.writestr(f"ppt/slides/slide{idx}.xml", s_xml)
        z.writestr(
            f"ppt/slides/_rels/slide{idx}.xml.rels",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>'
            '</Relationships>'
        )

print("Created presentation:", PPTX_PATH.resolve())