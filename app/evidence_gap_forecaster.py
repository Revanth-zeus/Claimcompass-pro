# -*- coding: utf-8 -*-
"""
ClaimCompass Pro — Evidence Gap Forecaster (Day 4-5).

For each MISSING checklist item, the forecaster estimates:
  1. Cost exposure if that evidence never arrives
  2. Cycle time impact from the delay
  3. Explainability trace — WHY the system estimates that range

This is NOT prediction. It's scenario analysis:
  "If medical records never arrive, here's what similar claims cost."
  "If the HIPAA release is 24 days overdue, here's the typical cycle time extension."

Every estimate is derived from:
  - The resolved claims dataset (250 synthetic claims)
  - The timing benchmarks config
  - The claim's current profile (liability type, severity, injury, jurisdiction)

Addresses:
  - Dylan #2: "determining what you need to get"
  - Dylan #6: "reduces the 60% contextualizing time"
  - Dylan #22: "AI forecast the evidence gap"
  - Dylan #23: "explainable AI for why a doc is missing"
  - Zack #26: "walking me through your thinking is just as demonstrative"
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Optional


# ============================================================================
# Data Loading
# ============================================================================

_timing_config: Optional[dict] = None
_cost_config: Optional[dict] = None
_resolved_claims: Optional[list[dict]] = None


def _load_timing() -> dict:
    global _timing_config
    if _timing_config is None:
        path = Path(__file__).parent.parent / "data" / "timing_benchmarks.json"
        if path.exists():
            with open(path) as f:
                _timing_config = json.load(f)
        else:
            _timing_config = {}
    return _timing_config


def _load_costs() -> dict:
    global _cost_config
    if _cost_config is None:
        path = Path(__file__).parent.parent / "data" / "expected_cost_ranges.json"
        if path.exists():
            with open(path) as f:
                _cost_config = json.load(f)
        else:
            _cost_config = {}
    return _cost_config


def _load_resolved_claims() -> list[dict]:
    global _resolved_claims
    if _resolved_claims is None:
        path = Path(__file__).parent.parent / "data" / "resolved_claims.json"
        if path.exists():
            with open(path) as f:
                _resolved_claims = json.load(f)
        else:
            _resolved_claims = []
    return _resolved_claims


# ============================================================================
# Checklist Item → Document Timing Key Mapping
# ============================================================================

# Maps checklist item IDs to timing benchmark keys
CHECKLIST_TO_TIMING = {
    "policy_verification": None,  # Not a document — coverage check
    "police_fire_report": "police_fire_report",
    "claimant_statement": "claimant_statement",
    "witness_statements": "witness_statements",
    "medical_authorization": "medical_authorization",
    "medical_records": "medical_records",
    "medical_bills": "medical_bills",
    "insured_statement": "insured_statement",
    "attorney_letter": "attorney_letter",
    "settlement_demand": "settlement_demand",
    "release_agreement": None,  # Resolution stage — not forecastable
    "photos_of_loss": "photos_of_loss_location",
    "premises_maintenance": None,  # No standard timing
    "internal_incident": None,
    "surveillance_footage": "surveillance_footage",
    "lease_ownership": None,
    "product_identification": "product_identification",
    "product_inspection": "product_inspection",
    "purchase_records": None,
    "recall_history": "recall_history",
    "product_manual": None,
    "manufacturer_notice": None,
}

# Checklist items that directly affect cost exposure
COST_RELEVANT_ITEMS = {
    "medical_records": "medical_costs",
    "medical_bills": "medical_costs",
    "medical_authorization": "medical_costs",  # Blocker for medical records
    "product_inspection": "investigation_costs",
    "product_identification": "investigation_costs",
}

# Checklist items that affect negotiation leverage
LEVERAGE_ITEMS = {
    "witness_statements": "Unverified claimant account weakens defense position",
    "police_fire_report": "No official incident documentation weakens evidentiary basis",
    "surveillance_footage": "Missing footage eliminates potential defense evidence",
    "photos_of_loss": "No contemporaneous condition documentation — conditions may have changed",
    "insured_statement": "No insured account on record — cannot verify or challenge claimant narrative",
    "claimant_statement": "No recorded claimant statement — relying on ACORD summary only",
    "product_inspection": "Product not inspected — spoilation risk if not preserved",
    "premises_maintenance": "No maintenance history — cannot demonstrate reasonable care",
}


# ============================================================================
# Forecast Result
# ============================================================================

@dataclass
class GapForecast:
    """Forecast for a single missing evidence item."""
    checklist_item_id: str
    checklist_item_name: str
    status: str  # missing, not_yet_due
    days_overdue: int  # 0 if not yet due
    expected_by_day: Optional[int]
    critical_overdue_day: Optional[int]

    # Cost exposure
    cost_exposure_low: Optional[float] = None
    cost_exposure_high: Optional[float] = None
    cost_exposure_category: Optional[str] = None  # medical_costs, investigation_costs, etc.

    # Cycle time impact
    cycle_time_impact_days: Optional[float] = None
    cycle_time_explanation: Optional[str] = None

    # Leverage impact
    leverage_impact: Optional[str] = None

    # Explainability
    reasoning: list[str] = field(default_factory=list)

    # Priority
    priority: str = "medium"  # critical, high, medium, low

    def to_dict(self) -> dict:
        return {
            "checklistItemId": self.checklist_item_id,
            "checklistItemName": self.checklist_item_name,
            "status": self.status,
            "daysOverdue": self.days_overdue,
            "expectedByDay": self.expected_by_day,
            "criticalOverdueDay": self.critical_overdue_day,
            "costExposure": {
                "low": self.cost_exposure_low,
                "high": self.cost_exposure_high,
                "category": self.cost_exposure_category,
            } if self.cost_exposure_low is not None else None,
            "cycleTimeImpact": {
                "days": self.cycle_time_impact_days,
                "explanation": self.cycle_time_explanation,
            } if self.cycle_time_impact_days is not None else None,
            "leverageImpact": self.leverage_impact,
            "reasoning": self.reasoning,
            "priority": self.priority,
        }


@dataclass
class ForecastSummary:
    """Complete forecast for all missing items in a claim."""
    total_missing: int = 0
    total_overdue: int = 0
    total_cost_exposure_low: float = 0
    total_cost_exposure_high: float = 0
    total_cycle_time_impact: float = 0
    forecasts: list[GapForecast] = field(default_factory=list)
    claim_profile: Optional[dict] = None
    data_source: str = "synthetic_distribution_model"

    def to_dict(self) -> dict:
        return {
            "totalMissing": self.total_missing,
            "totalOverdue": self.total_overdue,
            "totalCostExposure": {
                "low": self.total_cost_exposure_low,
                "high": self.total_cost_exposure_high,
            },
            "totalCycleTimeImpact": round(self.total_cycle_time_impact, 1),
            "forecasts": [f.to_dict() for f in self.forecasts],
            "dataSource": self.data_source,
        }


# ============================================================================
# Cost Exposure Estimation
# ============================================================================

def _estimate_cost_exposure(
    item_id: str,
    claim_profile: dict,
) -> tuple[Optional[float], Optional[float], Optional[str], list[str]]:
    """Estimate cost exposure for a missing evidence item.

    Returns: (low, high, category, reasoning_lines)
    """
    cost_config = _load_costs()
    reasoning = []

    severity = claim_profile.get("severity", "moderate")
    injury_type = claim_profile.get("injury_type", "soft_tissue")
    liability_type = claim_profile.get("liability_type", "premises")
    represented = claim_profile.get("represented", False)
    recalled = claim_profile.get("product_recalled", False)

    if item_id in ("medical_records", "medical_bills", "medical_authorization"):
        # Medical cost exposure
        sev_ranges = cost_config.get("medical_costs", {}).get("by_severity", {}).get(severity, {})
        total = sev_ranges.get("total_expected", {})
        low = total.get("low")
        high = total.get("high")

        if low and high:
            # Apply injury multiplier
            injury_mult = cost_config.get("medical_costs", {}).get("by_injury_type", {}).get(injury_type, {}).get("multiplier", 1.0)
            low = int(low * injury_mult)
            high = int(high * injury_mult)
            reasoning.append(f"{injury_type.replace('_', ' ').title()} injury → {injury_mult}x cost multiplier")

            # Apply modifiers
            modifiers = cost_config.get("medical_costs", {}).get("modifiers", {})
            if represented:
                mult = modifiers.get("represented", {}).get("multiplier", 1.0)
                low = int(low * mult)
                high = int(high * mult)
                reasoning.append(f"Represented claimant → {mult}x modifier")
            if recalled:
                mult = modifiers.get("product_recalled", {}).get("multiplier", 1.0)
                low = int(low * mult)
                high = int(high * mult)
                reasoning.append(f"Product recalled → {mult}x modifier")

            reasoning.insert(0, f"{severity.title()} severity → base range ${total.get('low', 0):,}–${total.get('high', 0):,}")

            if item_id == "medical_authorization":
                reasoning.append("HIPAA release is a blocker — without it, medical records cannot be obtained")

            return (low, high, "medical_costs", reasoning)

    elif item_id in ("product_inspection", "product_identification"):
        inv_config = cost_config.get("investigation_costs", {})
        if item_id == "product_inspection":
            r = inv_config.get("product_testing_lab", {})
            reasoning.append("Product testing and failure analysis required")
        else:
            r = inv_config.get("scene_reconstruction", {})
            reasoning.append("Product identification and documentation required")

        low = r.get("low")
        high = r.get("high")
        if low and high:
            return (low, high, "investigation_costs", reasoning)

    # For items without direct cost exposure, check resolved claims for correlation
    resolved = _load_resolved_claims()
    if resolved and item_id in LEVERAGE_ITEMS:
        # Find claims with similar profile
        similar = [c for c in resolved
                   if c["liability_type"] == liability_type
                   and c["severity"] == severity]
        if similar:
            amounts = [c["resolution_amount"] for c in similar if c["resolution_amount"] > 0]
            if amounts:
                avg = sum(amounts) / len(amounts)
                reasoning.append(f"Based on {len(similar)} similar {liability_type}/{severity} claims (synthetic data)")
                reasoning.append(f"Average resolution: ${avg:,.0f}")
                # Don't return a cost range for leverage items — just the reasoning
                # Note: leverage string is NOT appended here; it surfaces via leverage_impact field only
                return (None, None, None, reasoning)

    return (None, None, None, reasoning)


# ============================================================================
# Cycle Time Impact
# ============================================================================

def _estimate_cycle_time_impact(
    item_id: str,
    days_overdue: int,
) -> tuple[Optional[float], Optional[str], list[str]]:
    """Estimate cycle time extension from a delayed evidence item.

    Returns: (impact_days, explanation, reasoning_lines)
    """
    timing = _load_timing()
    doc_timing = timing.get("document_timing", {})

    timing_key = CHECKLIST_TO_TIMING.get(item_id)
    if not timing_key or timing_key not in doc_timing:
        return (None, None, [])

    doc_info = doc_timing[timing_key]
    impact_per_day = doc_info.get("cycle_time_impact_per_day_late", 0)
    expected_day = doc_info.get("expected_by_day")
    critical_day = doc_info.get("critical_overdue_day")

    reasoning = []

    if days_overdue <= 0:
        return (None, None, [])

    impact = days_overdue * impact_per_day

    if impact_per_day > 0:
        reasoning.append(f"Each day late adds ~{impact_per_day} day(s) to cycle time")
        reasoning.append(f"Currently {days_overdue} days overdue → +{impact:.0f} days estimated impact")

    if critical_day and days_overdue > (critical_day - (expected_day or 0)):
        reasoning.append(f"Past critical threshold (day {critical_day}) — escalation recommended")

    note = doc_info.get("note")
    if note:
        # Fix common UTF-8-misread-as-cp1252 mojibake in JSON-sourced strings
        # (e.g. em-dash U+2014 written UTF-8 then read latin-1 produces "â€")
        note = _fix_mojibake(note)
        # Suppress note if it's semantically the same as the leverage_impact
        # for this item — caller (forecast_evidence_gaps) handles dedup, but we
        # keep the raw note for now and let the caller filter.
        reasoning.append(note)

    explanation = f"+{impact:.0f} days estimated cycle time extension ({days_overdue} days overdue × {impact_per_day} impact factor)"

    return (impact, explanation, reasoning)


def _fix_mojibake(s: str) -> str:
    """Repair common UTF-8 → latin-1/cp1252 mis-decode artifacts in strings
    loaded from JSON files that were saved with the wrong encoding."""
    if not isinstance(s, str) or "Ã" not in s and "â" not in s:
        return s
    # Most common: em-dash and en-dash
    s = s.replace("â\u0080\u0094", "—")  # em-dash mojibake variant
    s = s.replace("â€\"", "—")           # em-dash as typically printed
    s = s.replace("â€\u201d", "—")       # em-dash with smart quote artifact
    s = s.replace("â€\u201c", "–")       # en-dash with smart quote artifact
    s = s.replace("â€™", "'")            # right single quote
    s = s.replace("â€œ", '"')            # left double quote
    s = s.replace("â€\u009d", '"')      # right double quote
    s = s.replace("â€¦", "...")          # ellipsis
    s = s.replace("Ã©", "é")
    s = s.replace("Ã¨", "è")
    return s


def _normalize_for_dedup(s: str) -> str:
    """Lowercase, strip punctuation, collapse whitespace, and normalize a few
    near-synonyms so that semantically identical reasoning lines can be
    de-duplicated against the leverage_impact text.
    """
    if not isinstance(s, str):
        return ""
    t = _fix_mojibake(s).lower().strip()
    # Strip trailing punctuation
    t = t.rstrip(".!?")
    # Synonym substitutions for the cases we've seen drift between
    # LEVERAGE_ITEMS and the timing JSON notes
    t = t.replace("hipaa authorization", "hipaa release")
    t = t.replace("authorization is a blocker", "release is a blocker")
    # Collapse all dashes
    for d in ("—", "–", "-"):
        t = t.replace(d, "-")
    # Collapse whitespace
    t = " ".join(t.split())
    return t


# ============================================================================
# Priority Calculation
# ============================================================================

def _calculate_priority(
    item_id: str,
    days_overdue: int,
    cost_low: Optional[float],
    cost_high: Optional[float],
    cycle_impact: Optional[float],
) -> str:
    """Calculate priority based on cost, time, and strategic importance."""

    # Critical: high cost + overdue + blocker item
    if item_id in ("medical_authorization", "medical_records") and days_overdue > 14:
        return "critical"
    if cost_high and cost_high > 100000 and days_overdue > 7:
        return "critical"
    if item_id == "product_inspection" and days_overdue > 14:
        return "critical"  # Spoilation risk

    # High: moderate cost or significant delay
    if cost_high and cost_high > 30000:
        return "high"
    if cycle_impact and cycle_impact > 20:
        return "high"
    if days_overdue > 21:
        return "high"

    # Medium: some impact
    if days_overdue > 7:
        return "medium"
    if cost_high and cost_high > 5000:
        return "medium"

    return "low"


# ============================================================================
# Main Forecaster
# ============================================================================

def forecast_evidence_gaps(
    checklist_items: list[dict],
    claim_profile: dict,
    elapsed_days: int,
) -> ForecastSummary:
    """Generate forecasts for all missing/overdue checklist items.

    Args:
        checklist_items: List of checklist item dicts with 'id', 'name', 'status',
                        'expected_by_day' fields
        claim_profile: Dict with severity, injury_type, liability_type, represented, etc.
        elapsed_days: Days since date of loss

    Returns:
        ForecastSummary with individual forecasts and aggregate stats
    """
    summary = ForecastSummary(claim_profile=claim_profile)

    for item in checklist_items:
        status = item.get("status", "")
        if status not in ("missing", "not_yet_due"):
            continue

        item_id = item.get("id", "")
        item_name = item.get("name", item_id)
        expected_by = item.get("expected_by_day")

        # Calculate days overdue
        days_overdue = 0
        if expected_by and elapsed_days > expected_by:
            days_overdue = elapsed_days - expected_by

        # Skip items that aren't forecastable
        timing_key = CHECKLIST_TO_TIMING.get(item_id)
        if timing_key is None and item_id not in COST_RELEVANT_ITEMS and item_id not in LEVERAGE_ITEMS:
            continue

        # Get timing info
        timing = _load_timing()
        doc_timing = timing.get("document_timing", {}).get(timing_key or "", {})

        # Estimate cost exposure
        cost_low, cost_high, cost_cat, cost_reasoning = _estimate_cost_exposure(item_id, claim_profile)

        # Estimate cycle time impact
        cycle_impact, cycle_explanation, cycle_reasoning = _estimate_cycle_time_impact(item_id, days_overdue)

        # Get leverage impact
        leverage = LEVERAGE_ITEMS.get(item_id)

        # Combine reasoning — leverage_impact is a separate field; never duplicate it into reasoning
        all_reasoning = []
        if cost_reasoning:
            all_reasoning.extend(cost_reasoning)
        if cycle_reasoning:
            all_reasoning.extend(cycle_reasoning)
        if leverage and leverage not in all_reasoning:
            pass  # leverage surfaces via leverage_impact field only, not reasoning

        # Strip any reasoning line that semantically duplicates the leverage
        # text (handles the case where the JSON-sourced cycle-time `note`
        # carries the same warning as LEVERAGE_ITEMS).
        if leverage:
            leverage_normalized = _normalize_for_dedup(leverage)
            all_reasoning = [
                r for r in all_reasoning
                if _normalize_for_dedup(r) != leverage_normalized
            ]

        # Also dedup near-duplicate reasoning lines against each other
        # (catches e.g. "HIPAA release is a blocker" from cost_reasoning
        # vs. "HIPAA authorization is a blocker." from the timing note).
        seen_norms = set()
        deduped_reasoning = []
        for r in all_reasoning:
            n = _normalize_for_dedup(r)
            if n and n not in seen_norms:
                seen_norms.add(n)
                deduped_reasoning.append(_fix_mojibake(r))
        all_reasoning = deduped_reasoning

        # Calculate priority
        priority = _calculate_priority(item_id, days_overdue, cost_low, cost_high, cycle_impact)

        forecast = GapForecast(
            checklist_item_id=item_id,
            checklist_item_name=item_name,
            status=status,
            days_overdue=days_overdue,
            expected_by_day=expected_by or doc_timing.get("expected_by_day"),
            critical_overdue_day=doc_timing.get("critical_overdue_day"),
            cost_exposure_low=cost_low,
            cost_exposure_high=cost_high,
            cost_exposure_category=cost_cat,
            cycle_time_impact_days=cycle_impact,
            cycle_time_explanation=cycle_explanation,
            leverage_impact=leverage,
            reasoning=all_reasoning,
            priority=priority,
        )

        summary.forecasts.append(forecast)

        # Aggregate
        summary.total_missing += 1
        if days_overdue > 0:
            summary.total_overdue += 1
        if cost_low:
            summary.total_cost_exposure_low += cost_low
        if cost_high:
            summary.total_cost_exposure_high += cost_high
        if cycle_impact:
            summary.total_cycle_time_impact += cycle_impact

    # Sort by priority (critical first)
    priority_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    summary.forecasts.sort(key=lambda f: (priority_order.get(f.priority, 4), -f.days_overdue))

    return summary


# ============================================================================
# Test
# ============================================================================

if __name__ == "__main__":
    # Simulate a checklist for Scenario 1 at Day 38
    # Premises/tenant, moderate severity, fracture, represented
    s1_checklist = [
        {"id": "policy_verification", "name": "CGL Policy Verification", "status": "present"},
        {"id": "police_fire_report", "name": "Police Report", "status": "present"},
        {"id": "claimant_statement", "name": "Claimant Statement", "status": "missing", "expected_by_day": 14},
        {"id": "witness_statements", "name": "Witness Statements", "status": "present"},
        {"id": "medical_authorization", "name": "HIPAA Release", "status": "missing", "expected_by_day": 14},
        {"id": "medical_records", "name": "Medical Records", "status": "missing", "expected_by_day": 30},
        {"id": "medical_bills", "name": "Medical Bills", "status": "missing", "expected_by_day": 30},
        {"id": "insured_statement", "name": "Insured Statement", "status": "missing", "expected_by_day": 10},
        {"id": "attorney_letter", "name": "Attorney Letter", "status": "present"},
        {"id": "photos_of_loss", "name": "Photos of Loss Location", "status": "missing", "expected_by_day": 7},
        {"id": "surveillance_footage", "name": "Surveillance Footage", "status": "missing", "expected_by_day": 7},
        {"id": "premises_maintenance", "name": "Maintenance Records", "status": "missing"},
    ]

    s1_profile = {
        "severity": "moderate",
        "injury_type": "fracture",
        "liability_type": "premises",
        "represented": True,
        "jurisdiction": "TN",
    }

    print("=" * 70)
    print("  EVIDENCE GAP FORECASTER — TEST (Scenario 1, Day 38)")
    print("=" * 70)

    result = forecast_evidence_gaps(s1_checklist, s1_profile, elapsed_days=38)

    print(f"\n  Total missing items: {result.total_missing}")
    print(f"  Total overdue: {result.total_overdue}")
    print(f"  Total cost exposure: ${result.total_cost_exposure_low:,.0f} – ${result.total_cost_exposure_high:,.0f}")
    print(f"  Total cycle time impact: +{result.total_cycle_time_impact:.0f} days")

    for f in result.forecasts:
        icon = {"critical": "🔴", "high": "🟠", "medium": "🟡", "low": "⚪"}.get(f.priority, "?")
        print(f"\n  {icon} [{f.priority.upper()}] {f.checklist_item_name}")
        print(f"     Status: {f.status} | Overdue: {f.days_overdue} days")
        if f.expected_by_day:
            print(f"     Expected by day {f.expected_by_day}, critical at day {f.critical_overdue_day}")
        if f.cost_exposure_low is not None:
            print(f"     Cost exposure: ${f.cost_exposure_low:,.0f} – ${f.cost_exposure_high:,.0f} ({f.cost_exposure_category})")
        if f.cycle_time_impact_days:
            print(f"     Cycle time: {f.cycle_time_explanation}")
        if f.leverage_impact:
            print(f"     Leverage: {f.leverage_impact}")
        if f.reasoning:
            print(f"     Reasoning:")
            for r in f.reasoning:
                print(f"       → {r}")

    # Test Scenario 2 — Products, severe burn
    print(f"\n\n{'=' * 70}")
    print("  EVIDENCE GAP FORECASTER — TEST (Scenario 2, Day 18)")
    print("=" * 70)

    s2_checklist = [
        {"id": "policy_verification", "name": "CGL Policy Verification", "status": "present"},
        {"id": "claimant_statement", "name": "Claimant Statement", "status": "missing", "expected_by_day": 14},
        {"id": "medical_records", "name": "Medical Records", "status": "missing", "expected_by_day": 30},
        {"id": "medical_bills", "name": "Medical Bills", "status": "present"},
        {"id": "product_identification", "name": "Product ID / Batch Records", "status": "missing", "expected_by_day": 7},
        {"id": "product_inspection", "name": "Product Inspection", "status": "missing", "expected_by_day": 21},
        {"id": "recall_history", "name": "Recall History", "status": "present"},
        {"id": "attorney_letter", "name": "Attorney Letter", "status": "present"},
    ]

    s2_profile = {
        "severity": "severe",
        "injury_type": "burn",
        "liability_type": "products",
        "represented": True,
        "product_recalled": False,
    }

    result2 = forecast_evidence_gaps(s2_checklist, s2_profile, elapsed_days=18)

    print(f"\n  Total missing items: {result2.total_missing}")
    print(f"  Total overdue: {result2.total_overdue}")
    print(f"  Total cost exposure: ${result2.total_cost_exposure_low:,.0f} – ${result2.total_cost_exposure_high:,.0f}")
    print(f"  Total cycle time impact: +{result2.total_cycle_time_impact:.0f} days")

    for f in result2.forecasts:
        icon = {"critical": "🔴", "high": "🟠", "medium": "🟡", "low": "⚪"}.get(f.priority, "?")
        print(f"\n  {icon} [{f.priority.upper()}] {f.checklist_item_name}")
        print(f"     Status: {f.status} | Overdue: {f.days_overdue} days")
        if f.cost_exposure_low is not None:
            print(f"     Cost exposure: ${f.cost_exposure_low:,.0f} – ${f.cost_exposure_high:,.0f}")
        if f.cycle_time_impact_days:
            print(f"     Cycle time: {f.cycle_time_explanation}")
        if f.leverage_impact:
            print(f"     Leverage: {f.leverage_impact}")
        if f.reasoning:
            print(f"     Reasoning:")
            for r in f.reasoning:
                print(f"       → {r}")

    print(f"\n{'=' * 70}")
    print("  Data source: synthetic_distribution_model")
    print(f"{'=' * 70}")