"""
ClaimCompass Pro — Multi-Model Benchmarking Module (Day 10).

Runs the same document through multiple extraction approaches and shows
results side-by-side:
  - Path 1: pypdf digital extraction (form fields)
  - Path 2: Regex/rule-based extraction (text patterns)
  - Path 3: Keyword-contextual extraction (section-aware)

For each approach:
  - Field-by-field extraction results
  - Extraction time (ms)
  - Estimated token cost (for LLM approaches)
  - Confidence score

Auto-recommendation: "For this document type, Method X is recommended
(fastest, cheapest, 100% field agreement)"

This is the single most "Zack" feature in the build. His career thesis:
"Taking unstructured data and turning it into structured insights."
A tool that benchmarks different approaches to THAT problem and
recommends the best one — that speaks his language.

Addresses:
  - Zack #31: "try all models — maybe one is good at this doc type"
  - Zack #30: "right tool for the job, not overspending"
  - Zack #37: engineering judgment — choosing the best tool
  - Zack #25: validation methodology — empirical results, not opinions
  - Zack #27: "what changes did you make" — this IS the iteration
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Any

try:
    from pypdf import PdfReader
    HAS_PYPDF = True
except ImportError:
    HAS_PYPDF = False


# ============================================================================
# Extraction Methods
# ============================================================================

# Standard fields we try to extract from any financial document
BENCHMARK_FIELDS = [
    "document_type",        # repair_estimate, medical_bill, invoice, demand_letter
    "total_amount",         # Primary dollar amount
    "date",                 # Document date
    "reference_number",     # Claim/invoice/account number
    "payee_name",           # Who the document is for
    "provider_name",        # Who issued the document
    "line_item_count",      # Number of line items
]


@dataclass
class MethodResult:
    """Result from a single extraction method."""
    method_name: str
    fields: dict[str, Any]           # field_name -> extracted value
    extraction_time_ms: float
    estimated_token_cost: float      # $0 for non-LLM methods
    confidence: float                # 0.0 - 1.0
    fields_extracted: int
    total_fields: int
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "methodName": self.method_name,
            "fields": self.fields,
            "extractionTimeMs": round(self.extraction_time_ms, 2),
            "estimatedTokenCost": self.estimated_token_cost,
            "confidence": round(self.confidence, 2),
            "fieldsExtracted": self.fields_extracted,
            "totalFields": self.total_fields,
            "notes": self.notes,
        }


def _extract_pypdf(pdf_path: str) -> MethodResult:
    """Method 1: pypdf form field extraction.
    Best for: fillable PDFs with named form fields.
    Cost: $0. Speed: fastest.
    """
    start = time.perf_counter()
    fields = {}
    notes = []

    if not HAS_PYPDF:
        return MethodResult(
            method_name="pypdf_form_fields",
            fields={},
            extraction_time_ms=0,
            estimated_token_cost=0.0,
            confidence=0.0,
            fields_extracted=0,
            total_fields=len(BENCHMARK_FIELDS),
            notes=["pypdf not installed"],
        )

    try:
        reader = PdfReader(pdf_path)
        form_fields = reader.get_fields() or {}

        if form_fields:
            # This is a fillable PDF — great for ACORD forms
            fields["document_type"] = "fillable_pdf"
            fields["total_amount"] = None  # Form fields rarely have a "total" field
            fields["line_item_count"] = len(form_fields)
            notes.append(f"Found {len(form_fields)} named form fields")
            notes.append("Ideal for ACORD forms — deterministic, zero cost")
        else:
            notes.append("No form fields found — this is a flat/printed PDF")
            # Fall through to text extraction
            text = ""
            for page in reader.pages:
                text += page.extract_text() or ""

            if text.strip():
                # Can still extract some fields from text
                amounts = re.findall(r'\$\s*([\d,]+(?:\.\d{2})?)', text)
                if amounts:
                    parsed = [float(a.replace(',', '')) for a in amounts]
                    fields["total_amount"] = max(parsed)
                    fields["line_item_count"] = len(set(parsed)) - 1  # Subtract the total

                dates = re.findall(r'(\d{1,2}/\d{1,2}/\d{2,4}|\w+ \d{1,2},? \d{4})', text)
                if dates:
                    fields["date"] = dates[0]

                notes.append(f"Extracted {len(text)} characters of text from flat PDF")
            else:
                notes.append("No text extractable — would need OCR or vision model")

    except Exception as e:
        notes.append(f"pypdf error: {str(e)}")

    elapsed = (time.perf_counter() - start) * 1000

    extracted_count = sum(1 for v in fields.values() if v is not None)

    return MethodResult(
        method_name="pypdf_form_fields",
        fields=fields,
        extraction_time_ms=elapsed,
        estimated_token_cost=0.0,
        confidence=0.9 if form_fields else 0.5,
        fields_extracted=extracted_count,
        total_fields=len(BENCHMARK_FIELDS),
        notes=notes,
    )


def _extract_regex(text: str) -> MethodResult:
    """Method 2: Regex pattern extraction.
    Best for: structured text with predictable patterns.
    Cost: $0. Speed: very fast.
    """
    start = time.perf_counter()
    fields = {}
    notes = []

    # Document type detection
    text_lower = text.lower()
    if "repair estimate" in text_lower or "scope of work" in text_lower:
        fields["document_type"] = "repair_estimate"
    elif "medical bill" in text_lower or "cpt code" in text_lower or "itemized" in text_lower:
        fields["document_type"] = "medical_bill"
    elif "invoice" in text_lower and ("bill to" in text_lower or "payment terms" in text_lower):
        fields["document_type"] = "invoice"
    elif "demand" in text_lower and ("attorney" in text_lower or "counsel" in text_lower):
        fields["document_type"] = "demand_letter"
    else:
        fields["document_type"] = "unknown"

    # All dollar amounts
    amounts = re.findall(r'\$\s*([\d,]+(?:\.\d{2})?)', text)
    if amounts:
        parsed = [float(a.replace(',', '')) for a in amounts]
        fields["total_amount"] = max(parsed)
        fields["line_item_count"] = len(set(parsed)) - 1
        notes.append(f"Found {len(amounts)} dollar amounts, max=${max(parsed):,.2f}")

    # Dates
    dates = re.findall(r'(\d{1,2}/\d{1,2}/\d{2,4}|\w+ \d{1,2},? \d{4})', text)
    if dates:
        fields["date"] = dates[0]

    # Reference numbers
    ref_patterns = [
        r'(?:claim|account|invoice|file)\s*(?:#|no\.?|number)?\s*:?\s*([A-Z0-9][\w\-]{4,})',
    ]
    for pattern in ref_patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            fields["reference_number"] = match.group(1)
            break

    # Names
    name_patterns = [
        (r'(?:prepared for|bill to|patient)\s*:?\s*([A-Z][\w\s,\.]+?)(?:\n|$)', "payee_name"),
        (r'^([A-Z][\w\s,\.&]+?(?:LLC|Inc|Corp|LLP|Co\.|Associates|Partners))', "provider_name"),
    ]
    for pattern, field_name in name_patterns:
        match = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
        if match:
            fields[field_name] = match.group(1).strip()[:80]

    elapsed = (time.perf_counter() - start) * 1000
    extracted_count = sum(1 for v in fields.values() if v is not None)

    return MethodResult(
        method_name="regex_pattern",
        fields=fields,
        extraction_time_ms=elapsed,
        estimated_token_cost=0.0,
        confidence=0.7,
        fields_extracted=extracted_count,
        total_fields=len(BENCHMARK_FIELDS),
        notes=notes,
    )


def _extract_keyword_contextual(text: str) -> MethodResult:
    """Method 3: Keyword-contextual extraction.
    Looks for keywords like TOTAL, SUBTOTAL, GRAND TOTAL near dollar amounts.
    More precise than raw regex for finding the primary amount.
    Cost: $0. Speed: fast.
    """
    start = time.perf_counter()
    fields = {}
    notes = []

    # Document type (same as regex)
    text_lower = text.lower()
    if "repair estimate" in text_lower or "scope of work" in text_lower:
        fields["document_type"] = "repair_estimate"
    elif "medical bill" in text_lower or "cpt code" in text_lower:
        fields["document_type"] = "medical_bill"
    elif "invoice" in text_lower and "bill to" in text_lower:
        fields["document_type"] = "invoice"
    elif "demand" in text_lower and "attorney" in text_lower:
        fields["document_type"] = "demand_letter"
    else:
        fields["document_type"] = "unknown"

    # TOTAL amount — keyword-contextual (more precise than max-regex)
    total_patterns = [
        r'TOTAL\s+(?:ESTIMATE|CHARGES|DUE|DEMAND|AMOUNT)\s*\$?\s*([\d,]+(?:\.\d{2})?)',
        r'(?:GRAND TOTAL|TOTAL DUE|AMOUNT DUE)\s*[:.]?\s*\$?\s*([\d,]+(?:\.\d{2})?)',
        r'TOTAL\s*\$?\s*([\d,]+(?:\.\d{2})?)',
    ]
    for pattern in total_patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            raw = match.group(1).replace(',', '')
            fields["total_amount"] = float(raw)
            notes.append(f"Found TOTAL via keyword: ${float(raw):,.2f}")
            break

    # Demand amount — specific pattern for demand letters
    if fields.get("document_type") == "demand_letter":
        demand_patterns = [
            r'(?:demand|sum of)\s*(?:of\s*)?\$?\s*([\d,]+(?:\.\d{2})?)',
        ]
        for pattern in demand_patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                raw = match.group(1).replace(',', '')
                demand_val = float(raw)
                if "total_amount" not in fields or demand_val > fields.get("total_amount", 0):
                    fields["total_amount"] = demand_val
                    notes.append(f"Found demand amount: ${demand_val:,.2f}")
                break

    # Line items — count rows between header and total
    all_amounts = re.findall(r'\$\s*([\d,]+(?:\.\d{2})?)', text)
    if all_amounts:
        fields["line_item_count"] = max(0, len(set(all_amounts)) - 2)  # Subtract subtotal+total

    # Date — look near "Date:" or "Date of" keywords
    date_patterns = [
        r'(?:date|dated)\s*:?\s*(\w+ \d{1,2},?\s*\d{4})',
        r'(?:date|dated)\s*:?\s*(\d{1,2}/\d{1,2}/\d{2,4})',
    ]
    for pattern in date_patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            fields["date"] = match.group(1).strip()
            break

    # Reference — keyword-contextual
    ref_patterns = [
        r'(?:claim|account|invoice|file)\s*(?:#|no\.?|number|ref)\s*:?\s*([A-Z0-9][\w\-]{4,})',
    ]
    for pattern in ref_patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            fields["reference_number"] = match.group(1)
            break

    elapsed = (time.perf_counter() - start) * 1000
    extracted_count = sum(1 for v in fields.values() if v is not None)

    return MethodResult(
        method_name="keyword_contextual",
        fields=fields,
        extraction_time_ms=elapsed,
        estimated_token_cost=0.0,
        confidence=0.85,
        fields_extracted=extracted_count,
        total_fields=len(BENCHMARK_FIELDS),
        notes=notes,
    )


def _stub_llm_result(text: str) -> MethodResult:
    """Method 4: LLM extraction (STUBBED — shows what it WOULD cost).
    In production, this would call Gemini/Claude/GPT to extract fields.
    For now, returns a cost estimate and placeholder.
    """
    start = time.perf_counter()

    # Estimate token count (~4 chars per token)
    token_count = len(text) // 4
    # Gemini 2.5 Flash: ~$0.15 per million input tokens
    estimated_cost = (token_count / 1_000_000) * 0.15

    elapsed = (time.perf_counter() - start) * 1000

    return MethodResult(
        method_name="gemini_2.5_flash_vision",
        fields={"document_type": "(stubbed)", "total_amount": "(stubbed)"},
        extraction_time_ms=elapsed,
        estimated_token_cost=estimated_cost,
        confidence=0.0,  # Can't score a stub
        fields_extracted=0,
        total_fields=len(BENCHMARK_FIELDS),
        notes=[
            "STUBBED — Gemini 2.5 Flash not called in demo mode",
            f"Estimated input: ~{token_count} tokens",
            f"Estimated cost: ${estimated_cost:.6f} per document",
            "In production: best for handwritten, scanned, or complex-layout documents",
            "Not recommended for structured/typed documents (regex is free and faster)",
        ],
    )


# ============================================================================
# Benchmark Result
# ============================================================================

@dataclass
class FieldComparison:
    """Comparison of a single field across methods."""
    field_name: str
    values: dict[str, Any]     # method_name -> extracted value
    agreement: bool             # Do all non-null values agree?
    consensus_value: Any = None # The agreed-upon value (if agreement)

    def to_dict(self) -> dict:
        return {
            "fieldName": self.field_name,
            "values": {k: str(v) if v is not None else None for k, v in self.values.items()},
            "agreement": self.agreement,
            "consensusValue": str(self.consensus_value) if self.consensus_value else None,
        }


@dataclass
class BenchmarkResult:
    """Complete benchmark comparison across all methods."""
    document_name: str
    methods: list[MethodResult]
    field_comparisons: list[FieldComparison]
    recommendation: str
    recommendation_reason: str
    agreement_rate: float        # 0-100%
    total_fields: int

    def to_dict(self) -> dict:
        return {
            "documentName": self.document_name,
            "methods": [m.to_dict() for m in self.methods],
            "fieldComparisons": [f.to_dict() for f in self.field_comparisons],
            "recommendation": self.recommendation,
            "recommendationReason": self.recommendation_reason,
            "agreementRate": round(self.agreement_rate, 1),
            "totalFields": self.total_fields,
        }


# ============================================================================
# Benchmark Engine
# ============================================================================

def benchmark_document(
    pdf_path: str,
    doc_name: str = "",
) -> BenchmarkResult:
    """Run all extraction methods on a document and compare results.

    Args:
        pdf_path: Path to the PDF file
        doc_name: Human-readable document name

    Returns:
        BenchmarkResult with method comparisons and recommendation
    """
    if not doc_name:
        doc_name = Path(pdf_path).name

    # Extract text from PDF (shared across regex/keyword methods)
    text = ""
    if HAS_PYPDF:
        try:
            reader = PdfReader(pdf_path)
            for page in reader.pages:
                text += page.extract_text() or ""
        except Exception:
            pass

    # Run all methods
    methods = [
        _extract_pypdf(pdf_path),
        _extract_regex(text),
        _extract_keyword_contextual(text),
        _stub_llm_result(text),
    ]

    # Build field-by-field comparison (exclude stubbed LLM)
    active_methods = [m for m in methods if m.method_name != "gemini_2.5_flash_vision"]
    comparisons = []
    agreements = 0
    total_comparable = 0

    for field_name in BENCHMARK_FIELDS:
        values = {}
        for m in active_methods:
            val = m.fields.get(field_name)
            values[m.method_name] = val

        # Check agreement (ignoring None values)
        non_null = {k: v for k, v in values.items() if v is not None}
        if len(non_null) >= 2:
            total_comparable += 1
            unique_vals = set()
            for v in non_null.values():
                if isinstance(v, float):
                    unique_vals.add(round(v, 2))
                else:
                    unique_vals.add(str(v).lower().strip())

            agreement = len(unique_vals) == 1
            if agreement:
                agreements += 1
                consensus = list(non_null.values())[0]
            else:
                consensus = None

            comparisons.append(FieldComparison(
                field_name=field_name,
                values=values,
                agreement=agreement,
                consensus_value=consensus,
            ))
        elif len(non_null) == 1:
            comparisons.append(FieldComparison(
                field_name=field_name,
                values=values,
                agreement=True,
                consensus_value=list(non_null.values())[0],
            ))

    agreement_rate = (agreements / total_comparable * 100) if total_comparable > 0 else 0

    # Generate recommendation
    recommendation, reason = _generate_recommendation(methods, agreement_rate, comparisons)

    return BenchmarkResult(
        document_name=doc_name,
        methods=methods,
        field_comparisons=comparisons,
        recommendation=recommendation,
        recommendation_reason=reason,
        agreement_rate=agreement_rate,
        total_fields=len(BENCHMARK_FIELDS),
    )


def _generate_recommendation(
    methods: list[MethodResult],
    agreement_rate: float,
    comparisons: list[FieldComparison],
) -> tuple[str, str]:
    """Generate a recommendation for the best extraction method."""

    active = [m for m in methods if m.method_name != "gemini_2.5_flash_vision"]

    # Score each method
    scores = {}
    for m in active:
        score = 0
        score += m.confidence * 40                    # Confidence: 40 points max
        score += (m.fields_extracted / max(m.total_fields, 1)) * 30  # Coverage: 30 points
        score += max(0, 20 - m.extraction_time_ms) * 1.5  # Speed bonus: up to 30 points
        score -= m.estimated_token_cost * 10000        # Cost penalty
        scores[m.method_name] = score

    best = max(scores, key=scores.get)

    # Build reason
    best_method = next(m for m in active if m.method_name == best)
    reasons = []
    if best_method.estimated_token_cost == 0:
        reasons.append("zero cost")
    reasons.append(f"{best_method.extraction_time_ms:.1f}ms extraction time")
    reasons.append(f"{best_method.confidence:.0%} confidence")
    reasons.append(f"{best_method.fields_extracted}/{best_method.total_fields} fields extracted")

    if agreement_rate == 100:
        reasons.append("100% field agreement across methods")

    reason = f"Recommended for this document type: {', '.join(reasons)}."

    return best, reason


# ============================================================================
# Test
# ============================================================================

if __name__ == "__main__":
    import json

    fixture_dir = Path(__file__).parent.parent / "fixtures" / "financial_docs"
    if not fixture_dir.exists():
        print("Run financial_docs_generator.py first.")
        exit(1)

    test_docs = [
        "repair_estimate_s1_normal.pdf",
        "medical_bill_s2_whitfield.pdf",
        "demand_letter_s1_reyes.pdf",
        "invoice_product_testing_s2.pdf",
    ]

    print("=" * 70)
    print("  MULTI-MODEL BENCHMARKING — TEST")
    print("=" * 70)

    for doc_name in test_docs:
        doc_path = fixture_dir / doc_name
        if not doc_path.exists():
            print(f"\n  SKIP: {doc_name}")
            continue

        result = benchmark_document(str(doc_path), doc_name)

        print(f"\n  📄 {doc_name}")
        print(f"  {'─' * 60}")

        # Method comparison table
        print(f"  {'Method':<25} {'Fields':>6} {'Time':>8} {'Cost':>10} {'Conf':>6}")
        print(f"  {'─' * 25} {'─' * 6} {'─' * 8} {'─' * 10} {'─' * 6}")
        for m in result.methods:
            cost_str = f"${m.estimated_token_cost:.6f}" if m.estimated_token_cost > 0 else "$0"
            conf_str = f"{m.confidence:.0%}" if m.confidence > 0 else "stub"
            print(f"  {m.method_name:<25} {m.fields_extracted:>6} {m.extraction_time_ms:>6.1f}ms {cost_str:>10} {conf_str:>6}")
            if m.notes:
                for note in m.notes[:2]:
                    print(f"    → {note}")

        # Field agreement
        print(f"\n  Field Agreement: {result.agreement_rate:.0f}%")
        for fc in result.field_comparisons:
            icon = "✅" if fc.agreement else "⚠️"
            vals = {k: v for k, v in fc.values.items() if v is not None}
            if vals:
                val_str = " | ".join(f"{k}: {v}" for k, v in vals.items())
                print(f"    {icon} {fc.field_name}: {val_str}")

        # Recommendation
        print(f"\n  ★ Recommendation: {result.recommendation}")
        print(f"    {result.recommendation_reason}")

    print(f"\n{'=' * 70}")
