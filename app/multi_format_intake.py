"""
ClaimCompass Pro — Multi-Format Intake API (Day 8-9).

REST endpoint that accepts claim data in multiple formats:
  1. ACORD Form 3 JSON — matches our existing 26-field schema
  2. Generic JSON — minimum viable fields, flexible structure
  3. Raw text — email body or plain text, extracts claim-relevant fields via regex

Returns the same full response as the PDF upload path:
  claim record, checklist, state, trust anchors, deviation alerts,
  evidence gap forecasts, and similar claims.

Addresses:
  - Zack #29: "meeting customer where they are — API or file"
  - Dylan #11: "every insurer is its own monster, no standardized formats"
  - Dylan #15: "the sale cycle and integration work" — reduce integration friction
  - Zack #33: "how can technology make the sales cycle easier"
  - Zack #34: "generalists — you're doing API design, not just AI features"

Design: Format detection is automatic. Send JSON with a "format" hint or
let the system auto-detect. Raw text goes through regex extraction.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from typing import Optional, Any


# ============================================================================
# Format Detection
# ============================================================================

class IntakeFormat(str, Enum):
    ACORD_3 = "acord_3"
    GENERIC = "generic"
    RAW_TEXT = "raw_text"
    UNKNOWN = "unknown"


def detect_format(data: dict | str) -> IntakeFormat:
    """Auto-detect the intake format from the data.

    - If it's a string → raw text
    - If it's a dict with ACORD-specific fields → ACORD 3
    - If it's a dict with basic claim fields → generic
    """
    if isinstance(data, str):
        return IntakeFormat.RAW_TEXT

    if not isinstance(data, dict):
        return IntakeFormat.UNKNOWN

    # Check for explicit format hint
    fmt = data.get("format", "").lower()
    if fmt == "acord_3":
        return IntakeFormat.ACORD_3
    if fmt == "generic":
        return IntakeFormat.GENERIC
    if fmt == "raw_text":
        return IntakeFormat.RAW_TEXT

    # Auto-detect from field names
    acord_fields = {"insured_name", "date_of_loss", "policy_number", "liability_type",
                    "claimant_name", "carrier_name", "carrier_naic_code"}
    present = set(data.get("data", data).keys())

    if len(present & acord_fields) >= 4:
        return IntakeFormat.ACORD_3

    # Check for generic minimum fields
    generic_fields = {"claimant", "insured", "incident_date", "description",
                      "injury", "location", "loss_date"}
    if len(present & generic_fields) >= 3:
        return IntakeFormat.GENERIC

    return IntakeFormat.UNKNOWN


# ============================================================================
# ACORD 3 JSON Parser
# ============================================================================

def parse_acord_json(data: dict) -> dict:
    """Parse ACORD Form 3 JSON into our standard claim record format.
    Expects fields matching our 26-field schema.
    """
    d = data.get("data", data)

    return {
        "insured_name": d.get("insured_name", ""),
        "date_of_loss": d.get("date_of_loss", ""),
        "report_date": d.get("report_date", ""),
        "policy_number": d.get("policy_number", ""),
        "carrier_name": d.get("carrier_name", ""),
        "carrier_naic_code": d.get("carrier_naic_code", ""),
        "liability_type": d.get("liability_type", "premises"),
        "premises_type": d.get("premises_type"),
        "premises_role": d.get("premises_role"),
        "products_role": d.get("products_role"),
        "product_description": d.get("product_description"),
        "manufacturer_name": d.get("manufacturer_name"),
        "claimant_name": d.get("claimant_name", ""),
        "claimant_age": d.get("claimant_age"),
        "claimant_occupation": d.get("claimant_occupation"),
        "injury_description": d.get("injury_description", ""),
        "treatment_description": d.get("treatment_description"),
        "property_damage_description": d.get("property_damage_description"),
        "property_damage_amount": d.get("property_damage_amount"),
        "loss_location": d.get("loss_location", ""),
        "insured_location_code": d.get("insured_location_code"),
        "witness_count": d.get("witness_count", 0),
        "authority_department": d.get("authority_department"),
        "authority_report_number": d.get("authority_report_number"),
        "property_owner_name": d.get("property_owner_name"),
        "producer_contact": d.get("producer_contact"),
        "extraction_path": "api_acord_json",
        "populated_fields": sum(1 for v in d.values() if v is not None and v != ""),
        "format_detected": "acord_3",
    }


# ============================================================================
# Generic JSON Parser
# ============================================================================

# Maps common field name variants to our standard fields
GENERIC_FIELD_MAP = {
    # Insured
    "insured": "insured_name",
    "insured_name": "insured_name",
    "policyholder": "insured_name",
    "business_name": "insured_name",
    "company": "insured_name",

    # Claimant
    "claimant": "claimant_name",
    "claimant_name": "claimant_name",
    "injured_party": "claimant_name",
    "plaintiff": "claimant_name",
    "patient": "claimant_name",

    # Dates
    "date_of_loss": "date_of_loss",
    "loss_date": "date_of_loss",
    "incident_date": "date_of_loss",
    "accident_date": "date_of_loss",
    "occurrence_date": "date_of_loss",
    "report_date": "report_date",
    "filed_date": "report_date",

    # Policy
    "policy_number": "policy_number",
    "policy": "policy_number",
    "policy_no": "policy_number",
    "claim_number": "policy_number",

    # Carrier
    "carrier": "carrier_name",
    "carrier_name": "carrier_name",
    "insurance_company": "carrier_name",
    "insurer": "carrier_name",
    "naic": "carrier_naic_code",
    "naic_code": "carrier_naic_code",

    # Injury/Description
    "description": "injury_description",
    "injury": "injury_description",
    "injury_description": "injury_description",
    "injuries": "injury_description",
    "damages": "injury_description",

    # Location
    "location": "loss_location",
    "loss_location": "loss_location",
    "incident_location": "loss_location",
    "address": "loss_location",
    "venue": "loss_location",

    # Type
    "type": "liability_type",
    "liability_type": "liability_type",
    "claim_type": "liability_type",
    "coverage_type": "liability_type",
}


def parse_generic_json(data: dict) -> dict:
    """Parse a generic JSON format into our standard claim record.
    Handles flexible field naming via the GENERIC_FIELD_MAP.
    """
    d = data.get("data", data)
    result = {}

    for key, value in d.items():
        normalized_key = key.lower().strip().replace(" ", "_").replace("-", "_")
        standard_key = GENERIC_FIELD_MAP.get(normalized_key)
        if standard_key and value:
            result[standard_key] = value

    # Ensure required fields have defaults
    result.setdefault("insured_name", "")
    result.setdefault("date_of_loss", "")
    result.setdefault("claimant_name", "")
    result.setdefault("injury_description", "")
    result.setdefault("loss_location", "")
    result.setdefault("liability_type", "premises")
    result.setdefault("witness_count", 0)

    result["extraction_path"] = "api_generic_json"
    result["populated_fields"] = sum(1 for v in result.values() if v is not None and v != "")
    result["format_detected"] = "generic"

    return result


# ============================================================================
# Raw Text Parser
# ============================================================================

def parse_raw_text(text: str) -> dict:
    """Extract claim-relevant fields from raw text (email body, notes, etc.)
    using regex patterns. No LLM calls — deterministic extraction.
    """
    result = {}

    # Date patterns
    date_pattern = r'(\d{1,2}[/\-]\d{1,2}[/\-]\d{2,4})'
    dates = re.findall(date_pattern, text)
    if dates:
        result["date_of_loss"] = dates[0]
        if len(dates) > 1:
            result["report_date"] = dates[1]

    # Policy number patterns
    policy_pattern = r'(?:policy|claim|file)\s*(?:#|no\.?|number)?\s*:?\s*([A-Z0-9][\w\-]{4,})'
    policy_match = re.search(policy_pattern, text, re.IGNORECASE)
    if policy_match:
        result["policy_number"] = policy_match.group(1)

    # Dollar amounts
    amount_pattern = r'\$\s*([\d,]+(?:\.\d{2})?)'
    amounts = re.findall(amount_pattern, text)
    if amounts:
        # Largest amount is likely the claim/damage amount
        parsed_amounts = [float(a.replace(',', '')) for a in amounts]
        result["property_damage_amount"] = max(parsed_amounts)

    # Names — look for "Re:" or "Claimant:" or "Insured:" patterns
    name_patterns = [
        (r'(?:claimant|injured(?:\s+party)?|patient)\s*:?\s*([A-Z][a-z]+(?:\s+[A-Z]\.?\s*)?[A-Z][a-z]+)', "claimant_name"),
        (r'(?:insured|policyholder|business)\s*:?\s*([A-Z][\w\s,\.]+?)(?:\n|$|,\s*(?:located|at|policy))', "insured_name"),
        (r'Re:\s*([A-Z][\w\s\.]+?)\s*(?:v\.|vs\.?|–|—|,)', "claimant_name"),
    ]
    for pattern, field_name in name_patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match and field_name not in result:
            result[field_name] = match.group(1).strip()

    # Location — look for addresses with city, state patterns
    location_patterns = [
        r'(?:at|in|located at|premises at|location:)\s*(\d+[^,\n]+,\s*[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*,?\s*[A-Z]{2}(?:\s+\d{5})?)',
        r'(\d+\s+[\w\s]+(?:Street|St|Avenue|Ave|Road|Rd|Drive|Dr|Boulevard|Blvd|Pike|Way|Lane|Ln)[\w\s,]*[A-Z]{2}(?:\s+\d{5})?)',
    ]
    for pattern in location_patterns:
        loc_match = re.search(pattern, text, re.IGNORECASE)
        if loc_match:
            result["loss_location"] = loc_match.group(1).strip()[:120]
            break

    # Liability type detection
    text_lower = text.lower()
    if any(kw in text_lower for kw in ["product", "defect", "manufacturer", "recall", "warning label"]):
        result["liability_type"] = "products"
    elif any(kw in text_lower for kw in ["slip", "fall", "premises", "property", "building", "stair"]):
        result["liability_type"] = "premises"
    else:
        result["liability_type"] = "premises"  # Default

    # Injury keywords
    injury_keywords = []
    for kw in ["fracture", "burn", "concussion", "laceration", "sprain", "contusion",
               "dislocation", "amputation", "spinal", "brain injury", "surgery"]:
        if kw in text_lower:
            injury_keywords.append(kw)
    if injury_keywords:
        result["injury_description"] = ", ".join(injury_keywords) + " (extracted from text)"

    # Witness count
    witness_match = re.search(r'(\d+)\s*witness', text, re.IGNORECASE)
    if witness_match:
        result["witness_count"] = int(witness_match.group(1))

    # Defaults
    result.setdefault("insured_name", "")
    result.setdefault("date_of_loss", "")
    result.setdefault("claimant_name", "")
    result.setdefault("injury_description", "")
    result.setdefault("loss_location", "")
    result.setdefault("witness_count", 0)

    result["extraction_path"] = "api_raw_text_regex"
    result["populated_fields"] = sum(1 for v in result.values() if v is not None and v != "")
    result["format_detected"] = "raw_text"

    return result


# ============================================================================
# Unified Intake
# ============================================================================

@dataclass
class IntakeResult:
    """Result of multi-format intake processing."""
    success: bool
    format_detected: IntakeFormat
    claim_record: dict
    field_count: int = 0
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "success": self.success,
            "formatDetected": self.format_detected.value,
            "claimRecord": self.claim_record,
            "fieldCount": self.field_count,
            "warnings": self.warnings,
            "errors": self.errors,
        }


def process_intake(data: Any) -> IntakeResult:
    """Process intake data in any supported format.

    Args:
        data: Can be:
            - dict with "format" hint and "data" payload (explicit)
            - dict with claim fields (auto-detected)
            - str (raw text, auto-detected)

    Returns:
        IntakeResult with parsed claim record
    """
    fmt = detect_format(data)
    warnings = []
    errors = []

    if fmt == IntakeFormat.UNKNOWN:
        return IntakeResult(
            success=False,
            format_detected=fmt,
            claim_record={},
            errors=["Could not detect intake format. Send ACORD JSON, generic JSON, or raw text."],
        )

    try:
        if fmt == IntakeFormat.ACORD_3:
            record = parse_acord_json(data)
        elif fmt == IntakeFormat.GENERIC:
            record = parse_generic_json(data)
            warnings.append("Generic format detected — some fields may not map correctly. "
                           "Use ACORD 3 JSON format for full field coverage.")
        elif fmt == IntakeFormat.RAW_TEXT:
            record = parse_raw_text(data if isinstance(data, str) else data.get("data", ""))
            warnings.append("Raw text parsed via regex — extraction confidence is lower than structured formats. "
                           "Review extracted fields for accuracy.")
        else:
            return IntakeResult(
                success=False,
                format_detected=fmt,
                claim_record={},
                errors=[f"Unsupported format: {fmt}"],
            )
    except Exception as e:
        return IntakeResult(
            success=False,
            format_detected=fmt,
            claim_record={},
            errors=[f"Parse error: {str(e)}"],
        )

    # Validate minimum required fields
    required = ["insured_name", "date_of_loss"]
    missing = [f for f in required if not record.get(f)]
    if missing:
        warnings.append(f"Missing recommended fields: {', '.join(missing)}. "
                       f"Claim processing will continue with available data.")

    field_count = record.get("populated_fields", 0)

    return IntakeResult(
        success=True,
        format_detected=fmt,
        claim_record=record,
        field_count=field_count,
        warnings=warnings,
        errors=errors,
    )


# ============================================================================
# Test
# ============================================================================

if __name__ == "__main__":
    import json

    print("=" * 70)
    print("  MULTI-FORMAT INTAKE — TEST")
    print("=" * 70)

    # Test 1: ACORD 3 JSON
    print("\n  Test 1: ACORD 3 JSON")
    print("-" * 70)
    acord_data = {
        "format": "acord_3",
        "data": {
            "insured_name": "Maplewood Kitchen Group, LLC",
            "date_of_loss": "2026-03-14",
            "report_date": "2026-03-28",
            "policy_number": "CGL-884471-B2",
            "carrier_name": "Continental Guaranty Insurance Company",
            "carrier_naic_code": "28258",
            "liability_type": "premises",
            "premises_role": "tenant",
            "claimant_name": "Patricia A. Reyes",
            "claimant_age": 52,
            "claimant_occupation": "Registered Nurse",
            "injury_description": "Possible right hip fracture, soft-tissue injury",
            "loss_location": "Nashville, TN",
            "witness_count": 2,
        }
    }
    result1 = process_intake(acord_data)
    print(f"  Format: {result1.format_detected.value}")
    print(f"  Success: {result1.success}")
    print(f"  Fields: {result1.field_count}")
    print(f"  Insured: {result1.claim_record.get('insured_name')}")
    print(f"  Claimant: {result1.claim_record.get('claimant_name')}")
    print(f"  Warnings: {result1.warnings}")

    # Test 2: Generic JSON (different field names)
    print(f"\n\n  Test 2: Generic JSON (flexible field names)")
    print("-" * 70)
    generic_data = {
        "policyholder": "ThermaWeld Industries, Inc.",
        "incident_date": "2026-03-20",
        "injured_party": "James R. Whitfield",
        "insurance_company": "Pinnacle Casualty & Surety Co.",
        "naic_code": "31402",
        "injury": "Second and third degree burns to hands and forearms",
        "location": "Nashville, TN",
        "claim_type": "products",
    }
    result2 = process_intake(generic_data)
    print(f"  Format: {result2.format_detected.value}")
    print(f"  Success: {result2.success}")
    print(f"  Fields: {result2.field_count}")
    print(f"  Insured: {result2.claim_record.get('insured_name')}")
    print(f"  Claimant: {result2.claim_record.get('claimant_name')}")
    print(f"  Type: {result2.claim_record.get('liability_type')}")
    print(f"  Warnings: {result2.warnings}")

    # Test 3: Raw text (email body)
    print(f"\n\n  Test 3: Raw Text (email body)")
    print("-" * 70)
    email_text = """
    Re: Patricia Reyes v. Maplewood Kitchen Group

    Please be advised that on 03/14/2026, our client Patricia Reyes sustained 
    injuries at the premises located at 1847 Gallatin Pike, Nashville TN. 

    Ms. Reyes suffered a right hip fracture and contusion after slipping on 
    an unmarked wet floor in the restaurant seating area. She was transported 
    to Vanderbilt UMC for emergency treatment.

    Policy #CGL-884471-B2. There were 2 witnesses present at the time of 
    the incident.

    Medical bills to date total $11,830.00.

    Filed on 03/28/2026.
    """
    result3 = process_intake(email_text)
    print(f"  Format: {result3.format_detected.value}")
    print(f"  Success: {result3.success}")
    print(f"  Fields: {result3.field_count}")
    print(f"  Claimant: {result3.claim_record.get('claimant_name')}")
    print(f"  DOL: {result3.claim_record.get('date_of_loss')}")
    print(f"  Policy: {result3.claim_record.get('policy_number')}")
    print(f"  Location: {result3.claim_record.get('loss_location')}")
    print(f"  Injury: {result3.claim_record.get('injury_description')}")
    print(f"  Witnesses: {result3.claim_record.get('witness_count')}")
    print(f"  Damage amt: {result3.claim_record.get('property_damage_amount')}")
    print(f"  Type: {result3.claim_record.get('liability_type')}")
    print(f"  Warnings: {result3.warnings}")

    # Test 4: Auto-detect (no format hint)
    print(f"\n\n  Test 4: Auto-detect (ACORD fields, no hint)")
    print("-" * 70)
    auto_data = {
        "insured_name": "Blueridge Hardware & Home, LLC",
        "date_of_loss": "2026-04-03",
        "liability_type": "products",
        "claimant_name": "Howard S. Nakamura",
        "carrier_naic_code": "19704",
    }
    result4 = process_intake(auto_data)
    print(f"  Format: {result4.format_detected.value}")
    print(f"  Auto-detected as: {result4.claim_record.get('format_detected')}")

    # Test 5: Invalid input
    print(f"\n\n  Test 5: Invalid input")
    print("-" * 70)
    result5 = process_intake({"random_field": "random_value"})
    print(f"  Format: {result5.format_detected.value}")
    print(f"  Success: {result5.success}")
    print(f"  Errors: {result5.errors}")

    print(f"\n{'=' * 70}")
