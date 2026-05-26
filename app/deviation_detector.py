"""
ClaimCompass Pro — Deviation Detector (Day 2-3).

When a financial document uploads (repair estimate, medical bill, invoice,
attorney demand letter), the Deviation Detector:
  1. Extracts dollar amounts via dual-path (regex primary, keyword fallback)
  2. Identifies the document's financial type
  3. Loads expected cost range from config for this claim profile
  4. Compares actual vs expected
  5. Flags deviations: yellow (>30% above), red (>60% above)
  6. Auto-drafts an adjuster response for flagged deviations
  7. Returns structured result for evidence chain logging

Dual-path extraction (addresses Zack's point #31 — multi-model approach):
  Path 1: Regex — extracts all dollar amounts, identifies the largest/total
  Path 2: Keyword — looks for "TOTAL" near dollar amounts
  If both paths agree: high confidence
  If they disagree: medium confidence, flag for review

No LLM calls for amount extraction. Regex + keyword is free, deterministic,
and sufficient for structured financial documents. (Addresses Zack's point #30
and #37 — right tool for the job, not overspending.)
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


# ============================================================================
# Amount Extraction — Dual Path
# ============================================================================

def _extract_amounts_regex(text: str) -> list[tuple[float, int]]:
    """Extract all dollar amounts from text via regex.
    Returns list of (amount, position_in_text) tuples.
    """
    # Match patterns: $1,234.56 or $1234.56 or $1,234 or $1234
    pattern = r'\$\s*([\d,]+(?:\.\d{2})?)'
    results = []
    for match in re.finditer(pattern, text):
        raw = match.group(1).replace(',', '')
        try:
            amount = float(raw)
            results.append((amount, match.start()))
        except ValueError:
            continue
    return results


def _extract_total_keyword(text: str) -> Optional[float]:
    """Extract the TOTAL amount by finding dollar amounts near 'TOTAL' keywords.
    Returns the amount closest to a TOTAL/SUBTOTAL/DUE keyword.
    """
    total_patterns = [
        r'TOTAL\s+(?:ESTIMATE|CHARGES|DUE|DEMAND|AMOUNT)\s*\$?\s*([\d,]+(?:\.\d{2})?)',
        r'TOTAL\s*\$?\s*([\d,]+(?:\.\d{2})?)',
        r'(?:TOTAL|GRAND TOTAL|AMOUNT DUE|TOTAL DUE)\s*[:.]?\s*\$?\s*([\d,]+(?:\.\d{2})?)',
    ]
    for pattern in total_patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            raw = match.group(1).replace(',', '')
            try:
                return float(raw)
            except ValueError:
                continue
    return None


def _extract_demand_amount(text: str) -> Optional[float]:
    """Extract demand amount from attorney demand letters.
    Looks for specific demand language patterns.
    """
    patterns = [
        r'(?:demand|demanding|sum of|total demand)\s*(?:of\s*)?\$?\s*([\d,]+(?:\.\d{2})?)',
        r'\$\s*([\d,]+(?:\.\d{2})?)\s*(?:to resolve|in settlement|as compensation)',
    ]
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            raw = match.group(1).replace(',', '')
            try:
                return float(raw)
            except ValueError:
                continue
    return None


@dataclass
class ExtractionResult:
    """Result of dual-path amount extraction."""
    primary_amount: Optional[float] = None       # The amount we use for comparison
    regex_amounts: list[float] = field(default_factory=list)  # All amounts found by regex
    regex_max: Optional[float] = None             # Largest regex amount
    keyword_total: Optional[float] = None         # Amount found near TOTAL keyword
    demand_amount: Optional[float] = None         # Amount from demand letter patterns
    confidence: str = "low"                       # high, medium, low
    extraction_method: str = "none"               # regex_and_keyword, regex_only, keyword_only, demand_pattern
    all_amounts_found: list[float] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "primaryAmount": self.primary_amount,
            "regexMax": self.regex_max,
            "keywordTotal": self.keyword_total,
            "demandAmount": self.demand_amount,
            "confidence": self.confidence,
            "extractionMethod": self.extraction_method,
            "allAmountsFound": self.all_amounts_found,
        }


def extract_financial_amount(text: str, doc_type: str = "") -> ExtractionResult:
    """Extract the primary financial amount from a document using dual-path extraction.

    Args:
        text: Full text content of the document
        doc_type: Document type hint (e.g., "repair_estimate", "medical_bill", "demand_letter")

    Returns:
        ExtractionResult with the primary amount, confidence, and extraction details
    """
    result = ExtractionResult()

    # Path 1: Regex — find all dollar amounts
    regex_results = _extract_amounts_regex(text)
    if regex_results:
        result.regex_amounts = [r[0] for r in regex_results]
        result.all_amounts_found = sorted(set(result.regex_amounts))
        result.regex_max = max(result.regex_amounts)

    # Path 2: Keyword — find TOTAL amount
    result.keyword_total = _extract_total_keyword(text)

    # Path 3: Demand pattern — for attorney letters
    if "demand" in doc_type.lower() or "attorney" in doc_type.lower() or "demand" in text.lower():
        result.demand_amount = _extract_demand_amount(text)

    # Determine primary amount and confidence
    if result.demand_amount:
        result.primary_amount = result.demand_amount
        if result.keyword_total and abs(result.demand_amount - result.keyword_total) < 1.0:
            result.confidence = "high"
            result.extraction_method = "demand_pattern_confirmed_by_keyword"
        else:
            result.confidence = "high"  # Demand patterns are specific enough
            result.extraction_method = "demand_pattern"
    elif result.keyword_total and result.regex_max:
        if abs(result.keyword_total - result.regex_max) < 1.0:
            # Both paths agree — high confidence
            result.primary_amount = result.keyword_total
            result.confidence = "high"
            result.extraction_method = "regex_and_keyword_agree"
        else:
            # Paths disagree — use keyword total (more specific), medium confidence
            result.primary_amount = result.keyword_total
            result.confidence = "medium"
            result.extraction_method = "keyword_preferred_over_regex"
    elif result.keyword_total:
        result.primary_amount = result.keyword_total
        result.confidence = "high"
        result.extraction_method = "keyword_only"
    elif result.regex_max:
        result.primary_amount = result.regex_max
        result.confidence = "medium"
        result.extraction_method = "regex_max_only"
    else:
        result.confidence = "low"
        result.extraction_method = "none"

    return result


# ============================================================================
# Financial Document Type Classification
# ============================================================================

FINANCIAL_DOC_TYPES = {
    "repair_estimate": [
        "repair estimate", "scope of work", "labor —", "debris removal",
        "tile", "hvac", "railing", "ceiling", "contingency",
    ],
    "medical_bill": [
        "medical bill", "itemized", "cpt code", "charges",
        "date of service", "patient:", "npi:", "facility fees",
    ],
    "invoice": [
        "invoice", "bill to", "payment terms", "net 30",
        "invoice date", "invoice #",
    ],
    "demand_letter": [
        "demand", "attorney", "counsel", "law firm",
        "pain and suffering", "lost wages", "punitive",
        "reserve the right", "litigation", "resolve this matter",
    ],
}


def classify_financial_doc(text: str) -> str:
    """Classify a financial document by type based on keyword matching.
    Returns one of: repair_estimate, medical_bill, invoice, demand_letter, unknown.
    """
    text_lower = text.lower()
    scores = {}
    for doc_type, keywords in FINANCIAL_DOC_TYPES.items():
        score = sum(1 for kw in keywords if kw in text_lower)
        scores[doc_type] = score

    best = max(scores, key=scores.get)
    if scores[best] >= 2:  # At least 2 keyword matches
        return best
    return "unknown"


# ============================================================================
# Expected Range Lookup
# ============================================================================

_cost_ranges: Optional[dict] = None


def _load_cost_ranges() -> dict:
    global _cost_ranges
    if _cost_ranges is None:
        config_path = Path(__file__).parent.parent / "data" / "expected_cost_ranges.json"
        if config_path.exists():
            with open(config_path) as f:
                _cost_ranges = json.load(f)
        else:
            _cost_ranges = {}
    return _cost_ranges


def get_expected_range(
    financial_doc_type: str,
    claim_profile: Optional[dict] = None,
) -> tuple[Optional[float], Optional[float]]:
    """Get the expected cost range for a document type given a claim profile.

    Args:
        financial_doc_type: repair_estimate, medical_bill, invoice, demand_letter
        claim_profile: Dict with keys like severity, injury_type, liability_type, etc.

    Returns:
        (low, high) tuple or (None, None) if no range found
    """
    config = _load_cost_ranges()
    if not config:
        return (None, None)

    profile = claim_profile or {}
    severity = profile.get("severity", "moderate")
    injury_type = profile.get("injury_type", "soft_tissue")
    liability_type = profile.get("liability_type", "premises")
    represented = profile.get("represented", False)
    osha = profile.get("osha_violations", False)
    recalled = profile.get("product_recalled", False)
    fda = profile.get("fda_alert", False)

    low, high = None, None

    if financial_doc_type == "medical_bill":
        sev_ranges = config.get("medical_costs", {}).get("by_severity", {}).get(severity, {})
        total = sev_ranges.get("total_expected", {})
        low = total.get("low")
        high = total.get("high")

        # Apply injury type multiplier
        injury_mult = config.get("medical_costs", {}).get("by_injury_type", {}).get(injury_type, {}).get("multiplier", 1.0)
        if low and high:
            low = int(low * injury_mult)
            high = int(high * injury_mult)

        # Apply modifiers
        modifiers = config.get("medical_costs", {}).get("modifiers", {})
        total_mult = 1.0
        if represented:
            total_mult *= modifiers.get("represented", {}).get("multiplier", 1.0)
        if osha:
            total_mult *= modifiers.get("osha_violations", {}).get("multiplier", 1.0)
        if recalled:
            total_mult *= modifiers.get("product_recalled", {}).get("multiplier", 1.0)
        if fda:
            total_mult *= modifiers.get("fda_alert", {}).get("multiplier", 1.0)

        if low and high:
            low = int(low * total_mult)
            high = int(high * total_mult)

    elif financial_doc_type == "repair_estimate":
        repair_config = config.get("repair_estimates", {})
        if liability_type == "products":
            r = repair_config.get("products", {}).get("default", {})
        else:
            # Try to find specific subtype from claim profile or document text
            premises_config = repair_config.get("premises", {})
            claim_subtype = profile.get("claim_subtype", "")
            r = None

            # Map subtypes to config categories
            subtype_map = {
                "slip_and_fall": ("slip_and_fall", "floor_repair"),
                "trip_and_fall": ("slip_and_fall", "floor_repair"),
                "structural_failure": ("structural_failure", "hvac_repair"),
                "hvac_mechanical": ("structural_failure", "hvac_repair"),
                "elevator_escalator": ("structural_failure", "ceiling_repair"),
                "fire_smoke": ("fire_smoke", "fire_damage_repair"),
                "stairwell": ("slip_and_fall", "stairwell_repair"),
                "handrail": ("slip_and_fall", "handrail_repair"),
            }

            # Also check for a repair_subtype override in the profile
            repair_subtype = profile.get("repair_subtype", "")
            if repair_subtype and repair_subtype in subtype_map:
                claim_subtype = repair_subtype

            if claim_subtype in subtype_map:
                cat, sub = subtype_map[claim_subtype]
                r = premises_config.get(cat, {}).get(sub, {})

            if not r or not r.get("low"):
                r = premises_config.get("general", {}).get("default", {})
        low = r.get("low")
        high = r.get("high")

    elif financial_doc_type == "demand_letter":
        demand_config = config.get("demand_amounts", {}).get("by_severity", {}).get(severity, {})
        low = demand_config.get("low")
        high = demand_config.get("high")

        # Apply demand modifiers
        modifiers = config.get("demand_amounts", {}).get("modifiers", {})
        total_mult = 1.0
        if represented:
            total_mult *= modifiers.get("represented_early", {}).get("multiplier", 1.0)
        if recalled:
            total_mult *= modifiers.get("product_recall", {}).get("multiplier", 1.0)

        if low and high:
            low = int(low * total_mult)
            high = int(high * total_mult)

    elif financial_doc_type == "invoice":
        # Invoices vary too much by type — use investigation cost range as default
        inv_config = config.get("investigation_costs", {}).get("private_investigator", {})
        low = inv_config.get("low")
        high = inv_config.get("high")

    return (low, high)


# ============================================================================
# Deviation Analysis
# ============================================================================

@dataclass
class DeviationResult:
    """Result of comparing an actual amount against expected range."""
    actual_amount: float
    expected_low: Optional[float]
    expected_high: Optional[float]
    deviation_pct: Optional[float] = None     # % above upper bound (negative = below lower bound)
    severity: str = "none"                     # none, yellow, red
    financial_doc_type: str = "unknown"
    auto_draft: Optional[str] = None           # Auto-drafted adjuster response
    extraction: Optional[ExtractionResult] = None
    claim_profile_used: Optional[dict] = None

    def to_dict(self) -> dict:
        return {
            "actualAmount": self.actual_amount,
            "expectedLow": self.expected_low,
            "expectedHigh": self.expected_high,
            "deviationPct": round(self.deviation_pct, 1) if self.deviation_pct is not None else None,
            "severity": self.severity,
            "financialDocType": self.financial_doc_type,
            "autoDraft": self.auto_draft,
            "extraction": self.extraction.to_dict() if self.extraction else None,
        }


def _auto_draft_response(
    deviation: DeviationResult,
    doc_name: str,
    claim_ref: str = "",
) -> str:
    """Auto-draft an adjuster response for a flagged deviation."""

    type_label = deviation.financial_doc_type.replace("_", " ").title()
    actual = f"${deviation.actual_amount:,.2f}"
    expected = f"${deviation.expected_low:,.0f}–${deviation.expected_high:,.0f}" if deviation.expected_low and deviation.expected_high else "expected range"

    if deviation.severity == "red":
        return (
            f"RE: {type_label} — {doc_name}\n"
            f"{'Claim: ' + claim_ref if claim_ref else ''}\n\n"
            f"The submitted {type_label.lower()} of {actual} is significantly above "
            f"the expected range of {expected} for this claim profile "
            f"({deviation.deviation_pct:+.0f}% above upper bound).\n\n"
            f"Please provide:\n"
            f"1. Itemized breakdown supporting the total\n"
            f"2. Documentation of any extraordinary circumstances\n"
            f"3. Comparable estimates from alternative providers if available\n\n"
            f"This deviation has been flagged for supervisory review per claims handling guidelines."
        )
    elif deviation.severity == "yellow":
        return (
            f"RE: {type_label} — {doc_name}\n"
            f"{'Claim: ' + claim_ref if claim_ref else ''}\n\n"
            f"The submitted {type_label.lower()} of {actual} is above "
            f"the expected range of {expected} for this claim profile "
            f"({deviation.deviation_pct:+.0f}% above upper bound).\n\n"
            f"Please provide an itemized breakdown or supplemental documentation "
            f"to support the total amount."
        )
    return ""


def analyze_deviation(
    text: str,
    doc_type_hint: str = "",
    claim_profile: Optional[dict] = None,
    doc_name: str = "",
    claim_ref: str = "",
) -> DeviationResult:
    """Full deviation analysis pipeline.

    Args:
        text: Full text of the financial document
        doc_type_hint: Optional hint for document type
        claim_profile: Claim profile dict for expected range lookup
        doc_name: Document filename for the auto-draft
        claim_ref: Claim reference number for the auto-draft

    Returns:
        DeviationResult with all analysis details
    """
    # Step 1: Extract amount
    extraction = extract_financial_amount(text, doc_type_hint)

    # Step 2: Classify document type
    fin_type = classify_financial_doc(text)
    if fin_type == "unknown" and doc_type_hint:
        fin_type = doc_type_hint

    # Step 3: Get expected range
    expected_low, expected_high = get_expected_range(fin_type, claim_profile)

    # Step 4: Build result
    result = DeviationResult(
        actual_amount=extraction.primary_amount or 0,
        expected_low=expected_low,
        expected_high=expected_high,
        financial_doc_type=fin_type,
        extraction=extraction,
        claim_profile_used=claim_profile,
    )

    # Step 5: Calculate deviation
    if extraction.primary_amount and expected_high:
        if extraction.primary_amount > expected_high:
            result.deviation_pct = ((extraction.primary_amount - expected_high) / expected_high) * 100

            # Load thresholds from config
            config = _load_cost_ranges()
            thresholds = config.get("deviation_thresholds", {})
            yellow_pct = thresholds.get("yellow", 0.30) * 100
            red_pct = thresholds.get("red", 0.60) * 100

            if result.deviation_pct >= red_pct:
                result.severity = "red"
            elif result.deviation_pct >= yellow_pct:
                result.severity = "yellow"
        elif extraction.primary_amount < (expected_low or 0):
            # Below range — note but don't flag
            result.deviation_pct = ((extraction.primary_amount - (expected_low or 0)) / (expected_low or 1)) * 100
            result.severity = "none"

    # Step 6: Auto-draft response if deviation detected
    if result.severity in ("yellow", "red"):
        result.auto_draft = _auto_draft_response(result, doc_name, claim_ref)

    return result


# ============================================================================
# Test
# ============================================================================

if __name__ == "__main__":
    from pathlib import Path
    from pypdf import PdfReader

    fixture_dir = Path(__file__).parent.parent / "fixtures" / "financial_docs"
    if not fixture_dir.exists():
        print("Run financial_docs_generator.py first to create test fixtures.")
        exit(1)

    print("=" * 60)
    print("  DEVIATION DETECTOR — TEST RUN")
    print("=" * 60)

    # Test profiles matching our scenarios
    profiles = {
        "s1": {"severity": "moderate", "injury_type": "fracture", "liability_type": "premises", "represented": True, "claim_subtype": "slip_and_fall"},
        "s2": {"severity": "severe", "injury_type": "burn", "liability_type": "products", "represented": True, "product_recalled": False},
        "s3": {"severity": "moderate", "injury_type": "soft_tissue", "liability_type": "premises", "represented": False, "claim_subtype": "slip_and_fall", "repair_subtype": "stairwell"},
        "s4": {"severity": "minor", "injury_type": "sprain_strain", "liability_type": "products", "represented": False},
        "s5": {"severity": "moderate", "injury_type": "fracture", "liability_type": "premises", "represented": False, "claim_subtype": "structural_failure"},
    }

    test_cases = [
        ("repair_estimate_s1_normal.pdf", "s1", "Should be in range"),
        ("repair_estimate_s5_high_deviation.pdf", "s5", "Should flag RED (80%+ above)"),
        ("repair_estimate_s3_moderate_deviation.pdf", "s3", "Should flag YELLOW (30%+ above)"),
        ("repair_estimate_s1_below_range.pdf", "s1", "Should be below range — no flag"),
        ("medical_bill_s1_reyes.pdf", "s1", "Medical bill — moderate premises"),
        ("medical_bill_s2_whitfield.pdf", "s2", "Medical bill — severe burn"),
        ("medical_bill_s4_nakamura.pdf", "s4", "Medical bill — minor products"),
        ("demand_letter_s1_reyes.pdf", "s1", "Demand letter — $76K"),
        ("demand_letter_s2_whitfield.pdf", "s2", "Demand letter — $1M+"),
    ]

    for filename, scenario, expected in test_cases:
        filepath = fixture_dir / filename
        if not filepath.exists():
            print(f"\n  SKIP: {filename} not found")
            continue

        reader = PdfReader(filepath)
        text = ""
        for page in reader.pages:
            text += page.extract_text() or ""

        profile = profiles[scenario]
        result = analyze_deviation(text, claim_profile=profile, doc_name=filename)

        severity_icon = {"none": "✅", "yellow": "🟡", "red": "🔴"}.get(result.severity, "?")
        print(f"\n  {severity_icon} {filename}")
        print(f"    Type: {result.financial_doc_type}")
        print(f"    Amount: ${result.actual_amount:,.2f}")
        print(f"    Expected: ${result.expected_low:,.0f}–${result.expected_high:,.0f}" if result.expected_low else "    Expected: N/A")
        print(f"    Deviation: {result.deviation_pct:+.1f}%" if result.deviation_pct else "    Deviation: within range")
        print(f"    Severity: {result.severity}")
        print(f"    Extraction: {result.extraction.extraction_method} ({result.extraction.confidence})")
        print(f"    Expected: {expected}")
        if result.auto_draft:
            print(f"    Auto-draft: {result.auto_draft[:80]}...")

    print(f"\n{'=' * 60}")