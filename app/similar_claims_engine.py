"""
ClaimCompass Pro — Similar Claims Engine (Day 5-7).

Given the current claim's profile, find the 5 most similar resolved claims
and show their outcomes — resolution type, amount, cycle time, and the
key differentiator that made each claim unique.

Architecture:
  1. Build a feature vector from the current claim
  2. Normalize features (min-max scaling)
  3. Compute weighted Euclidean distance against all resolved claims
  4. Return top K matches with similarity scores
  5. Aggregate: "3/5 settled ($85K-$120K, 120-180 days), 2/5 litigated"

The integration enrichment that makes this smart:
  OSHA violations, CPSC recalls, and FDA alerts are used as FEATURES
  in the similarity search — not just display panels. A claim with a
  recalled product matches against other recalled-product claims.

Addresses:
  - Dylan #20: "Netflix-style five closest claims" — confirmed valuable
  - Dylan #18: "where is this claim going to go" — precedent-based trajectory
  - Dylan #19: "opinionation" — system has a view based on precedent
  - Zack #24: "unstructured data → structured insights" — career thesis
  - Zack #26: "show the thinking" — similarity score breakdown

CRITICAL: All results labeled with data_source: synthetic_distribution_model.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


# ============================================================================
# Feature Engineering
# ============================================================================

# Feature weights — higher weight = more influence on similarity
FEATURE_WEIGHTS = {
    "liability_type": 3.0,     # Premises vs products is the primary branch
    "severity": 2.5,           # Severity drives cost more than anything
    "injury_type": 2.0,        # Injury type affects treatment costs
    "represented": 2.0,        # Representation changes everything
    "jurisdiction": 1.0,       # Jurisdiction affects litigation rate
    "witness_count": 1.0,      # Witnesses affect defense position
    "claimant_age": 0.5,       # Age affects recovery and damages
    "osha_violations": 1.5,    # Regulatory flags change exposure
    "product_recalled": 2.0,   # Recall changes the entire trajectory
    "fda_alert": 1.5,          # FDA involvement escalates
    "checklist_completeness": 0.8,  # How complete the file is
}

# Categorical encoding maps
LIABILITY_MAP = {"premises": 0, "products": 1, "both": 2}
SEVERITY_MAP = {"minor": 0, "moderate": 1, "severe": 2, "catastrophic": 3}
INJURY_MAP = {
    "contusion": 0, "sprain_strain": 1, "soft_tissue": 2, "laceration": 3,
    "dislocation": 4, "fracture": 5, "burn": 6, "concussion_tbi": 7,
    "internal_organ": 8, "spinal": 9, "amputation": 10,
}

# Jurisdiction groupings (for similarity — exact match isn't needed,
# but same region = more similar)
JURISDICTION_GROUPS = {
    "northeast": ["NY", "NJ", "MA", "PA", "CT"],
    "southeast": ["FL", "GA", "NC", "SC", "VA", "TN"],
    "midwest": ["IL", "OH", "MI", "MO", "IA"],
    "southwest": ["TX", "AZ", "CO", "LA"],
    "west": ["CA", "WA", "OR"],
}


def _jurisdiction_to_group(state: str) -> int:
    for i, (_, states) in enumerate(JURISDICTION_GROUPS.items()):
        if state in states:
            return i
    return len(JURISDICTION_GROUPS)  # "other" group


def _build_feature_vector(claim: dict) -> list[float]:
    """Convert a claim dict into a numeric feature vector."""
    return [
        LIABILITY_MAP.get(claim.get("liability_type", ""), 0),
        SEVERITY_MAP.get(claim.get("severity", ""), 1),
        INJURY_MAP.get(claim.get("injury_type", ""), 2),
        1.0 if claim.get("represented", False) else 0.0,
        _jurisdiction_to_group(claim.get("jurisdiction", "")),
        min(claim.get("witness_count", 0), 5) / 5.0,  # Normalize to 0-1
        claim.get("claimant_age", 45) / 90.0,           # Normalize to 0-1
        1.0 if claim.get("osha_violations", False) else 0.0,
        1.0 if claim.get("product_recalled", False) else 0.0,
        1.0 if claim.get("fda_alert", False) else 0.0,
        claim.get("checklist_completeness", 0.5),
    ]


def _weighted_distance(v1: list[float], v2: list[float], weights: list[float]) -> float:
    """Compute weighted Euclidean distance between two feature vectors."""
    total = 0.0
    for a, b, w in zip(v1, v2, weights):
        total += w * (a - b) ** 2
    return math.sqrt(total)


# ============================================================================
# Result Types
# ============================================================================

@dataclass
class SimilarClaim:
    """A single similar claim from the resolved dataset."""
    claim_id: str
    similarity_score: float       # 0-100, higher = more similar
    distance: float               # Raw distance (lower = more similar)
    liability_type: str
    severity: str
    injury_type: str
    jurisdiction: str
    represented: bool
    resolution_type: str          # settled, litigated, denied
    resolution_amount: int
    elapsed_days: int
    key_differentiator: str
    osha_violations: bool = False
    product_recalled: bool = False
    fda_alert: bool = False

    def to_dict(self) -> dict:
        return {
            "claimId": self.claim_id,
            "similarityScore": round(self.similarity_score, 1),
            "liabilityType": self.liability_type,
            "severity": self.severity,
            "injuryType": self.injury_type.replace("_", " ").title(),
            "jurisdiction": self.jurisdiction,
            "represented": self.represented,
            "resolutionType": self.resolution_type,
            "resolutionAmount": self.resolution_amount,
            "elapsedDays": self.elapsed_days,
            "keyDifferentiator": self.key_differentiator,
            "oshaViolations": self.osha_violations,
            "productRecalled": self.product_recalled,
            "fdaAlert": self.fda_alert,
        }


@dataclass
class ResolutionAggregate:
    """Aggregate statistics for a resolution type."""
    resolution_type: str
    count: int
    percentage: float
    amount_low: int
    amount_high: int
    amount_avg: int
    days_low: int
    days_high: int
    days_avg: int

    def to_dict(self) -> dict:
        return {
            "resolutionType": self.resolution_type,
            "count": self.count,
            "percentage": round(self.percentage, 1),
            "amountRange": {"low": self.amount_low, "high": self.amount_high, "avg": self.amount_avg},
            "daysRange": {"low": self.days_low, "high": self.days_high, "avg": self.days_avg},
        }


@dataclass
class SimilarClaimsResult:
    """Complete result from the Similar Claims Engine."""
    similar_claims: list[SimilarClaim] = field(default_factory=list)
    aggregates: list[ResolutionAggregate] = field(default_factory=list)
    key_insight: Optional[str] = None
    total_resolved_claims: int = 0
    data_source: str = "synthetic_distribution_model"

    def to_dict(self) -> dict:
        return {
            "similarClaims": [c.to_dict() for c in self.similar_claims],
            "aggregates": [a.to_dict() for a in self.aggregates],
            "keyInsight": self.key_insight,
            "totalResolvedClaims": self.total_resolved_claims,
            "dataSource": self.data_source,
        }


# ============================================================================
# Engine
# ============================================================================

_resolved_claims: Optional[list[dict]] = None
_feature_cache: Optional[list[tuple[dict, list[float]]]] = None


def _load_and_cache() -> list[tuple[dict, list[float]]]:
    """Load resolved claims and pre-compute feature vectors."""
    global _resolved_claims, _feature_cache
    if _feature_cache is not None:
        return _feature_cache

    path = Path(__file__).parent.parent / "data" / "resolved_claims.json"
    if not path.exists():
        return []

    with open(path) as f:
        _resolved_claims = json.load(f)

    _feature_cache = []
    for claim in _resolved_claims:
        vec = _build_feature_vector(claim)
        _feature_cache.append((claim, vec))

    return _feature_cache


def find_similar_claims(
    current_claim: dict,
    k: int = 5,
) -> SimilarClaimsResult:
    """Find the K most similar resolved claims to the current claim.

    Args:
        current_claim: Dict with liability_type, severity, injury_type,
                       represented, jurisdiction, witness_count, claimant_age,
                       osha_violations, product_recalled, fda_alert,
                       checklist_completeness
        k: Number of similar claims to return (default 5)

    Returns:
        SimilarClaimsResult with matches, aggregates, and key insight
    """
    cache = _load_and_cache()
    if not cache:
        return SimilarClaimsResult()

    # Build current claim's feature vector
    current_vec = _build_feature_vector(current_claim)

    # Feature weight list (same order as feature vector)
    weight_keys = [
        "liability_type", "severity", "injury_type", "represented",
        "jurisdiction", "witness_count", "claimant_age",
        "osha_violations", "product_recalled", "fda_alert",
        "checklist_completeness",
    ]
    weights = [FEATURE_WEIGHTS[k] for k in weight_keys]

    # Compute distances
    distances = []
    for claim, vec in cache:
        dist = _weighted_distance(current_vec, vec, weights)
        distances.append((dist, claim))

    # Sort by distance (ascending)
    distances.sort(key=lambda x: x[0])

    # Convert top K to SimilarClaim objects
    # Normalize distances to similarity scores (0-100)
    max_dist = distances[-1][0] if distances else 1.0
    min_dist = distances[0][0] if distances else 0.0
    dist_range = max_dist - min_dist if max_dist > min_dist else 1.0

    similar = []
    for dist, claim in distances[:k]:
        # Similarity: 100 = identical, 0 = most different
        score = max(0, 100 * (1 - (dist - min_dist) / dist_range))

        similar.append(SimilarClaim(
            claim_id=claim["claim_id"],
            similarity_score=score,
            distance=dist,
            liability_type=claim["liability_type"],
            severity=claim["severity"],
            injury_type=claim["injury_type"],
            jurisdiction=claim["jurisdiction"],
            represented=claim["represented"],
            resolution_type=claim["resolution_type"],
            resolution_amount=claim["resolution_amount"],
            elapsed_days=claim["elapsed_days_to_resolution"],
            key_differentiator=claim["key_differentiator"],
            osha_violations=claim.get("osha_violations", False),
            product_recalled=claim.get("product_recalled", False),
            fda_alert=claim.get("fda_alert", False),
        ))

    # Build aggregates by resolution type
    aggregates = []
    for res_type in ["settled", "litigated", "denied"]:
        matches = [c for c in similar if c.resolution_type == res_type]
        if not matches:
            continue

        amounts = [c.resolution_amount for c in matches]
        days = [c.elapsed_days for c in matches]

        aggregates.append(ResolutionAggregate(
            resolution_type=res_type,
            count=len(matches),
            percentage=len(matches) / len(similar) * 100,
            amount_low=min(amounts),
            amount_high=max(amounts),
            amount_avg=sum(amounts) // len(amounts),
            days_low=min(days),
            days_high=max(days),
            days_avg=sum(days) // len(days),
        ))

    # Generate key insight
    insight = _generate_insight(similar, current_claim)

    result = SimilarClaimsResult(
        similar_claims=similar,
        aggregates=aggregates,
        key_insight=insight,
        total_resolved_claims=len(cache),
    )

    return result


def _generate_insight(similar: list[SimilarClaim], current: dict) -> str:
    """Generate a key insight from the similar claims analysis."""
    if not similar:
        return "No similar claims found in the dataset."

    settled = [c for c in similar if c.resolution_type == "settled"]
    litigated = [c for c in similar if c.resolution_type == "litigated"]
    denied = [c for c in similar if c.resolution_type == "denied"]

    parts = []

    # Resolution distribution
    if len(settled) > len(litigated):
        s_amounts = [c.resolution_amount for c in settled]
        parts.append(
            f"{len(settled)}/{len(similar)} similar claims settled "
            f"(${min(s_amounts):,}–${max(s_amounts):,})"
        )
    elif len(litigated) > len(settled):
        l_amounts = [c.resolution_amount for c in litigated]
        parts.append(
            f"{len(litigated)}/{len(similar)} similar claims went to litigation "
            f"(${min(l_amounts):,}–${max(l_amounts):,})"
        )

    # Representation insight
    if current.get("represented"):
        rep_lit = [c for c in similar if c.represented and c.resolution_type == "litigated"]
        if rep_lit:
            parts.append(
                f"Represented claimants in similar cases litigated "
                f"{len(rep_lit)}/{len([c for c in similar if c.represented])} of the time"
            )

    # Regulatory flag insight
    if current.get("product_recalled"):
        recalled_matches = [c for c in similar if c.product_recalled]
        if recalled_matches:
            avg_amt = sum(c.resolution_amount for c in recalled_matches) // len(recalled_matches)
            parts.append(f"Claims with recalled products averaged ${avg_amt:,} resolution")

    if current.get("osha_violations"):
        osha_matches = [c for c in similar if c.osha_violations]
        if osha_matches:
            avg_amt = sum(c.resolution_amount for c in osha_matches) // len(osha_matches)
            parts.append(f"Claims with OSHA violations averaged ${avg_amt:,} resolution")

    # Cycle time
    all_days = [c.elapsed_days for c in similar]
    avg_days = sum(all_days) // len(all_days)
    if avg_days > 365:
        parts.append(f"Average resolution time: {avg_days // 30} months")
    else:
        parts.append(f"Average resolution time: {avg_days} days")

    return ". ".join(parts) + "."


# ============================================================================
# Test
# ============================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("  SIMILAR CLAIMS ENGINE — TEST")
    print("=" * 70)

    # Test 1: Scenario 1 — Premises, moderate, fracture, represented
    print("\n  Test 1: Premises / Moderate / Fracture / Represented (S1)")
    print("-" * 70)
    result1 = find_similar_claims({
        "liability_type": "premises",
        "severity": "moderate",
        "injury_type": "fracture",
        "represented": True,
        "jurisdiction": "TN",
        "witness_count": 2,
        "claimant_age": 52,
        "osha_violations": False,
        "product_recalled": False,
        "fda_alert": False,
        "checklist_completeness": 0.5,
    })

    print(f"\n  Dataset: {result1.total_resolved_claims} resolved claims")
    print(f"\n  Key Insight: {result1.key_insight}")
    print(f"\n  Aggregates:")
    for agg in result1.aggregates:
        print(f"    {agg.resolution_type.upper()}: {agg.count}/{len(result1.similar_claims)} "
              f"(${agg.amount_low:,}–${agg.amount_high:,}, avg ${agg.amount_avg:,}, "
              f"{agg.days_low}–{agg.days_high} days)")

    print(f"\n  Top 5 Similar Claims:")
    for c in result1.similar_claims:
        flags = []
        if c.osha_violations: flags.append("OSHA")
        if c.product_recalled: flags.append("CPSC")
        if c.fda_alert: flags.append("FDA")
        flag_str = f" [{', '.join(flags)}]" if flags else ""
        print(f"    {c.claim_id} | {c.similarity_score:5.1f}% | {c.resolution_type:10s} "
              f"| ${c.resolution_amount:>10,} | {c.elapsed_days:4d}d "
              f"| {c.injury_type:15s} | {c.jurisdiction}{flag_str}")
        print(f"             → {c.key_differentiator}")

    # Test 2: Scenario 2 — Products, severe, burn, represented
    print(f"\n\n  Test 2: Products / Severe / Burn / Represented (S2)")
    print("-" * 70)
    result2 = find_similar_claims({
        "liability_type": "products",
        "severity": "severe",
        "injury_type": "burn",
        "represented": True,
        "jurisdiction": "TN",
        "witness_count": 3,
        "claimant_age": 38,
        "osha_violations": False,
        "product_recalled": False,
        "fda_alert": False,
        "checklist_completeness": 0.6,
    })

    print(f"\n  Key Insight: {result2.key_insight}")
    print(f"\n  Aggregates:")
    for agg in result2.aggregates:
        print(f"    {agg.resolution_type.upper()}: {agg.count}/{len(result2.similar_claims)} "
              f"(${agg.amount_low:,}–${agg.amount_high:,}, avg ${agg.amount_avg:,})")

    print(f"\n  Top 5:")
    for c in result2.similar_claims:
        flags = []
        if c.product_recalled: flags.append("CPSC")
        flag_str = f" [{', '.join(flags)}]" if flags else ""
        print(f"    {c.claim_id} | {c.similarity_score:5.1f}% | {c.resolution_type:10s} "
              f"| ${c.resolution_amount:>10,} | {c.elapsed_days:4d}d{flag_str}")
        print(f"             → {c.key_differentiator}")

    # Test 3: Products with RECALL — should match recalled-product claims
    print(f"\n\n  Test 3: Products / Severe / Burn / RECALLED (tests CPSC feature)")
    print("-" * 70)
    result3 = find_similar_claims({
        "liability_type": "products",
        "severity": "severe",
        "injury_type": "burn",
        "represented": True,
        "jurisdiction": "TN",
        "witness_count": 3,
        "claimant_age": 38,
        "osha_violations": False,
        "product_recalled": True,  # KEY DIFFERENCE from Test 2
        "fda_alert": False,
        "checklist_completeness": 0.6,
    })

    recalled_count = sum(1 for c in result3.similar_claims if c.product_recalled)
    print(f"\n  Key Insight: {result3.key_insight}")
    print(f"  Recalled products in top 5: {recalled_count}/5")
    print(f"\n  Top 5:")
    for c in result3.similar_claims:
        flags = []
        if c.product_recalled: flags.append("CPSC RECALL")
        flag_str = f" [{', '.join(flags)}]" if flags else ""
        print(f"    {c.claim_id} | {c.similarity_score:5.1f}% | {c.resolution_type:10s} "
              f"| ${c.resolution_amount:>10,} | {c.elapsed_days:4d}d{flag_str}")

    print(f"\n{'=' * 70}")
    print(f"  Data source: synthetic_distribution_model")
    print(f"{'=' * 70}")
