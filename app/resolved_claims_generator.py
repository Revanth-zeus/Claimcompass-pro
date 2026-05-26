"""
ClaimCompass Pro — Resolved Claims Generator (Day 1).

Generates 250 synthetic resolved liability claims with realistic distributions.
Used by: Similar Claims Engine (KNN search), Evidence Gap Forecaster (cost ranges),
Deviation Detector (expected cost benchmarks).

CRITICAL: Every record has "data_source": "synthetic_distribution_model".
This label is NEVER removed. Anyone inspecting the data knows it's synthetic.

Distributions are modeled on publicly available insurance industry reports:
- NAIC Annual Report (claim type distributions)
- IRC Countrywide Auto injury studies (severity distributions)
- CLM Litigation Management studies (litigation rates by representation)

These are reasonable approximations, NOT exact reproductions. The distributions
are designed to make the demo realistic, not to make claims about the industry.
"""

from __future__ import annotations

import json
import random
import hashlib
from dataclasses import dataclass, asdict
from datetime import date, timedelta
from pathlib import Path
from typing import Optional


# ============================================================================
# Distribution tables — each one has a comment explaining the source logic
# ============================================================================

# Liability type distribution: ~65% premises, ~30% products, ~5% both
# Source logic: premises claims (slip-and-fall, negligent security, etc.)
# dominate CGL portfolios. Products liability is less common but higher severity.
LIABILITY_TYPES = [
    ("premises", 0.65),
    ("products", 0.30),
    ("both", 0.05),
]

# Premises subtypes with relative frequency
PREMISES_SUBTYPES = [
    ("slip_and_fall", 0.35),
    ("trip_and_fall", 0.15),
    ("falling_object", 0.08),
    ("negligent_security", 0.07),
    ("dog_bite", 0.06),
    ("swimming_pool", 0.05),
    ("elevator_escalator", 0.04),
    ("fire_smoke", 0.06),
    ("structural_failure", 0.04),
    ("hvac_mechanical", 0.05),
    ("parking_lot", 0.05),
]

# Products subtypes with relative frequency
PRODUCTS_SUBTYPES = [
    ("consumer_appliance", 0.20),
    ("industrial_equipment", 0.15),
    ("power_tool", 0.12),
    ("ladder_scaffold", 0.10),
    ("automotive_part", 0.08),
    ("food_beverage", 0.08),
    ("pharmaceutical", 0.05),
    ("medical_device", 0.05),
    ("sporting_goods", 0.07),
    ("furniture", 0.05),
    ("children_product", 0.05),
]

# Injury types with severity multiplier
INJURY_TYPES = [
    ("soft_tissue", 0.30, 1.0),       # most common, lowest severity
    ("fracture", 0.18, 2.5),
    ("laceration", 0.12, 1.3),
    ("burn", 0.08, 2.8),
    ("concussion_tbi", 0.06, 3.5),
    ("sprain_strain", 0.10, 1.2),
    ("contusion", 0.06, 0.8),
    ("dislocation", 0.04, 2.0),
    ("amputation", 0.02, 5.0),        # rare, highest severity
    ("internal_organ", 0.02, 4.5),
    ("spinal", 0.02, 4.8),
]

# Severity levels — affects cost and cycle time
SEVERITY_LEVELS = [
    ("minor", 0.35, (2000, 15000)),        # cost range
    ("moderate", 0.35, (15000, 75000)),
    ("severe", 0.20, (75000, 250000)),
    ("catastrophic", 0.10, (250000, 1500000)),
]

# Jurisdictions — affects litigation rate and cost multiplier
# Cost multiplier reflects relative claims costs by state
JURISDICTIONS = [
    ("TX", 0.15, 1.0, 0.20),   # (state, frequency, cost_mult, litigation_rate)
    ("CA", 0.12, 1.4, 0.28),
    ("FL", 0.10, 1.1, 0.25),
    ("NY", 0.08, 1.5, 0.30),
    ("IL", 0.06, 1.1, 0.22),
    ("PA", 0.06, 1.0, 0.18),
    ("OH", 0.05, 0.9, 0.16),
    ("GA", 0.05, 1.0, 0.19),
    ("NC", 0.04, 0.9, 0.15),
    ("TN", 0.04, 0.95, 0.17),
    ("NJ", 0.04, 1.3, 0.26),
    ("VA", 0.03, 0.95, 0.16),
    ("MI", 0.03, 1.0, 0.18),
    ("AZ", 0.03, 1.05, 0.20),
    ("CO", 0.03, 1.05, 0.19),
    ("MA", 0.02, 1.3, 0.24),
    ("WA", 0.02, 1.1, 0.20),
    ("MO", 0.02, 0.9, 0.17),
    ("LA", 0.02, 1.15, 0.22),
    ("SC", 0.01, 0.85, 0.15),
]

# Resolution types
RESOLUTION_TYPES = ["settled", "litigated", "denied"]

# Premises roles
PREMISES_ROLES = [
    ("owner", 0.45),
    ("tenant", 0.40),
    ("manager", 0.15),
]

# Products roles
PRODUCTS_ROLES = [
    ("manufacturer", 0.35),
    ("vendor", 0.40),
    ("distributor", 0.25),
]

# Claimant age distribution (working-age bias for liability claims)
AGE_RANGES = [
    ((18, 30), 0.15),
    ((31, 45), 0.30),
    ((46, 60), 0.30),
    ((61, 75), 0.20),
    ((76, 90), 0.05),
]

# Key differentiator notes — what made this claim unusual
DIFFERENTIATORS_PREMISES = [
    "Prior complaints about same hazard on file",
    "Security camera footage confirmed claimant account",
    "Security camera footage contradicted claimant account",
    "Maintenance log showed deferred repairs",
    "Multiple prior claims at same location",
    "Insured had active OSHA violations at time of loss",
    "Property inspection 30 days before loss showed no defects",
    "Weather conditions contributed to incident",
    "Claimant had pre-existing condition at same body part",
    "Claimant failed to use marked walkway",
    "Inadequate lighting documented at premises",
    "No warning signs posted despite known hazard",
    "Third-party contractor responsible for maintenance",
    "Lease agreement unclear on maintenance responsibility",
    "Witness corroboration strong — 3+ independent witnesses",
    "No witnesses — single-claimant account only",
    "Late reporting — 30+ day gap between loss and report",
    "Same-day reporting with contemporaneous documentation",
    "Claimant represented within 7 days of loss",
    "Surveillance footage preserved within 48 hours",
]

DIFFERENTIATORS_PRODUCTS = [
    "Product subject to active CPSC recall",
    "Product modified by end user — warranty void",
    "Foreign manufacturer — domestic distributor only",
    "Batch-specific defect identified by manufacturer",
    "Product used outside intended purpose per manual",
    "Warning labels present and legible at time of inspection",
    "Warning labels faded or missing at time of inspection",
    "Prior FDA alert on similar product class",
    "No prior incidents with this product model",
    "Multiple prior incidents with same product model",
    "Product inspection preserved chain of custody",
    "Product disposed of before inspection — spoilation issue",
    "Manufacturing defect vs. design defect dispute",
    "Expert witness testimony on product failure mode",
    "Claimant did not follow assembly instructions",
    "Retail point-of-sale records confirmed purchase",
    "No purchase records — claimant claims secondhand",
    "Product less than 1 year old at time of incident",
    "Product over 10 years old — wear and tear argument",
    "Manufacturer cooperated fully with investigation",
]


# ============================================================================
# Generator
# ============================================================================

def _weighted_choice(options: list[tuple]) -> tuple:
    """Pick from a list of (value, weight, ...) tuples."""
    values = [o[0] for o in options]
    weights = [o[1] for o in options]
    return random.choices(options, weights=weights, k=1)[0]


def generate_one_claim(claim_index: int, seed_date: date = date(2024, 1, 1)) -> dict:
    """Generate a single synthetic resolved claim."""

    # Liability type
    lt_row = _weighted_choice(LIABILITY_TYPES)
    liability_type = lt_row[0]

    # Subtype and role
    if liability_type == "premises":
        subtype_row = _weighted_choice(PREMISES_SUBTYPES)
        subtype = subtype_row[0]
        role_row = _weighted_choice(PREMISES_ROLES)
        role = role_row[0]
        products_role = None
        product_recalled = False
        osha_violations = random.random() < 0.08  # 8% have OSHA violations
        fda_alert = False
    elif liability_type == "products":
        subtype_row = _weighted_choice(PRODUCTS_SUBTYPES)
        subtype = subtype_row[0]
        role_row = _weighted_choice(PRODUCTS_ROLES)
        products_role = role_row[0]
        role = None
        product_recalled = random.random() < 0.12  # 12% involve recalled products
        osha_violations = False
        fda_alert = subtype in ("pharmaceutical", "medical_device") and random.random() < 0.15
    else:  # both
        subtype_row = _weighted_choice(PREMISES_SUBTYPES)
        subtype = subtype_row[0]
        role_row = _weighted_choice(PREMISES_ROLES)
        role = role_row[0]
        products_role = _weighted_choice(PRODUCTS_ROLES)[0]
        product_recalled = random.random() < 0.10
        osha_violations = random.random() < 0.06
        fda_alert = False

    # Injury
    injury_row = _weighted_choice(INJURY_TYPES)
    injury_type = injury_row[0]
    injury_severity_mult = injury_row[2]

    # Severity
    severity_row = _weighted_choice(SEVERITY_LEVELS)
    severity = severity_row[0]
    base_cost_low, base_cost_high = severity_row[2]

    # Jurisdiction
    jurisdiction_row = _weighted_choice(JURISDICTIONS)
    jurisdiction = jurisdiction_row[0]
    jurisdiction_cost_mult = jurisdiction_row[2]
    base_litigation_rate = jurisdiction_row[3]

    # Claimant age
    age_row = _weighted_choice(AGE_RANGES)
    claimant_age = random.randint(age_row[0][0], age_row[0][1])

    # Witness count
    witness_count = random.choices([0, 1, 2, 3, 4, 5], weights=[0.25, 0.30, 0.25, 0.12, 0.05, 0.03], k=1)[0]

    # Attorney representation
    # Higher for severe injuries, catastrophic, certain jurisdictions
    rep_base = 0.30
    if severity in ("severe", "catastrophic"):
        rep_base += 0.25
    if jurisdiction in ("CA", "NY", "FL", "NJ"):
        rep_base += 0.10
    represented = random.random() < min(rep_base, 0.85)

    # Resolution type
    # Litigation rate depends on: representation, severity, jurisdiction
    lit_rate = base_litigation_rate
    if represented:
        lit_rate *= 2.3  # represented claimants litigate far more often
    if severity == "catastrophic":
        lit_rate *= 1.5
    if product_recalled:
        lit_rate *= 0.7  # recall = manufacturer often settles faster
    lit_rate = min(lit_rate, 0.75)

    denied_rate = 0.08
    if witness_count == 0 and not represented:
        denied_rate = 0.15

    roll = random.random()
    if roll < denied_rate:
        resolution_type = "denied"
    elif roll < denied_rate + lit_rate:
        resolution_type = "litigated"
    else:
        resolution_type = "settled"

    # Resolution amount
    cost_mult = injury_severity_mult * jurisdiction_cost_mult
    if osha_violations:
        cost_mult *= 1.3
    if product_recalled:
        cost_mult *= 1.5
    if represented:
        cost_mult *= 1.4
    if fda_alert:
        cost_mult *= 1.2

    if resolution_type == "denied":
        resolution_amount = 0
        initial_reserve = int(base_cost_low * cost_mult * random.uniform(0.5, 1.0))
        final_reserve = 0
    elif resolution_type == "litigated":
        # Litigated claims cost more and take longer
        resolution_amount = int(random.uniform(base_cost_low, base_cost_high) * cost_mult * random.uniform(1.2, 2.0))
        initial_reserve = int(resolution_amount * random.uniform(0.4, 0.7))
        final_reserve = int(resolution_amount * random.uniform(0.85, 1.1))
    else:
        # Settled
        resolution_amount = int(random.uniform(base_cost_low, base_cost_high) * cost_mult * random.uniform(0.6, 1.3))
        initial_reserve = int(resolution_amount * random.uniform(0.5, 0.8))
        final_reserve = int(resolution_amount * random.uniform(0.9, 1.05))

    # Elapsed days to resolution
    if resolution_type == "denied":
        elapsed_days = random.randint(14, 90)
    elif resolution_type == "settled":
        base_days = {"minor": (30, 120), "moderate": (60, 240), "severe": (120, 365), "catastrophic": (180, 540)}
        low_d, high_d = base_days[severity]
        elapsed_days = random.randint(low_d, high_d)
    else:  # litigated
        base_days = {"minor": (180, 365), "moderate": (270, 540), "severe": (365, 730), "catastrophic": (540, 1095)}
        low_d, high_d = base_days[severity]
        elapsed_days = random.randint(low_d, high_d)

    # Date of loss — random within 2022-2025
    days_offset = random.randint(0, 1095)  # ~3 years
    date_of_loss = seed_date + timedelta(days=days_offset)
    date_of_resolution = date_of_loss + timedelta(days=elapsed_days)

    # Checklist completeness at resolution
    if resolution_type == "denied":
        checklist_completeness = random.uniform(0.3, 0.6)
    elif resolution_type == "settled":
        checklist_completeness = random.uniform(0.7, 0.95)
    else:
        checklist_completeness = random.uniform(0.85, 1.0)

    # Key differentiator
    if liability_type == "premises":
        differentiator = random.choice(DIFFERENTIATORS_PREMISES)
    elif liability_type == "products":
        differentiator = random.choice(DIFFERENTIATORS_PRODUCTS)
    else:
        differentiator = random.choice(DIFFERENTIATORS_PREMISES + DIFFERENTIATORS_PRODUCTS)

    # Claim ID — deterministic from index
    claim_id = f"RC-{claim_index:04d}"

    return {
        "claim_id": claim_id,
        "data_source": "synthetic_distribution_model",
        "date_of_loss": str(date_of_loss),
        "date_of_resolution": str(date_of_resolution),
        "liability_type": liability_type,
        "claim_subtype": subtype,
        "premises_role": role,
        "products_role": products_role,
        "injury_type": injury_type,
        "severity": severity,
        "jurisdiction": jurisdiction,
        "claimant_age": claimant_age,
        "witness_count": witness_count,
        "represented": represented,
        "osha_violations": osha_violations,
        "product_recalled": product_recalled,
        "fda_alert": fda_alert,
        "resolution_type": resolution_type,
        "resolution_amount": resolution_amount,
        "initial_reserve": initial_reserve,
        "final_reserve": final_reserve,
        "elapsed_days_to_resolution": elapsed_days,
        "checklist_completeness": round(checklist_completeness, 2),
        "key_differentiator": differentiator,
    }


def generate_claims(n: int = 250, seed: int = 42) -> list[dict]:
    """Generate n synthetic resolved claims with fixed seed for reproducibility."""
    random.seed(seed)
    return [generate_one_claim(i + 1) for i in range(n)]


def print_distribution_summary(claims: list[dict]) -> None:
    """Print distribution summary for review."""
    from collections import Counter

    n = len(claims)
    print(f"\n{'='*60}")
    print(f"  RESOLVED CLAIMS DATASET — {n} records")
    print(f"{'='*60}")

    # Liability type
    lt = Counter(c["liability_type"] for c in claims)
    print(f"\nLiability Type:")
    for k, v in sorted(lt.items(), key=lambda x: -x[1]):
        print(f"  {k:15s} {v:4d} ({v/n*100:.1f}%)")

    # Severity
    sev = Counter(c["severity"] for c in claims)
    print(f"\nSeverity:")
    for k in ["minor", "moderate", "severe", "catastrophic"]:
        v = sev.get(k, 0)
        print(f"  {k:15s} {v:4d} ({v/n*100:.1f}%)")

    # Resolution type
    rt = Counter(c["resolution_type"] for c in claims)
    print(f"\nResolution Type:")
    for k, v in sorted(rt.items(), key=lambda x: -x[1]):
        print(f"  {k:15s} {v:4d} ({v/n*100:.1f}%)")

    # Representation
    rep = sum(1 for c in claims if c["represented"])
    print(f"\nRepresented: {rep} ({rep/n*100:.1f}%)")

    # Resolution amounts (excluding denied)
    non_denied = [c for c in claims if c["resolution_type"] != "denied"]
    if non_denied:
        amounts = [c["resolution_amount"] for c in non_denied]
        print(f"\nResolution Amounts (non-denied, n={len(non_denied)}):")
        print(f"  Min:    ${min(amounts):>12,}")
        print(f"  Median: ${sorted(amounts)[len(amounts)//2]:>12,}")
        print(f"  Mean:   ${sum(amounts)//len(amounts):>12,}")
        print(f"  Max:    ${max(amounts):>12,}")

    # Elapsed days
    days = [c["elapsed_days_to_resolution"] for c in claims]
    print(f"\nElapsed Days to Resolution:")
    print(f"  Min:    {min(days):>6d}")
    print(f"  Median: {sorted(days)[len(days)//2]:>6d}")
    print(f"  Mean:   {sum(days)//len(days):>6d}")
    print(f"  Max:    {max(days):>6d}")

    # Top jurisdictions
    jur = Counter(c["jurisdiction"] for c in claims)
    print(f"\nTop 10 Jurisdictions:")
    for k, v in jur.most_common(10):
        print(f"  {k:4s} {v:4d} ({v/n*100:.1f}%)")

    # OSHA / CPSC / FDA flags
    osha = sum(1 for c in claims if c["osha_violations"])
    cpsc = sum(1 for c in claims if c["product_recalled"])
    fda = sum(1 for c in claims if c["fda_alert"])
    print(f"\nRegulatory Flags:")
    print(f"  OSHA violations:  {osha:3d} ({osha/n*100:.1f}%)")
    print(f"  Product recalled: {cpsc:3d} ({cpsc/n*100:.1f}%)")
    print(f"  FDA alert:        {fda:3d} ({fda/n*100:.1f}%)")

    # Litigation rate by representation
    rep_claims = [c for c in claims if c["represented"]]
    unrep_claims = [c for c in claims if not c["represented"]]
    rep_lit = sum(1 for c in rep_claims if c["resolution_type"] == "litigated")
    unrep_lit = sum(1 for c in unrep_claims if c["resolution_type"] == "litigated")
    if rep_claims:
        print(f"\nLitigation Rate by Representation:")
        print(f"  Represented:   {rep_lit}/{len(rep_claims)} ({rep_lit/len(rep_claims)*100:.1f}%)")
    if unrep_claims:
        print(f"  Unrepresented: {unrep_lit}/{len(unrep_claims)} ({unrep_lit/len(unrep_claims)*100:.1f}%)")

    print(f"\n{'='*60}")


if __name__ == "__main__":
    # Generate 5 sample claims for review
    print("SAMPLE — 5 claims for review:\n")
    samples = generate_claims(5, seed=42)
    for c in samples:
        print(json.dumps(c, indent=2))
        print()

    # Generate full 250 and show distribution summary
    full = generate_claims(250, seed=42)
    print_distribution_summary(full)

    # Save to data/
    output_path = Path(__file__).parent.parent / "data" / "resolved_claims.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w") as f:
        json.dump(full, f, indent=2)
    print(f"\nSaved {len(full)} claims to {output_path}")
