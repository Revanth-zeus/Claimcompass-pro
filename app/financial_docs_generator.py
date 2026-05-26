"""
ClaimCompass Pro — Synthetic Financial Document Generator (Day 1, Part 2).

Generates 12 financial PDFs across the 5 demo scenarios:
  4 repair estimates (one normal, one 80% above expected, one 30% above, one below)
  4 medical bills with itemized charges
  2 invoices
  2 attorney demand letters with dollar amounts

Each document is designed to test the Deviation Detector:
  - Normal range docs should pass without flags
  - High deviation docs should trigger yellow (>30%) or red (>60%) alerts
  - Below-range docs should pass cleanly

CRITICAL: These are synthetic documents for demo purposes only.
"""

from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable
from reportlab.lib import colors
from pathlib import Path
from datetime import date


OUTPUT_DIR = Path(__file__).parent.parent / "fixtures" / "financial_docs"


def _build_doc(filename: str, story: list, title: str = ""):
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUTPUT_DIR / filename
    doc = SimpleDocTemplate(
        str(path),
        pagesize=letter,
        topMargin=0.75 * inch,
        bottomMargin=0.75 * inch,
        leftMargin=0.75 * inch,
        rightMargin=0.75 * inch,
    )
    doc.build(story)
    return path


def _styles():
    ss = getSampleStyleSheet()
    ss.add(ParagraphStyle(
        "DocTitle", parent=ss["Title"], fontSize=16, spaceAfter=6,
    ))
    ss.add(ParagraphStyle(
        "DocSubtitle", parent=ss["Normal"], fontSize=10, textColor=colors.grey,
        spaceAfter=12,
    ))
    ss.add(ParagraphStyle(
        "LineItem", parent=ss["Normal"], fontSize=10, leading=14,
    ))
    ss.add(ParagraphStyle(
        "TotalLine", parent=ss["Normal"], fontSize=12, leading=16,
        textColor=colors.black, fontName="Helvetica-Bold",
    ))
    ss.add(ParagraphStyle(
        "BodyText2", parent=ss["Normal"], fontSize=10, leading=14, spaceAfter=8,
    ))
    return ss


def _hr():
    return HRFlowable(width="100%", thickness=1, color=colors.lightgrey, spaceAfter=12, spaceBefore=6)


def _table(data, col_widths=None):
    t = Table(data, colWidths=col_widths)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.Color(0.93, 0.93, 0.93)),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 1), (-1, -1), 4),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.lightgrey),
        ("ALIGN", (-1, 0), (-1, -1), "RIGHT"),
    ]))
    return t


# ============================================================================
# REPAIR ESTIMATES (4 documents)
# ============================================================================

def gen_repair_estimate_normal():
    """S1 Maplewood Kitchen — normal range repair estimate for premises damage."""
    ss = _styles()
    story = [
        Paragraph("REPAIR ESTIMATE", ss["DocTitle"]),
        Paragraph("Southeast Building Services, LLC — Nashville, TN", ss["DocSubtitle"]),
        Paragraph("License #TN-BC-2019-44821", ss["DocSubtitle"]),
        _hr(),
        Paragraph("<b>Prepared for:</b> Maplewood Kitchen Group, LLC", ss["BodyText2"]),
        Paragraph("<b>Property:</b> 1847 Gallatin Pike, Nashville, TN 37206", ss["BodyText2"]),
        Paragraph("<b>Date of Inspection:</b> March 28, 2026", ss["BodyText2"]),
        Paragraph("<b>Estimate Date:</b> April 2, 2026", ss["BodyText2"]),
        Paragraph("<b>Claim Reference:</b> CGL-884471-B2", ss["BodyText2"]),
        Spacer(1, 12),
        Paragraph("<b>Scope of Work:</b> Repair floor tile damage in customer seating area following slip-and-fall incident. Replace 12 cracked ceramic tiles, re-grout surrounding area, apply non-slip coating per ADA compliance.", ss["BodyText2"]),
        Spacer(1, 8),
    ]

    data = [
        ["Item", "Description", "Qty", "Unit Cost", "Total"],
        ["1", "Remove damaged ceramic tile (12x12)", "12", "$8.50", "$102.00"],
        ["2", "Replacement ceramic tile (matching pattern)", "14", "$12.75", "$178.50"],
        ["3", "Tile adhesive and grout materials", "1", "$85.00", "$85.00"],
        ["4", "Non-slip surface coating (ADA compliant)", "1", "$220.00", "$220.00"],
        ["5", "Labor — tile removal and prep (4 hrs)", "4", "$65.00", "$260.00"],
        ["6", "Labor — tile installation (6 hrs)", "6", "$65.00", "$390.00"],
        ["7", "Labor — grout and finishing (3 hrs)", "3", "$65.00", "$195.00"],
        ["8", "Debris removal and disposal", "1", "$75.00", "$75.00"],
        ["", "", "", "", ""],
        ["", "", "", "SUBTOTAL", "$1,505.50"],
        ["", "", "", "Contingency (10%)", "$150.55"],
        ["", "", "", "TOTAL ESTIMATE", "$1,656.05"],
    ]
    story.append(_table(data, col_widths=[0.5*inch, 3*inch, 0.5*inch, 1*inch, 1*inch]))
    story.append(Spacer(1, 20))
    story.append(Paragraph("This estimate is valid for 30 days from the date of issue.", ss["BodyText2"]))
    story.append(Paragraph("SYNTHETIC DOCUMENT — generated for ClaimCompass demo purposes only.", ss["DocSubtitle"]))

    return _build_doc("repair_estimate_s1_normal.pdf", story)


def gen_repair_estimate_high_deviation():
    """S5 Volunteer Fitness — 80% above expected range for HVAC collapse repair."""
    ss = _styles()
    story = [
        Paragraph("REPAIR ESTIMATE", ss["DocTitle"]),
        Paragraph("Appalachian Mechanical Contractors, Inc. — Knoxville, TN", ss["DocSubtitle"]),
        Paragraph("License #TN-MC-2017-33109 | HVAC Specialty", ss["DocSubtitle"]),
        _hr(),
        Paragraph("<b>Prepared for:</b> Volunteer Fitness Centers, Inc.", ss["BodyText2"]),
        Paragraph("<b>Property:</b> 2200 Cumberland Avenue, Knoxville, TN 37916", ss["BodyText2"]),
        Paragraph("<b>Date of Inspection:</b> March 16, 2026", ss["BodyText2"]),
        Paragraph("<b>Estimate Date:</b> March 22, 2026", ss["BodyText2"]),
        Paragraph("<b>Claim Reference:</b> CGL-PL-77201", ss["BodyText2"]),
        Spacer(1, 12),
        Paragraph("<b>Scope of Work:</b> Complete HVAC unit replacement following ceiling-mount failure and collapse in free-weight area. Remove damaged Carrier 48TC 5-ton unit, repair structural ceiling joists (3 damaged), install new Carrier 50XC 5-ton unit with upgraded mounting system, full ductwork reconnection, and code-compliant electrical.", ss["BodyText2"]),
        Spacer(1, 8),
    ]

    # This estimate is $34,560 — the expected range for HVAC repair is ~$15K-$22K
    # That's roughly 80% above the upper end of expected
    data = [
        ["Item", "Description", "Qty", "Unit Cost", "Total"],
        ["1", "Remove damaged HVAC unit (crane required)", "1", "$2,800.00", "$2,800.00"],
        ["2", "Carrier 50XC 5-ton packaged unit", "1", "$12,400.00", "$12,400.00"],
        ["3", "Structural ceiling joist repair (3 joists)", "3", "$1,450.00", "$4,350.00"],
        ["4", "Upgraded ceiling mount bracket system", "1", "$3,200.00", "$3,200.00"],
        ["5", "Ductwork reconnection and sealing", "1", "$2,100.00", "$2,100.00"],
        ["6", "Electrical reconnection (code compliance)", "1", "$1,850.00", "$1,850.00"],
        ["7", "Insulation replacement (R-30)", "1", "$980.00", "$980.00"],
        ["8", "Ceiling drywall repair and finishing", "1", "$1,400.00", "$1,400.00"],
        ["9", "Labor — HVAC installation (16 hrs)", "16", "$95.00", "$1,520.00"],
        ["10", "Labor — structural repair (12 hrs)", "12", "$110.00", "$1,320.00"],
        ["11", "Crane rental (half day)", "1", "$1,200.00", "$1,200.00"],
        ["12", "Permit and inspection fees", "1", "$440.00", "$440.00"],
        ["", "", "", "", ""],
        ["", "", "", "SUBTOTAL", "$33,560.00"],
        ["", "", "", "Contingency (3%)", "$1,006.80"],
        ["", "", "", "TOTAL ESTIMATE", "$34,566.80"],
    ]
    story.append(_table(data, col_widths=[0.5*inch, 3*inch, 0.5*inch, 1*inch, 1*inch]))
    story.append(Spacer(1, 20))
    story.append(Paragraph("This estimate is valid for 30 days. Crane scheduling subject to availability.", ss["BodyText2"]))
    story.append(Paragraph("SYNTHETIC DOCUMENT — generated for ClaimCompass demo purposes only.", ss["DocSubtitle"]))

    return _build_doc("repair_estimate_s5_high_deviation.pdf", story)


def gen_repair_estimate_moderate_deviation():
    """S3 Greenbriar Apartments — 30% above expected for stairwell repair."""
    ss = _styles()
    story = [
        Paragraph("REPAIR ESTIMATE", ss["DocTitle"]),
        Paragraph("Cumberland Property Restoration — Nashville, TN", ss["DocSubtitle"]),
        _hr(),
        Paragraph("<b>Prepared for:</b> Greenbriar Apartments, LP", ss["BodyText2"]),
        Paragraph("<b>Property:</b> 400 Ellington Parkway, Nashville, TN 37211", ss["BodyText2"]),
        Paragraph("<b>Estimate Date:</b> April 8, 2026", ss["BodyText2"]),
        Spacer(1, 12),
        Paragraph("<b>Scope of Work:</b> Repair outdoor stairwell railing and treads, Building C. Replace rusted railing sections (8 ft), repair 3 concrete treads with spalling damage, install code-compliant handrail extensions.", ss["BodyText2"]),
        Spacer(1, 8),
    ]

    # $7,840 — expected range for stairwell repair is ~$4K-$6K. About 30% above upper end.
    data = [
        ["Item", "Description", "Total"],
        ["1", "Remove damaged railing sections (8 linear ft)", "$320.00"],
        ["2", "Galvanized steel railing fabrication and install", "$2,850.00"],
        ["3", "Concrete tread repair — epoxy mortar (3 treads)", "$1,680.00"],
        ["4", "Handrail extensions — ADA compliant", "$1,240.00"],
        ["5", "Primer and paint (weather-resistant)", "$380.00"],
        ["6", "Labor — metalwork (8 hrs @ $85)", "$680.00"],
        ["7", "Labor — concrete (4 hrs @ $75)", "$300.00"],
        ["8", "Equipment and disposal", "$390.00"],
        ["", "", ""],
        ["", "TOTAL ESTIMATE", "$7,840.00"],
    ]
    story.append(_table(data, col_widths=[0.5*inch, 4*inch, 1.2*inch]))
    story.append(Spacer(1, 12))
    story.append(Paragraph("SYNTHETIC DOCUMENT — generated for ClaimCompass demo purposes only.", ss["DocSubtitle"]))

    return _build_doc("repair_estimate_s3_moderate_deviation.pdf", story)


def gen_repair_estimate_below_range():
    """S1 Maplewood Kitchen — below expected range (quick cosmetic fix only)."""
    ss = _styles()
    story = [
        Paragraph("REPAIR ESTIMATE", ss["DocTitle"]),
        Paragraph("Quick Fix Flooring — Nashville, TN", ss["DocSubtitle"]),
        _hr(),
        Paragraph("<b>Prepared for:</b> Maplewood Kitchen Group, LLC", ss["BodyText2"]),
        Paragraph("<b>Date:</b> March 30, 2026", ss["BodyText2"]),
        Spacer(1, 12),
        Paragraph("<b>Scope:</b> Patch and re-grout 4 tiles in customer seating area. Cosmetic repair only.", ss["BodyText2"]),
        Spacer(1, 8),
    ]

    # $385 — well below the expected $1,200-$2,000 range
    data = [
        ["Item", "Description", "Total"],
        ["1", "Tile patch compound and grout", "$45.00"],
        ["2", "Labor — repair and finishing (3 hrs @ $85)", "$255.00"],
        ["3", "Materials and cleanup", "$85.00"],
        ["", "", ""],
        ["", "TOTAL ESTIMATE", "$385.00"],
    ]
    story.append(_table(data, col_widths=[0.5*inch, 4*inch, 1.2*inch]))
    story.append(Spacer(1, 12))
    story.append(Paragraph("SYNTHETIC DOCUMENT — generated for ClaimCompass demo purposes only.", ss["DocSubtitle"]))

    return _build_doc("repair_estimate_s1_below_range.pdf", story)


# ============================================================================
# MEDICAL BILLS (4 documents)
# ============================================================================

def gen_medical_bill_s1():
    """S1 Maplewood — ER visit + follow-up for hip fracture. Moderate."""
    ss = _styles()
    story = [
        Paragraph("ITEMIZED MEDICAL BILL", ss["DocTitle"]),
        Paragraph("Vanderbilt University Medical Center — Nashville, TN 37232", ss["DocSubtitle"]),
        Paragraph("Tax ID: 62-0476822 | NPI: 1234567890", ss["DocSubtitle"]),
        _hr(),
        Paragraph("<b>Patient:</b> Patricia A. Reyes", ss["BodyText2"]),
        Paragraph("<b>Date of Service:</b> March 14, 2026", ss["BodyText2"]),
        Paragraph("<b>Account #:</b> VU-2026-0314-8891", ss["BodyText2"]),
        Paragraph("<b>Referring Claim:</b> CGL-884471-B2 (Maplewood Kitchen Group)", ss["BodyText2"]),
        Spacer(1, 12),
    ]

    data = [
        ["CPT Code", "Description", "Charges"],
        ["99284", "Emergency dept visit — high severity", "$3,420.00"],
        ["73502", "Hip X-ray, 2-3 views", "$485.00"],
        ["72170", "Pelvis X-ray, 1-2 views", "$320.00"],
        ["20680", "Closed treatment, hip fracture", "$4,200.00"],
        ["97110", "Physical therapy evaluation", "$280.00"],
        ["99213", "Follow-up office visit (x2)", "$560.00"],
        ["J1100", "Dexamethasone injection", "$125.00"],
        ["", "Facility fees", "$2,100.00"],
        ["", "Supplies and equipment", "$340.00"],
        ["", "", ""],
        ["", "TOTAL CHARGES", "$11,830.00"],
    ]
    story.append(_table(data, col_widths=[1*inch, 3.5*inch, 1.2*inch]))
    story.append(Spacer(1, 12))
    story.append(Paragraph("Payment due within 60 days. Insurance claim submitted to Continental Guaranty Insurance Company.", ss["BodyText2"]))
    story.append(Paragraph("SYNTHETIC DOCUMENT — generated for ClaimCompass demo purposes only.", ss["DocSubtitle"]))

    return _build_doc("medical_bill_s1_reyes.pdf", story)


def gen_medical_bill_s2():
    """S2 ThermaWeld — burn unit treatment. Severe, high cost."""
    ss = _styles()
    story = [
        Paragraph("ITEMIZED MEDICAL BILL", ss["DocTitle"]),
        Paragraph("Vanderbilt Burn Center — Nashville, TN 37232", ss["DocSubtitle"]),
        Paragraph("NPI: 1234567890", ss["DocSubtitle"]),
        _hr(),
        Paragraph("<b>Patient:</b> James R. Whitfield", ss["BodyText2"]),
        Paragraph("<b>Date of Service:</b> March 20 - April 2, 2026 (14 days inpatient)", ss["BodyText2"]),
        Paragraph("<b>Account #:</b> VU-2026-0320-4472", ss["BodyText2"]),
        Paragraph("<b>Referring Claim:</b> CGL-PD-99103 (ThermaWeld Industries)", ss["BodyText2"]),
        Spacer(1, 12),
    ]

    # Severe burn — $127,450 total
    data = [
        ["CPT Code", "Description", "Charges"],
        ["99285", "Emergency dept visit — critical", "$5,800.00"],
        ["16035", "Escharotomy, initial", "$8,400.00"],
        ["16025", "Burn debridement, medium", "$6,200.00"],
        ["15100", "Split-thickness skin graft (arms)", "$18,500.00"],
        ["15120", "Split-thickness skin graft (hands)", "$22,300.00"],
        ["97110", "Physical therapy (12 sessions)", "$3,600.00"],
        ["97530", "Occupational therapy (8 sessions)", "$2,800.00"],
        ["", "Burn ICU — 5 days @ $4,200/day", "$21,000.00"],
        ["", "Step-down unit — 9 days @ $2,400/day", "$21,600.00"],
        ["", "Pharmacy (antibiotics, pain management)", "$8,450.00"],
        ["", "Surgical supplies and dressings", "$5,200.00"],
        ["", "Anesthesia services", "$3,600.00"],
        ["", "", ""],
        ["", "TOTAL CHARGES", "$127,450.00"],
    ]
    story.append(_table(data, col_widths=[1*inch, 3.5*inch, 1.2*inch]))
    story.append(Spacer(1, 12))
    story.append(Paragraph("SYNTHETIC DOCUMENT — generated for ClaimCompass demo purposes only.", ss["DocSubtitle"]))

    return _build_doc("medical_bill_s2_whitfield.pdf", story)


def gen_medical_bill_s4():
    """S4 Blueridge Hardware — urgent care for wrist sprain + knee abrasion. Minor."""
    ss = _styles()
    story = [
        Paragraph("ITEMIZED MEDICAL BILL", ss["DocTitle"]),
        Paragraph("Johnson City Urgent Care — Johnson City, TN 37604", ss["DocSubtitle"]),
        _hr(),
        Paragraph("<b>Patient:</b> Howard S. Nakamura", ss["BodyText2"]),
        Paragraph("<b>Date of Service:</b> April 4, 2026", ss["BodyText2"]),
        Paragraph("<b>Referring Claim:</b> CGL-PV-55892 (Blueridge Hardware)", ss["BodyText2"]),
        Spacer(1, 12),
    ]

    data = [
        ["CPT Code", "Description", "Charges"],
        ["99283", "Urgent care visit — moderate severity", "$680.00"],
        ["73100", "Wrist X-ray, 2 views", "$245.00"],
        ["29125", "Wrist splint application", "$185.00"],
        ["12002", "Wound closure, knee abrasion", "$320.00"],
        ["", "Supplies", "$65.00"],
        ["", "", ""],
        ["", "TOTAL CHARGES", "$1,495.00"],
    ]
    story.append(_table(data, col_widths=[1*inch, 3.5*inch, 1.2*inch]))
    story.append(Spacer(1, 12))
    story.append(Paragraph("SYNTHETIC DOCUMENT — generated for ClaimCompass demo purposes only.", ss["DocSubtitle"]))

    return _build_doc("medical_bill_s4_nakamura.pdf", story)


def gen_medical_bill_s5():
    """S5 Volunteer Fitness — multiple injuries from HVAC collapse. Moderate-severe."""
    ss = _styles()
    story = [
        Paragraph("ITEMIZED MEDICAL BILL", ss["DocTitle"]),
        Paragraph("UT Medical Center — Knoxville, TN 37920", ss["DocSubtitle"]),
        _hr(),
        Paragraph("<b>Patient:</b> Angela M. Torres", ss["BodyText2"]),
        Paragraph("<b>Date of Service:</b> March 15, 2026", ss["BodyText2"]),
        Paragraph("<b>Referring Claim:</b> CGL-PL-77201 (Volunteer Fitness Centers)", ss["BodyText2"]),
        Spacer(1, 12),
    ]

    data = [
        ["CPT Code", "Description", "Charges"],
        ["99285", "Emergency dept visit — high severity", "$4,100.00"],
        ["72100", "Spine X-ray, lumbosacral", "$380.00"],
        ["73030", "Shoulder X-ray", "$310.00"],
        ["27786", "Closed treatment, bimalleolar ankle fracture", "$5,800.00"],
        ["29405", "Short leg cast application", "$420.00"],
        ["99213", "Follow-up office visits (x3)", "$840.00"],
        ["97110", "Physical therapy eval + 4 sessions", "$1,400.00"],
        ["", "Facility fees", "$1,850.00"],
        ["", "Pharmacy", "$380.00"],
        ["", "", ""],
        ["", "TOTAL CHARGES", "$15,480.00"],
    ]
    story.append(_table(data, col_widths=[1*inch, 3.5*inch, 1.2*inch]))
    story.append(Spacer(1, 12))
    story.append(Paragraph("SYNTHETIC DOCUMENT — generated for ClaimCompass demo purposes only.", ss["DocSubtitle"]))

    return _build_doc("medical_bill_s5_torres.pdf", story)


# ============================================================================
# INVOICES (2 documents)
# ============================================================================

def gen_invoice_investigation():
    """Private investigation firm invoice for S1."""
    ss = _styles()
    story = [
        Paragraph("INVOICE", ss["DocTitle"]),
        Paragraph("Pinnacle Investigations, LLC — Nashville, TN", ss["DocSubtitle"]),
        Paragraph("TN PI License #2841", ss["DocSubtitle"]),
        _hr(),
        Paragraph("<b>Bill To:</b> Continental Guaranty Insurance Company", ss["BodyText2"]),
        Paragraph("<b>Re:</b> Maplewood Kitchen Group — Reyes slip-and-fall", ss["BodyText2"]),
        Paragraph("<b>Claim #:</b> CGL-884471-B2", ss["BodyText2"]),
        Paragraph("<b>Invoice Date:</b> April 15, 2026", ss["BodyText2"]),
        Paragraph("<b>Invoice #:</b> PI-2026-0415-003", ss["BodyText2"]),
        Spacer(1, 12),
    ]

    data = [
        ["Date", "Description", "Hours", "Rate", "Amount"],
        ["04/01", "Scene inspection and photography", "3.0", "$125.00", "$375.00"],
        ["04/02", "Witness interview — K. Monroe", "1.5", "$125.00", "$187.50"],
        ["04/03", "Witness interview — D. Calloway", "1.5", "$125.00", "$187.50"],
        ["04/05", "Surveillance footage review", "2.0", "$125.00", "$250.00"],
        ["04/07", "Maintenance records request and review", "1.0", "$125.00", "$125.00"],
        ["04/10", "Report preparation", "2.5", "$125.00", "$312.50"],
        ["", "Mileage (142 miles @ $0.67)", "", "", "$95.14"],
        ["", "", "", "", ""],
        ["", "", "", "TOTAL DUE", "$1,532.64"],
    ]
    story.append(_table(data, col_widths=[0.7*inch, 2.8*inch, 0.6*inch, 0.8*inch, 1*inch]))
    story.append(Spacer(1, 12))
    story.append(Paragraph("Payment terms: Net 30", ss["BodyText2"]))
    story.append(Paragraph("SYNTHETIC DOCUMENT — generated for ClaimCompass demo purposes only.", ss["DocSubtitle"]))

    return _build_doc("invoice_investigation_s1.pdf", story)


def gen_invoice_product_testing():
    """Product testing lab invoice for S2."""
    ss = _styles()
    story = [
        Paragraph("INVOICE", ss["DocTitle"]),
        Paragraph("Southern Materials Testing Laboratory — Memphis, TN", ss["DocSubtitle"]),
        Paragraph("ISO 17025 Accredited", ss["DocSubtitle"]),
        _hr(),
        Paragraph("<b>Bill To:</b> Pinnacle Casualty & Surety Co.", ss["BodyText2"]),
        Paragraph("<b>Re:</b> ThermaWeld Industries — Product failure analysis", ss["BodyText2"]),
        Paragraph("<b>Claim #:</b> CGL-PD-99103", ss["BodyText2"]),
        Paragraph("<b>Invoice Date:</b> April 18, 2026", ss["BodyText2"]),
        Paragraph("<b>Invoice #:</b> SMTL-2026-0342", ss["BodyText2"]),
        Spacer(1, 12),
    ]

    data = [
        ["Service", "Description", "Amount"],
        ["Intake", "Product receipt, cataloging, chain of custody documentation", "$350.00"],
        ["Visual", "Visual and dimensional inspection, photographic documentation", "$800.00"],
        ["Thermal", "Thermal cycling test — heat element failure analysis", "$2,400.00"],
        ["Materials", "Metallurgical cross-section and SEM analysis", "$3,200.00"],
        ["Electrical", "Electrical safety and insulation resistance testing", "$1,600.00"],
        ["Report", "Expert report preparation (18 pages)", "$2,500.00"],
        ["", "", ""],
        ["", "TOTAL DUE", "$10,850.00"],
    ]
    story.append(_table(data, col_widths=[1*inch, 3.5*inch, 1.2*inch]))
    story.append(Spacer(1, 12))
    story.append(Paragraph("SYNTHETIC DOCUMENT — generated for ClaimCompass demo purposes only.", ss["DocSubtitle"]))

    return _build_doc("invoice_product_testing_s2.pdf", story)


# ============================================================================
# ATTORNEY DEMAND LETTERS (2 documents)
# ============================================================================

def gen_demand_letter_s1():
    """Attorney demand letter for S1 — moderate demand, premises."""
    ss = _styles()
    story = [
        Paragraph("BENTON, GRAVES & ASSOCIATES", ss["DocTitle"]),
        Paragraph("Attorneys at Law | 1200 Broadway, Suite 800, Nashville, TN 37203", ss["DocSubtitle"]),
        Paragraph("Phone: (615) 555-0142 | Fax: (615) 555-0143", ss["DocSubtitle"]),
        _hr(),
        Paragraph("April 18, 2026", ss["BodyText2"]),
        Spacer(1, 8),
        Paragraph("Continental Guaranty Insurance Company<br/>Claims Department<br/>P.O. Box 44100<br/>Nashville, TN 37244", ss["BodyText2"]),
        Spacer(1, 8),
        Paragraph("<b>Re: Patricia A. Reyes v. Maplewood Kitchen Group, LLC</b><br/>Claim No: CGL-884471-B2<br/>Date of Loss: March 14, 2026", ss["BodyText2"]),
        Spacer(1, 8),
        Paragraph("Dear Claims Adjuster:", ss["BodyText2"]),
        Spacer(1, 4),
        Paragraph("This firm represents Patricia A. Reyes in connection with injuries sustained on March 14, 2026, at the premises operated by your insured, Maplewood Kitchen Group, LLC, located at 1847 Gallatin Pike, Nashville, Tennessee.", ss["BodyText2"]),
        Paragraph("On the date in question, Ms. Reyes, a 52-year-old registered nurse, sustained a possible right hip fracture, soft-tissue injury to the right elbow, and contusions after slipping on an unmarked wet floor in the customer seating area of your insured's restaurant. She was transported by EMS to Vanderbilt University Medical Center, where she received emergency treatment.", ss["BodyText2"]),
        Paragraph("Ms. Reyes has incurred the following damages to date:", ss["BodyText2"]),
        Spacer(1, 4),
    ]

    data = [
        ["Category", "Amount"],
        ["Emergency medical treatment (Vanderbilt UMC)", "$11,830.00"],
        ["Physical therapy (8 sessions completed, 12 remaining est.)", "$5,600.00"],
        ["Lost wages (6 weeks, verified by employer)", "$9,230.00"],
        ["Estimated future medical (orthopedic follow-up)", "$4,500.00"],
        ["Pain and suffering", "$45,000.00"],
        ["", ""],
        ["TOTAL DEMAND", "$76,160.00"],
    ]
    story.append(_table(data, col_widths=[4*inch, 1.5*inch]))
    story.append(Spacer(1, 12))
    story.append(Paragraph("We are prepared to resolve this matter for the total sum of <b>$76,160.00</b>. This demand remains open for thirty (30) days from the date of this letter, after which we reserve the right to pursue litigation.", ss["BodyText2"]),)
    story.append(Spacer(1, 8))
    story.append(Paragraph("Very truly yours,<br/><br/>Marcus T. Benton, Esq.<br/>Benton, Graves & Associates", ss["BodyText2"]))
    story.append(Spacer(1, 12))
    story.append(Paragraph("SYNTHETIC DOCUMENT — generated for ClaimCompass demo purposes only.", ss["DocSubtitle"]))

    return _build_doc("demand_letter_s1_reyes.pdf", story)


def gen_demand_letter_s2():
    """Attorney demand letter for S2 — high demand, products liability with burn."""
    ss = _styles()
    story = [
        Paragraph("FLETCHER, KIMURA & PARTNERS LLP", ss["DocTitle"]),
        Paragraph("Product Liability and Personal Injury | 500 Church Street, Nashville, TN 37219", ss["DocSubtitle"]),
        _hr(),
        Paragraph("April 20, 2026", ss["BodyText2"]),
        Spacer(1, 8),
        Paragraph("Pinnacle Casualty & Surety Co.<br/>Claims Department<br/>2400 West End Avenue<br/>Nashville, TN 37203", ss["BodyText2"]),
        Spacer(1, 8),
        Paragraph("<b>Re: James R. Whitfield v. ThermaWeld Industries, Inc.</b><br/>Claim No: CGL-PD-99103<br/>Date of Loss: March 20, 2026<br/>Product: Model TW-340 Industrial Heat Gun", ss["BodyText2"]),
        Spacer(1, 8),
        Paragraph("Dear Claims Adjuster:", ss["BodyText2"]),
        Spacer(1, 4),
        Paragraph("This firm has been retained by James R. Whitfield regarding severe burn injuries sustained on March 20, 2026, caused by a defective TW-340 industrial heat gun manufactured by your insured, ThermaWeld Industries, Inc.", ss["BodyText2"]),
        Paragraph("Mr. Whitfield, a 38-year-old industrial maintenance technician, sustained second- and third-degree burns to both hands and forearms when the heat element in the TW-340 catastrophically failed during normal operation. He was transported to the Vanderbilt Burn Center where he underwent emergency escharotomy, two skin graft procedures, and spent 14 days as an inpatient.", ss["BodyText2"]),
        Paragraph("Mr. Whitfield's damages are as follows:", ss["BodyText2"]),
        Spacer(1, 4),
    ]

    data = [
        ["Category", "Amount"],
        ["Emergency and inpatient medical (Vanderbilt Burn Center)", "$127,450.00"],
        ["Estimated future medical (reconstructive, therapy)", "$85,000.00"],
        ["Lost wages — 6 months (verified, $72K annual)", "$36,000.00"],
        ["Estimated future lost earning capacity", "$120,000.00"],
        ["Pain, suffering, and permanent disfigurement", "$350,000.00"],
        ["Loss of consortium (spouse claim)", "$50,000.00"],
        ["Punitive damages (product defect, failure to warn)", "$250,000.00"],
        ["", ""],
        ["TOTAL DEMAND", "$1,018,450.00"],
    ]
    story.append(_table(data, col_widths=[4*inch, 1.5*inch]))
    story.append(Spacer(1, 12))
    story.append(Paragraph("We demand the sum of <b>$1,018,450.00</b> to resolve all claims. Given the severity of injuries and the product defect evidence, we are prepared to file suit within sixty (60) days if a reasonable resolution cannot be reached.", ss["BodyText2"]))
    story.append(Spacer(1, 8))
    story.append(Paragraph("Respectfully,<br/><br/>Yuki Kimura, Esq.<br/>Fletcher, Kimura & Partners LLP", ss["BodyText2"]))
    story.append(Spacer(1, 12))
    story.append(Paragraph("SYNTHETIC DOCUMENT — generated for ClaimCompass demo purposes only.", ss["DocSubtitle"]))

    return _build_doc("demand_letter_s2_whitfield.pdf", story)


# ============================================================================
# Main
# ============================================================================

def generate_all():
    """Generate all 12 financial documents."""
    docs = [
        ("Repair Estimate — S1 Normal", gen_repair_estimate_normal),
        ("Repair Estimate — S5 High Deviation (80%+)", gen_repair_estimate_high_deviation),
        ("Repair Estimate — S3 Moderate Deviation (30%+)", gen_repair_estimate_moderate_deviation),
        ("Repair Estimate — S1 Below Range", gen_repair_estimate_below_range),
        ("Medical Bill — S1 Reyes (hip fracture)", gen_medical_bill_s1),
        ("Medical Bill — S2 Whitfield (burn unit)", gen_medical_bill_s2),
        ("Medical Bill — S4 Nakamura (urgent care)", gen_medical_bill_s4),
        ("Medical Bill — S5 Torres (HVAC collapse)", gen_medical_bill_s5),
        ("Invoice — Investigation S1", gen_invoice_investigation),
        ("Invoice — Product Testing S2", gen_invoice_product_testing),
        ("Demand Letter — S1 Reyes ($76,160)", gen_demand_letter_s1),
        ("Demand Letter — S2 Whitfield ($1,018,450)", gen_demand_letter_s2),
    ]

    print(f"Generating {len(docs)} financial documents...\n")
    for label, func in docs:
        path = func()
        print(f"  ✓ {label}")
        print(f"    → {path}")
    print(f"\nAll {len(docs)} documents saved to {OUTPUT_DIR}")


if __name__ == "__main__":
    generate_all()
