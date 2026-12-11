"""Build docs/research/competitor-analysis.pdf (simplified competitor analysis + positioning)."""
import sys
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_LEFT
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
                                PageBreak, KeepTogether)
from reportlab.graphics.shapes import Drawing, Rect, String, Line, Circle

OUT = sys.argv[1]
F = "/usr/share/fonts/truetype/dejavu/"
pdfmetrics.registerFont(TTFont("Sans", F + "DejaVuSans.ttf"))
pdfmetrics.registerFont(TTFont("Sans-Bold", F + "DejaVuSans-Bold.ttf"))
pdfmetrics.registerFont(TTFont("Serif-Bold", F + "DejaVuSerif-Bold.ttf"))
from reportlab.pdfbase.pdfmetrics import registerFontFamily
registerFontFamily("Sans", normal="Sans", bold="Sans-Bold", italic="Sans", boldItalic="Sans-Bold")

INK = colors.HexColor("#1c1b19")
MUTED = colors.HexColor("#6b6760")
PAPER = colors.HexColor("#f7f5f0")
RULE = colors.HexColor("#dcd8cf")
ACCENT = colors.HexColor("#4f46e5")
ACCENT_BG = colors.HexColor("#eef0ff")
WARN = colors.HexColor("#9a6700")

s = {
    "title": ParagraphStyle("t", fontName="Serif-Bold", fontSize=22, leading=27, textColor=INK, spaceAfter=4),
    "sub": ParagraphStyle("s", fontName="Sans", fontSize=9, leading=12, textColor=MUTED, spaceAfter=14),
    "h1": ParagraphStyle("h1", fontName="Serif-Bold", fontSize=14, leading=18, textColor=INK, spaceBefore=12, spaceAfter=6),
    "body": ParagraphStyle("b", fontName="Sans", fontSize=9.5, leading=13.5, textColor=INK, spaceAfter=5),
    "small": ParagraphStyle("sm", fontName="Sans", fontSize=7.5, leading=10, textColor=MUTED),
    "cell": ParagraphStyle("c", fontName="Sans", fontSize=8, leading=10.5, textColor=INK),
    "cellb": ParagraphStyle("cb", fontName="Sans-Bold", fontSize=8, leading=10.5, textColor=INK),
    "head": ParagraphStyle("hd", fontName="Sans-Bold", fontSize=7.5, leading=10, textColor=MUTED),
    "big": ParagraphStyle("big", fontName="Serif-Bold", fontSize=12.5, leading=17, textColor=INK),
    "bullet": ParagraphStyle("bl", fontName="Sans", fontSize=9.5, leading=13.5, textColor=INK, leftIndent=10,
                             bulletIndent=0, spaceAfter=3),
}


def P(t, st="body"):
    return Paragraph(t, s[st])


def bullets(items):
    return [Paragraph(i, s["bullet"], bulletText="•") for i in items]


def table(rows, widths, bold_first_col=True, highlight_row=None):
    data = []
    for r, row in enumerate(rows):
        out = []
        for c, v in enumerate(row):
            st = "head" if r == 0 else ("cellb" if c == 0 and bold_first_col else "cell")
            out.append(Paragraph(v, s[st]))
        data.append(out)
    t = Table(data, colWidths=widths, repeatRows=1)
    style = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, INK),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, RULE),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
    ]
    if highlight_row is not None:
        style.append(("BACKGROUND", (0, highlight_row), (-1, highlight_row), ACCENT_BG))
    t.setStyle(TableStyle(style))
    return t


def callout(flowables, bg=ACCENT_BG, border=ACCENT):
    t = Table([[flowables]], colWidths=[174 * mm])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), bg),
        ("LINEBEFORE", (0, 0), (0, -1), 3, border),
        ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    return t


def market_map():
    W, H = 174 * mm, 88 * mm
    d = Drawing(W, H)
    x0, y0, w, h = 30, 22, W - 40, H - 34
    d.add(Rect(x0, y0, w, h, fillColor=colors.white, strokeColor=RULE, strokeWidth=0.6))
    d.add(Rect(x0 + w / 2, y0 + h / 2, w / 2, h / 2, fillColor=ACCENT_BG, strokeColor=None))
    d.add(Line(x0 + w / 2, y0, x0 + w / 2, y0 + h, strokeColor=RULE, strokeDashArray=[2, 2]))
    d.add(Line(x0, y0 + h / 2, x0 + w, y0 + h / 2, strokeColor=RULE, strokeDashArray=[2, 2]))
    d.add(String(x0, 8, "General help (any job, a sector, the resume)", fontName="Sans", fontSize=7, fillColor=MUTED))
    d.add(String(x0 + w, 8, "Help for one specific job  →", fontName="Sans", fontSize=7, fillColor=MUTED,
                 textAnchor="end"))
    lab = String(0, 0, "Student alone  →  Through the placement cell", fontName="Sans", fontSize=7, fillColor=MUTED)
    from reportlab.graphics.shapes import Group
    g = Group(lab)
    g.translate(18, y0 + 6)
    g.rotate(90)
    d.add(g)
    pts = [
        ("Superset", 0.30, 0.88), ("Elevatescape", 0.10, 0.74), ("PlacementPilot", 0.20, 0.66),
        ("LueinHire", 0.32, 0.72), ("Unstop", 0.16, 0.54), ("VMock", 0.38, 0.60),
        ("InsideIIM", 0.10, 0.36), ("Final Round / Big Interview", 0.30, 0.24),
        ("LinkedIn / Naukri", 0.12, 0.10), ("Jobscan / Teal", 0.72, 0.16),
    ]
    for name, px, py in pts:
        cx, cy = x0 + px * w, y0 + py * h
        d.add(Circle(cx, cy, 3, fillColor=MUTED, strokeColor=None))
        d.add(String(cx + 5, cy - 2.5, name, fontName="Sans", fontSize=7.5, fillColor=INK))
    cx, cy = x0 + 0.80 * w, y0 + 0.82 * h
    d.add(Circle(cx, cy, 5.5, fillColor=ACCENT, strokeColor=None))
    d.add(String(cx + 8, cy - 3, "Us", fontName="Sans-Bold", fontSize=9, fillColor=ACCENT))
    d.add(String(x0 + w - 6, y0 + h - 12, "Empty today", fontName="Sans", fontSize=7, fillColor=ACCENT,
                 textAnchor="end"))
    return d


def footer(c, doc):
    c.saveState()
    c.setFont("Sans", 7)
    c.setFillColor(MUTED)
    c.drawString(18 * mm, 10 * mm, "Competitor analysis & positioning · 4 Dec 2026 · internal")
    c.drawRightString(A4[0] - 18 * mm, 10 * mm, str(doc.page))
    c.restoreState()



# ---------------- extra helpers ----------------
YES, PART, NO, UNK = "✓", "◐", "✗", "?"
GREEN = colors.HexColor("#1a7f37")
RED = colors.HexColor("#b42318")


def grid(rows, widths):
    data = []
    for r, row in enumerate(rows):
        out = []
        for c, v in enumerate(row):
            if r == 0:
                out.append(Paragraph(v, s["head"]))
            elif c == 0:
                out.append(Paragraph(v, s["cell"]))
            else:
                col = {YES: GREEN, NO: RED, PART: WARN, UNK: MUTED}.get(v, INK)
                st = ParagraphStyle("g", parent=s["cellb"], alignment=1, textColor=col, fontSize=10)
                out.append(Paragraph(v, st))
        data.append(out)
    t = Table(data, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, INK),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, RULE),
        ("BACKGROUND", (1, 0), (1, -1), ACCENT_BG),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return t


def swot(cells):
    def box(title, items, bg):
        inner = [Paragraph(f"<b>{title}</b>", s["body"])] + [Paragraph(i, s["bullet"], bulletText="•") for i in items]
        return inner
    t = Table([[box(*cells[0], None), box(*cells[1], None)], [box(*cells[2], None), box(*cells[3], None)]],
              colWidths=[87 * mm, 87 * mm])
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BACKGROUND", (0, 0), (0, 0), colors.HexColor("#eef7f0")),
        ("BACKGROUND", (1, 0), (1, 0), colors.HexColor("#fdf0ef")),
        ("BACKGROUND", (0, 1), (0, 1), ACCENT_BG),
        ("BACKGROUND", (1, 1), (1, 1), colors.HexColor("#fdf6e7")),
        ("BOX", (0, 0), (-1, -1), 0.4, RULE), ("INNERGRID", (0, 0), (-1, -1), 2, colors.white),
        ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    return t


def market_map2():
    W, H = 174 * mm, 84 * mm
    d = Drawing(W, H)
    x0, y0, w, h = 30, 22, W - 40, H - 32
    d.add(Rect(x0, y0, w, h, fillColor=colors.white, strokeColor=RULE, strokeWidth=0.6))
    d.add(Rect(x0 + w / 2, y0 + h / 2, w / 2, h / 2, fillColor=ACCENT_BG, strokeColor=None))
    d.add(Line(x0 + w / 2, y0, x0 + w / 2, y0 + h, strokeColor=RULE, strokeDashArray=[2, 2]))
    d.add(Line(x0, y0 + h / 2, x0 + w, y0 + h / 2, strokeColor=RULE, strokeDashArray=[2, 2]))
    d.add(String(x0, 8, "General help (any job, a sector, the resume)", fontName="Sans", fontSize=7, fillColor=MUTED))
    d.add(String(x0 + w, 8, "Help for one specific job  →", fontName="Sans", fontSize=7, fillColor=MUTED,
                 textAnchor="end"))
    from reportlab.graphics.shapes import Group
    g = Group(String(0, 0, "Student alone  →  Through the placement cell", fontName="Sans", fontSize=7,
                     fillColor=MUTED))
    g.translate(18, y0 + 4)
    g.rotate(90)
    d.add(g)
    pts = [
        ("Superset", 0.30, 0.88), ("Elevatescape", 0.08, 0.74), ("PlacementPilot", 0.18, 0.64),
        ("LueinHire", 0.32, 0.72), ("Unstop", 0.12, 0.55), ("VMock", 0.38, 0.60),
        ("InsideIIM", 0.08, 0.36), ("Final Round / Big Interview", 0.26, 0.24),
        ("LinkedIn / Naukri", 0.08, 0.10), ("Jobscan / Teal", 0.62, 0.20), ("ChatGPT (free)", 0.78, 0.34),
    ]
    for name, px, py in pts:
        cx, cy = x0 + px * w, y0 + py * h
        d.add(Circle(cx, cy, 3, fillColor=MUTED, strokeColor=None))
        d.add(String(cx + 5, cy - 2.5, name, fontName="Sans", fontSize=7.5, fillColor=INK))
    cx, cy = x0 + 0.80 * w, y0 + 0.80 * h
    d.add(Circle(cx, cy, 5.5, fillColor=ACCENT, strokeColor=None))
    d.add(String(cx + 8, cy - 3, "Us", fontName="Sans-Bold", fontSize=9, fillColor=ACCENT))
    d.add(String(x0 + w - 6, y0 + h - 12, "Empty today", fontName="Sans", fontSize=7, fillColor=ACCENT,
                 textAnchor="end"))
    return d


story = []

# ================= Page 1: summary =================
story += [
    P("Competitor analysis &amp; positioning", "title"),
    P("India placement and early-career market · 4 Dec 2026 · ₹93 = $1 · "
      "⚠ = third-party estimate; everything else is from the company's own site or official data", "sub"),
    callout([
        P("<b>In one minute</b>", "body"),
        *bullets([
            "<b>Don't sell “placement software”.</b> Superset already runs placements at 1,400+ colleges, "
            "including the IIMs.",
            "<b>The open gap:</b> nobody helps a student get ready for <b>one specific job</b> "
            "(find it, see the fit, close the gaps, prepare for that company), working <b>through the "
            "placement cell</b>.",
            "<b>Best first buyer:</b> placement cells at <b>mid-tier B-schools</b>. Few recruiters visit them, so "
            "students hunt off-campus alone.",
            "<b>Position:</b> the placement cell's <b>off-campus engine</b>, sold as an add-on. "
            "Institutes: ₹229–279 per student a month (Standard). Students: ₹299 or ₹499 a month.",
            "<b>Price risk:</b> billed all year, 100 students on Standard cost ₹3.3 lakh a year, several times what "
            "colleges seem to pay Superset (≈ ₹77k per college, page 4). Decide how to bill before selling.",
            "<b>Next step:</b> talk to 5 placement heads before building more (page 7).",
        ]),
    ]),
    P("1. Who has the problem?", "h1"),
    table([
        ["Segment", "Their real problem", "Who helps them today", "Fit for us"],
        ["Top B-schools (IIMs, XLRI, SPJIMR)", "Managing many recruiters, drives and offers",
         "Superset", "<b>Low</b>: jobs come to them"],
        ["Mid-tier B-schools and colleges", "Too few recruiters on campus; students not ready for "
         "the jobs that exist", "Excel, Unstop, content libraries", "<b>High</b>"],
        ["Students on their own", "Find jobs, fix the resume, prepare", "LinkedIn, Naukri, ChatGPT, "
         "Jobscan", "<b>Medium</b>: lots of free options"],
        ["Company recruiters", "Screening many resumes", "Naukri, Zoho, Manatal, Skima",
         "<b>Low</b>: crowded, a different buyer"],
    ], [38 * mm, 50 * mm, 46 * mm, 40 * mm], highlight_row=2),
    Spacer(1, 4),
    P("Why mid-tier: Superset added off-campus jobs, and its users ask for “more new job listings”. "
      "Academic studies of tier-2/3 B-schools report recruiters struggling to hire their graduates. These are "
      "<b>signals, not proof</b>.", "small"),
]

# ================= Page 2: map + competitors =================
story += [PageBreak(),
          P("2. Market map", "h1"),
          P("Two questions sort every competitor: is the help for one specific job, and does it reach the student "
            "through the placement cell? The top-right corner is empty.", "body"),
          market_map2(),
          P("Positions are our judgement from each product's own pages. ChatGPT can match any resume to a job "
            "for free, but the student has to do all the work alone.", "small"),
          P("3. Competitors at a glance", "h1"),
          table([
              ["Competitor", "What it is", "Price", "Credibility"],
              ["Superset", "Placement software + prep", "Quote only; est. ₹6–24 L a year per college ⚠",
               "1,400+ colleges incl. IIMs; Great Learning-owned; SOC 2, ISO 27001"],
              ["Unstop", "Competitions + campus hiring", "Free to colleges; Pro ₹2k–11k a year ⚠",
               "~19M students, 20k colleges; $5M raised ⚠"],
              ["InsideIIM", "MBA media + community", "Not public", "8 L members, 100+ B-school partners"],
              ["Elevatescape", "MBA content by sector", "₹3,600 per student a year", "Welingkar is the anchor client"],
              ["PlacementPilot", "Readiness software", "₹25k–55k a month (≈ ₹350–600 per student a year)",
               "New; no named clients"],
              ["LueinHire", "AI mock interviews", "₹199 per student per cycle", "New"],
              ["Jobscan / VMock", "Resume checkers", "Jobscan $49.95 a month ⚠; VMock quote", "Global brands"],
              ["Final Round / Big Interview", "Interview practice", "$25+ a month; $39 for 30 days",
               "10M / 2M users (own claims)"],
              ["LinkedIn / Naukri", "Job boards", "Premium ~₹1.4–1.9k a month ⚠", "Market leaders"],
              ["ChatGPT and similar", "General AI assistant", "Free tier", "Used by most students"],
          ], [33 * mm, 40 * mm, 52 * mm, 49 * mm]),
          ]

# ================= Page 3: feature grid + reviews =================
story += [PageBreak(),
          P("4. Feature comparison", "h1"),
          P("✓ has it · ◐ partly · ✗ no · ? not checked", "small"),
          Spacer(1, 3),
          grid([
              ["Feature", "Us", "Superset", "Unstop", "Elevate-<br/>scape", "Placement-<br/>Pilot / Luein", "Jobscan /<br/>VMock",
               "ChatGPT"],
              ["Job openings for students", YES, YES, YES, NO, NO, NO, NO],
              ["Each student's match to a specific job", YES, PART, PART, NO, NO, YES, PART],
              ["Prep for that company", YES, PART, NO, PART, NO, NO, PART],
              ["Practice questions from that job's requirements", YES, NO, UNK, NO, NO, NO, PART],
              ["Team approves what students see", YES, PART, NO, NO, NO, NO, NO],
              ["Analytics for the placement cell", YES, YES, UNK, NO, YES, NO, NO],
              ["AI mock interview (voice / video)", NO, YES, YES, PART, YES, NO, PART],
              ["Aptitude / skills tests", NO, YES, YES, YES, YES, NO, NO],
              ["Drives, rounds and offers", NO, YES, PART, NO, NO, NO, NO],
              ["Resume builder / rewrite", NO, YES, UNK, NO, NO, YES, YES],
              ["Mobile app", NO, YES, UNK, YES, NO, NO, YES],
              ["Security certificates (SOC 2 / ISO)", NO, YES, UNK, NO, NO, UNK, YES],
          ], [46 * mm, 12 * mm, 18 * mm, 16 * mm, 20 * mm, 24 * mm, 19 * mm, 19 * mm]),
          Spacer(1, 3),
          P("Superset's job-to-resume match is for employers; for students it only gives a general resume check. "
            "ChatGPT can do most things if the student knows what to ask.", "small"),
          P("5. What users complain about (Superset)", "h1"),
          P("App Store: 4.1 from 554 ratings. Google Play: ~4.3 from ~8,500 reviews ⚠. The complaints we "
            "could read:", "body"),
          table([
              ["Complaint", "What it cost them", "What we should do"],
              ["Notifications don't arrive", "Missed new companies and updates",
               "Make alerts reliable: email + in-app, with a delivery check"],
              ["Students can't edit their own details; only the placement office can",
               "Missed a registration deadline", "Students own their profile; the cell can see and lock fields"],
              ["Support doesn't reply", "Stuck with no way forward", "Show clear errors with a next step"],
              ["Marked “not eligible” for jobs that fit", "Couldn't apply",
               "Explain <b>why</b> for every requirement (we already do)"],
              ["Audio problems in interviews held on the platform", "Lost an interview",
               "If we add voice practice, it's practice only and never a real interview"],
          ], [55 * mm, 45 * mm, 74 * mm], bold_first_col=False),
          P("A small sample of the reviews we could see. A sign of where Superset is weak, not proof.", "small"),
          ]

# ================= Page 4: market size + SWOT =================
story += [PageBreak(),
          P("6. How big is the market?", "h1"),
          P("AICTE data on management education (excludes IIMs and courses run by universities):", "body"),
          table([
              ["", "2025-26", "2026-27"],
              ["Colleges", "3,477", "3,634"],
              ["Approved seats", "4,90,049", "5,13,453"],
              ["Students enrolled", "3,19,317", "not published yet"],
              ["Seats left empty", "34.8%", "—"],
          ], [60 * mm, 40 * mm, 40 * mm]),
          Spacer(1, 6),
          table([
              ["Level", "How we got it", "Students", "₹ a year at Standard (₹229–279 a student a month)"],
              ["All AICTE management students", "Enrolled in a year (2025-26)", "≈ 3.2 lakh", "≈ ₹88–107 crore"],
              ["Private colleges only", "86% of seats are private (2026-27)", "≈ 2.7 lakh", "≈ ₹75–92 crore"],
              ["Our 2-year target", "20 colleges × 300 students (a goal, not data)", "6,000", "≈ ₹1.6–2.0 crore"],
          ], [45 * mm, 62 * mm, 27 * mm, 40 * mm], highlight_row=3),
          Spacer(1, 4),
          *bullets([
              "<b>Price check:</b> Superset's FY25 revenue was ₹10.8 crore ⚠ across 1,400+ colleges: ≈ ₹77k per "
              "college a year, and part of that comes from employers. Our Standard plan for 100 students is "
              "₹3.3 lakh a year if billed all year. Colleges may expect far less, so test the price in the pilot.",
              "<b>These are ceilings.</b> They assume 12 months of billing. A 6-month placement season halves them. "
              "Engineering and other programmes add more (our openings already have an engineering track).",
              "<b>A third of seats are empty.</b> Colleges compete for admissions, and placement results help fill "
              "seats. That is likely why a placement cell would pay.",
          ]),
          P("Source: Careers360 report of AICTE tables, 1 Dec 2026. Enrolled students may include BBA/BMS (under "
            "AICTE since 2024-25). We count one year per student (the placement year).", "small"),
          P("7. SWOT: our position, honestly", "h1"),
          swot([
              ("Strengths", [
                  "A match to each job, with a reason for every requirement",
                  "Prep and practice built for that job and company",
                  "Openings gathered automatically from 76 careers sites",
                  "Low running cost: one AI call per job, shared by every student",
              ]),
              ("Weaknesses", [
                  "No clients, brand or reviews yet",
                  "No mock interviews, tests or mobile app",
                  "No security certificates",
                  "Depends on careers sites staying readable",
              ]),
              ("Opportunities", [
                  "3,634 colleges, a third of seats empty: colleges need placement results",
                  "Superset's students complain about alerts and support",
                  "Engineering and other programmes to grow beyond MBA",
              ]),
              ("Threats", [
                  "Superset could point its employer matching (TalentLens) at students",
                  "Unstop is free for colleges",
                  "ChatGPT makes “match my resume” free",
                  "India's DPDP Act: student data rules",
              ]),
          ]),
          ]

# ================= Page 5: difference + positioning =================
story += [PageBreak(),
          P("8. How we're different", "h1"),
          table([
              ["What we do", "Does anyone else?"],
              ["Show each student how they match <b>each job</b>, with a reason for every requirement",
               "Not for students. Employer tools do this (Superset TalentLens, Skima). ChatGPT does it only if "
               "the student asks"],
              ["Write practice questions from that job, ordered by <b>the student's own gaps</b>",
               "No. Superset's mock interviews ask general questions"],
              ["A prep pack for <b>that company</b> (profile, news, videos), approved by the cell",
               "No. Others work by sector or are general"],
              ["Openings from 76 named company careers sites, with apply-by dates, chosen by the cell",
               "Partly. Superset has job alerts but doesn't say where the jobs come from"],
          ], [92 * mm, 82 * mm], bold_first_col=False),
          Spacer(1, 3),
          P("<b>Don't claim</b> “AI resume scoring” or “job aggregation” on their own. Others already have both.",
            "body"),
          P("<b>Our answer to “students can just use ChatGPT”:</b> ChatGPT doesn't find the openings, doesn't "
            "know the company, and doesn't show the placement cell who is ready.", "body"),
          P("9. Positioning", "h1"),
          callout([
              P("Job-ready, one job at a time.", "big"),
              Spacer(1, 4),
              P("<b>For</b> placement cells at mid-tier colleges whose students need more jobs than campus drives "
                "bring, <b>we are</b> the off-campus placement engine. It brings real openings, shows each "
                "student how they fit each job, and prepares them for that company. <b>Unlike</b> Superset, which "
                "runs on-campus drives, or tools that give a general resume score, we work one job at a time, and "
                "the cell sees who is ready before they apply.", "body"),
          ]),
          Spacer(1, 6),
          table([
              ["", "Superset / Unstop", "Elevatescape / InsideIIM", "Jobscan / ChatGPT", "Us"],
              ["Built around", "The placement drive", "The sector", "The resume", "<b>The job</b>"],
              ["Answers", "Who applied, who got an offer?", "What should I know about banking?",
               "Is my resume good?", "<b>Am I a fit for this job, and how do I get ready?</b>"],
          ], [22 * mm, 36 * mm, 38 * mm, 32 * mm, 46 * mm]),
          P("10. How to sell it", "h1"),
          *bullets([
              "<b>Add-on, not a replacement.</b> The cell keeps Superset or Excel for drives. We add the openings, "
              "the match for each job, and prep for each job.",
              "<b>Start small:</b> one MBA / PGDM programme at a mid-tier college as a pilot.",
              "<b>Price:</b> lead with the institute plan (below). Students whose college doesn't buy can pay "
              "themselves.",
              "<b>Proof:</b> after the pilot, report openings matched per student, the share who practised, "
              "and shortlists.",
          ]),
          KeepTogether([
              P("11. Our prices and how they compare", "h1"),
              P("Per month, before GST. A scoring = one student's match against one job.", "small"),
              Spacer(1, 3),
              table([
                  ["Plan", "Jobs / checks a month", "Students", "100 students (institute)", "500", "1,000"],
                  ["Free", "3", "₹0", "—", "—", "—"],
                  ["Standard", "30", "₹299", "₹279 each (₹27,900)", "₹249 each", "₹229 each"],
                  ["Intensive", "100", "₹499", "₹449 each (₹44,900)", "₹399 each", "₹359 each"],
              ], [24 * mm, 26 * mm, 20 * mm, 44 * mm, 30 * mm, 30 * mm]),
              Spacer(1, 6),
              table([
                  ["Paid by the college", "Per student a year", "", "Paid by the student", "Per month"],
                  ["PlacementPilot", "₹350–600", "", "PrepGrid", "≈ ₹42 ⚠"],
                  ["LueinHire", "≈ ₹995", "", "Unstop Pro", "≈ ₹170–920 ⚠"],
                  ["Big Interview", "≈ ₹1,000–1,800 ⚠", "", "<b>Us: Standard / Intensive</b>", "<b>₹299 / ₹499</b>"],
                  ["<b>Us: Standard</b> (6-month season)", "<b>₹1,374–1,674</b>", "", "LinkedIn Premium", "₹1,400–1,900 ⚠"],
                  ["Elevatescape (student pays)", "₹3,600", "", "Teal+", "≈ ₹2,700 ⚠"],
                  ["<b>Us: Intensive</b> (6-month season)", "<b>₹2,154–2,694</b>", "", "Jobscan", "≈ ₹2,800–4,600 ⚠"],
              ], [42 * mm, 34 * mm, 6 * mm, 52 * mm, 40 * mm], bold_first_col=False),
              Spacer(1, 4),
              P("Colleges are billed for the students who join, during the placement-season months they choose "
                "(6 by default; 12 months are billed as 10). <b>Students:</b> cheaper than global tools, mid-range "
                "for India; resume fixes come with the paid plans. <b>Colleges:</b> mid-range per student, above "
                "PlacementPilot, so the pilot report must show the value per job.", "body"),
          ]),
          ]

# ================= Page 6: build =================
story += [
          P("12. What to build next", "h1"),
          P("Rule: build it only if it uses our per-job match, so it beats the general version.", "body"),
          table([
              ["#", "Feature", "Copies", "Why ours is better", "Effort"],
              ["1", "Job alerts ranked by match", "Superset job alerts",
               "A weekly email of new openings ranked by each student's own fit. Reliable, which Superset's "
               "users say theirs isn't", "Small"],
              ["2", "Interview experiences from seniors", "Superset Student Mentors",
               "The cell approves them; they appear in that company's prep", "Small"],
              ["3", "Graded practice answers", "Superset InterviewEdge, LueinHire",
               "Each answer checked against that requirement in the job, not general questions", "Medium"],
              ["4", "Application tracking", "Superset's drive funnel",
               "Applied → shortlisted → offer, linked to practice. This proves our value", "Medium"],
              ["5", "Resume fixes for a job", "Jobscan, VMock",
               "“Add this if true” for each missing requirement; never invents experience", "Medium"],
              ["6", "Trust pack", "Superset's SOC 2 / ISO",
               "A privacy page under India's DPDP Act, data kept in India, resume deletion", "Small"],
          ], [7 * mm, 37 * mm, 35 * mm, 72 * mm, 23 * mm], bold_first_col=False),
          Spacer(1, 6),
          P("<b>Don't build:</b> aptitude test banks (Unstop owns PerspectAI), competitions, a live interview "
            "“copilot” (it helps students cheat), Superset-style drive management, or a recruiter sourcing "
            "database.", "body"),
          ]

# ================= Page 7: interviews =================
story += [PageBreak(), P("13. Check the market first: placement-head interviews", "h1"),
          P("<b>Who:</b> 5 placement heads at mid-tier MBA / PGDM colleges. <b>How long:</b> 30 minutes. "
            "<b>Rule:</b> ask about last year, not opinions. Show the product only at the end.", "body"),
          table([
              ["#", "Question", "What we learn"],
              ["1", "How many students were in last year's batch? How many got placed, and how many of those "
                    "through campus drives?", "How big the off-campus gap is"],
              ["2", "How did the others find their jobs?", "Whether openings are the real problem"],
              ["3", "How do you share off-campus openings today (WhatsApp, email, a portal)?",
               "What we replace"],
              ["4", "What did you do last year to prepare students for a specific company?", "Whether per-job prep "
                                                                                              "is valued"],
              ["5", "Which tools do you pay for today, and from which budget?", "Who signs, and how much"],
              ["6", "What would make you say placements went well this year?", "The result we must report"],
              ["7", "(After a demo) Would you pilot this with one programme for a term? Standard is ₹229–279 per "
                    "student a month: how does that fit your budget?", "Pilot and price"],
          ], [7 * mm, 112 * mm, 55 * mm], bold_first_col=False),
          Spacer(1, 6),
          callout([
              P("<b>Go</b> if at least 3 of 5 say off-campus placements matter <b>and</b> 2 agree to a pilot. "
                "<b>Rethink</b> if most say campus drives are enough, or they only want drive management "
                "(that's Superset's market).", "body"),
          ]),
          P("Still unverified", "h1"),
          P("Superset's real quote and student app (needs a login) · Unstop's offer to colleges · VMock in India · "
            "exact Jobscan and Teal prices. Full notes and sources: docs/research/competitors.md.", "small"),
          ]

doc = SimpleDocTemplate(OUT, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                        topMargin=16 * mm, bottomMargin=18 * mm,
                        title="Competitor analysis & positioning", author="jd-scorer")
doc.build(story, onFirstPage=footer, onLaterPages=footer)
print("ok", OUT)
