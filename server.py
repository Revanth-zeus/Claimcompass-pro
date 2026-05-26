"""
ClaimCompass — FastAPI Server (Day 5/6 + Pro modules wired Day 10).

Endpoints:
  GET  /                    → serves the landing page
  GET  /app                 → serves the frontend dashboard
  POST /api/parse-acord     → upload ACORD PDF, returns claim record + checklist + state + Pro modules
  POST /api/upload-document → upload follow-up doc, returns classification + updated checklist + state + evidence chain + Pro modules
  GET  /api/state           → current claim state (in-memory session)
  POST /api/reset           → reset to fresh state

  POST /api/v1/claims/ingest → multi-format intake (ACORD JSON / generic JSON / raw text)
  POST /api/benchmark        → upload a financial doc, returns multi-model benchmarking comparison

In-memory session: one claim at a time (demo scope). No database.

Pro modules wired into _build_full_response():
  - deviation_detector       (per most-recent financial document)
  - evidence_gap_forecaster  (per missing/overdue checklist items)
  - similar_claims_engine    (per current claim profile)
Pro modules with dedicated endpoints:
  - multi_format_intake      (POST /api/v1/claims/ingest)
  - model_benchmarking       (POST /api/benchmark)
"""

from __future__ import annotations

import json
import shutil
import tempfile
from datetime import date, datetime
from pathlib import Path
from typing import Optional, Any

from fastapi import FastAPI, File, Form, UploadFile, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from app.acord_parser import parse_acord
from app.checklist import EvidenceChecklist, EvidenceStatus, generate_checklist
from app.classifier import classify_document, apply_document_to_checklist, ClassificationResult
from app.evidence_chain import EvidenceChain, EvidenceChainEntry, ChecklistChange
from app.state_classifier import classify_state, build_state_transition, ClaimState
from app.schemas import ClaimRecord, LiabilityType

# --------------------------------------------------------------------------
# Pro modules
# --------------------------------------------------------------------------
from app.deviation_detector import analyze_deviation
from app.evidence_gap_forecaster import forecast_evidence_gaps
from app.similar_claims_engine import find_similar_claims
from app.multi_format_intake import process_intake
from app.model_benchmarking import benchmark_document


app = FastAPI(title="ClaimCompass", version="0.2.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


# --------------------------------------------------------------------------
# In-memory session state (one claim at a time for demo)
# --------------------------------------------------------------------------
class Session:
    record: Optional[ClaimRecord] = None
    checklist: Optional[EvidenceChecklist] = None
    chain: EvidenceChain = EvidenceChain()
    as_of_date: date = date.today()
    # Latest deviation analysis (most recently uploaded financial doc)
    latest_deviation: Optional[dict] = None
    # All deviations seen this session (most recent last)
    deviation_history: list[dict] = []


session = Session()


# --------------------------------------------------------------------------
# Serializers
# --------------------------------------------------------------------------

def _record_to_dict(r: ClaimRecord) -> dict:
    return {
        "claim_fingerprint": r.claim_fingerprint,
        "form_completion_date": str(r.form_completion_date) if r.form_completion_date else None,
        "date_of_loss": str(r.date_of_loss) if r.date_of_loss else None,
        "time_of_loss": str(r.time_of_loss) if r.time_of_loss else None,
        "policy_number": r.policy_number,
        "carrier_name": r.carrier_name,
        "carrier_naic_code": r.carrier_naic_code,
        "insured_location_code": r.insured_location_code,
        "liability_type": r.liability_type.value,
        "premises_role": r.premises_role.value,
        "premises_type": r.premises_type,
        "products_role": r.products_role.value,
        "product_description": r.product_description,
        "insured_name": r.insured_name,
        "property_owner_name": r.property_owner_name,
        "product_manufacturer_name": r.product_manufacturer_name,
        "loss_location_city": r.loss_location_city,
        "loss_location_state": r.loss_location_state,
        "loss_location_description": r.loss_location_description,
        "loss_description": r.loss_description,
        "authority_name": r.authority_contacted.authority_name,
        "report_number": r.authority_contacted.report_number,
        "injured_party": {
            "full_name": r.injured_party.full_name,
            "age": r.injured_party.age,
            "occupation": r.injured_party.occupation,
            "injury_description": r.injured_party.injury_description,
            "treatment_location": r.injured_party.treatment_location,
        },
        "property_damage": {
            "description": r.property_damage.description,
            "estimated_amount": r.property_damage.estimated_amount,
        },
        "witness_count": r.witness_count,
        "extraction_path": r.extraction_path.value,
        "populated_fields": r.populated_field_count(),
    }


def _checklist_to_dict(cl: EvidenceChecklist) -> list[dict]:
    return [
        {
            "id": item.id,
            "label": item.label,
            "category": item.category.value,
            "priority": item.priority.value,
            "expectedByDay": item.expected_by_day,
            "status": item.status.value,
            "reason": item.status_reason,
        }
        for item in cl.items
    ]


def _state_to_dict(sc) -> dict:
    return {
        "state": sc.state.value,
        "rule": sc.rule_result.rule_name,
        "reason": sc.rule_result.reason,
        "conditions": [
            {"condition": c, "satisfied": s}
            for c, s in zip(sc.rule_result.conditions, sc.rule_result.satisfied)
        ],
        "nextActions": sc.next_actions,
        "trajectorySignals": sc.trajectory_signals,
        "elapsedDays": sc.elapsed_days,
    }


def _chain_to_dict(chain: EvidenceChain) -> list[dict]:
    entries = []
    for e in chain.entries:
        entry = {
            "document": e.trigger_document,
            "docType": e.trigger_doc_type,
            "confidence": e.trigger_confidence,
            "timestamp": e.timestamp.strftime("%Y-%m-%d %H:%M"),
            "checklistChanges": [
                {"itemId": c.item_id, "label": c.item_label, "oldStatus": c.old_status, "newStatus": c.new_status}
                for c in e.checklist_changes
            ],
            "stateChange": None,
        }
        if e.state_transition:
            entry["stateChange"] = {
                "oldState": e.state_transition.old_state,
                "newState": e.state_transition.new_state,
                "rule": e.state_transition.rule_name,
                "reason": e.state_transition.reason,
            }
        entries.append(entry)
    return entries


# --------------------------------------------------------------------------
# Claim profile builder — shared input format for the Pro modules
# (evidence gap forecaster + similar claims engine + deviation detector)
# --------------------------------------------------------------------------

# Map injury description keywords → canonical injury_type used by Pro modules
_INJURY_KEYWORDS: list[tuple[str, str]] = [
    ("amputation",      "amputation"),
    ("spinal",          "spinal"),
    ("paralysis",       "spinal"),
    ("brain",           "concussion_tbi"),
    ("concussion",      "concussion_tbi"),
    ("tbi",             "concussion_tbi"),
    ("burn",            "burn"),
    ("fracture",        "fracture"),
    ("broken",          "fracture"),
    ("dislocation",     "dislocation"),
    ("laceration",      "laceration"),
    ("cut",             "laceration"),
    ("internal",        "internal_organ"),
    ("organ",           "internal_organ"),
    ("contusion",       "contusion"),
    ("bruis",           "contusion"),
    ("sprain",          "sprain_strain"),
    ("strain",          "sprain_strain"),
    ("soft tissue",     "soft_tissue"),
]


def _infer_injury_type(injury_description: Optional[str]) -> str:
    if not injury_description:
        return "soft_tissue"
    desc = injury_description.lower()
    for kw, canonical in _INJURY_KEYWORDS:
        if kw in desc:
            return canonical
    return "soft_tissue"


def _infer_severity(injury_type: str, injury_description: Optional[str]) -> str:
    """Rough severity bucket from injury type + description keywords.
    Catastrophic / severe / moderate / minor — matches resolved_claims dataset.
    """
    desc = (injury_description or "").lower()

    catastrophic_kw = ["catastrophic", "permanent", "paralysis", "death", "fatal", "amputat"]
    if any(k in desc for k in catastrophic_kw) or injury_type in ("amputation", "spinal"):
        return "catastrophic"

    severe_kw = ["surgery", "icu", "burn unit", "admitted", "graft", "third degree", "3rd degree"]
    if any(k in desc for k in severe_kw) or injury_type in ("burn", "concussion_tbi", "internal_organ"):
        return "severe"

    moderate_kw = ["fracture", "broken", "dislocation", "stitches", "er", "emergency"]
    if any(k in desc for k in moderate_kw) or injury_type in ("fracture", "dislocation", "laceration"):
        return "moderate"

    return "minor"


def _has_attorney_letter(checklist: Optional[EvidenceChecklist]) -> bool:
    if not checklist:
        return False
    for item in checklist.items:
        if item.id == "attorney_letter" and item.status == EvidenceStatus.PRESENT:
            return True
    return False


def _checklist_completeness(checklist: Optional[EvidenceChecklist]) -> float:
    if not checklist or not checklist.items:
        return 0.0
    applicable = [i for i in checklist.items if i.status != EvidenceStatus.NOT_APPLICABLE]
    if not applicable:
        return 0.0
    present = sum(1 for i in applicable if i.status == EvidenceStatus.PRESENT)
    return round(present / len(applicable), 2)


def _build_claim_profile(record: ClaimRecord, checklist: Optional[EvidenceChecklist]) -> dict:
    """Build the canonical claim profile dict consumed by the Pro modules.

    Shape matches what evidence_gap_forecaster, similar_claims_engine, and
    deviation_detector all expect.
    """
    injury_desc = record.injured_party.injury_description
    injury_type = _infer_injury_type(injury_desc)
    severity = _infer_severity(injury_type, injury_desc)

    # liability_type — schemas LiabilityType enum to plain string
    if record.liability_type == LiabilityType.PRODUCTS:
        lt = "products"
    elif record.liability_type == LiabilityType.BOTH:
        lt = "both"
    else:
        lt = "premises"

    # CPSC recall flag — derived if we've already populated trust anchors,
    # otherwise default False. Set later via _enrich_profile_with_regulatory.
    return {
        "severity": severity,
        "injury_type": injury_type,
        "liability_type": lt,
        "represented": _has_attorney_letter(checklist),
        "jurisdiction": record.loss_location_state or "TX",
        "witness_count": record.witness_count or 0,
        "claimant_age": record.injured_party.age or 45,
        "osha_violations": False,        # not derived from ACORD; off by default
        "product_recalled": False,        # filled in by trust-anchor enrichment
        "fda_alert": False,               # not derived from ACORD; off by default
        "checklist_completeness": _checklist_completeness(checklist),
        # Optional hints for deviation detector subtype routing
        "claim_subtype": None,
        "repair_subtype": None,
    }


# --------------------------------------------------------------------------
# Full response builder — wires Trust Anchors + 3 inline Pro modules
# --------------------------------------------------------------------------

def _build_full_response() -> dict:
    if not session.record:
        return {"error": "No claim loaded. Upload an ACORD form first."}
    sc = classify_state(session.record, session.checklist)

    # ------------------------------------------------------------------
    # Trust Anchors
    # ------------------------------------------------------------------
    from app.trust_anchors import validate_naic, get_tx_doi, lookup_cpsc_recalls
    naic_result = validate_naic(session.record.carrier_naic_code)
    tx_doi = get_tx_doi()
    tx_doi_result = tx_doi.lookup(
        carrier_name=session.record.carrier_name,
        naic_code=session.record.carrier_naic_code,
    )

    trust_anchors = {
        "naicValidation": naic_result.to_dict(),
        "txDOI": tx_doi_result.to_dict(),
    }

    # Build the claim profile NOW so we can enrich with CPSC results below
    profile = _build_claim_profile(session.record, session.checklist)

    # CPSC only for products liability claims
    if session.record.liability_type in (LiabilityType.PRODUCTS, LiabilityType.BOTH):
        cpsc_result = lookup_cpsc_recalls(session.record.product_description)
        trust_anchors["cpsc"] = cpsc_result.to_dict()

        # Auto-resolve the recall_history checklist item
        if session.checklist:
            for item in session.checklist.items:
                if item.id == "recall_history" and item.status != EvidenceStatus.PRESENT:
                    item.status = EvidenceStatus.PRESENT
                    if cpsc_result.found:
                        item.status_reason = (
                            f"CPSC recall search completed — {cpsc_result.recall_count} "
                            f"recall(s) found for '{cpsc_result.product_query}'. "
                            f"Source: {cpsc_result.source}"
                        )
                    else:
                        item.status_reason = (
                            f"CPSC recall search completed — no recalls found for "
                            f"'{cpsc_result.product_query}'. "
                            f"Source: {cpsc_result.source}"
                        )

        # Enrich the profile so similar-claims search treats recalls as a feature
        if cpsc_result.found and cpsc_result.recall_count > 0:
            profile["product_recalled"] = True

    # ------------------------------------------------------------------
    # Pro modules — inline analyses
    # ------------------------------------------------------------------
    elapsed_days = sc.elapsed_days if sc.elapsed_days is not None else 0

    # 1) Evidence Gap Forecast — operates on missing/not-yet-due checklist items
    checklist_items_for_forecast = [
        {
            "id": item.id,
            "name": item.label,
            "status": item.status.value,
            "expected_by_day": item.expected_by_day,
        }
        for item in session.checklist.items
    ] if session.checklist else []

    try:
        forecast = forecast_evidence_gaps(
            checklist_items=checklist_items_for_forecast,
            claim_profile=profile,
            elapsed_days=elapsed_days,
        ).to_dict()
    except Exception as e:
        forecast = {"error": f"Forecast failed: {type(e).__name__}: {e}"}

    # 2) Similar Claims — KNN over 250 synthetic resolved claims
    try:
        similar = find_similar_claims(profile).to_dict()
    except Exception as e:
        similar = {"error": f"Similar claims lookup failed: {type(e).__name__}: {e}"}

    # 3) Deviation Alerts — most recent financial doc + full history
    deviations = {
        "latest": session.latest_deviation,
        "history": session.deviation_history,
        "count": len(session.deviation_history),
    }

    return {
        "record": _record_to_dict(session.record),
        "checklist": _checklist_to_dict(session.checklist),
        "state": _state_to_dict(sc),
        "evidenceChain": _chain_to_dict(session.chain),
        "trustAnchors": trust_anchors,
        "claimProfile": profile,
        "evidenceGapForecast": forecast,
        "similarClaims": similar,
        "deviations": deviations,
    }


# --------------------------------------------------------------------------
# Deviation analysis on uploaded documents (called from upload endpoint)
# --------------------------------------------------------------------------

def _maybe_run_deviation(file_path: Path, doc_name: str, classification: ClassificationResult) -> None:
    """If the uploaded document looks financial, run the deviation detector
    and stash the result on the session for inclusion in the next response.
    """
    if not session.record:
        return

    # Doc types from app.classifier that are financial in nature
    financial_doc_types = {
        "repair_estimate", "medical_bills", "medical_bill",
        "settlement_demand", "demand_letter", "invoice",
    }
    dt_value = classification.doc_type.value if hasattr(classification.doc_type, "value") else str(classification.doc_type)

    # Try by classifier type; if unknown, let the deviation detector's own
    # keyword classifier figure it out from text.
    is_financial_by_type = dt_value in financial_doc_types

    # Pull text from the file (best-effort: PDF via pypdf, else read as text)
    text = ""
    try:
        if file_path.suffix.lower() == ".pdf":
            from pypdf import PdfReader
            reader = PdfReader(str(file_path))
            for page in reader.pages:
                text += page.extract_text() or ""
        else:
            text = file_path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return

    if not text.strip():
        return

    # If not pre-classified as financial, peek for dollar signs before running
    if not is_financial_by_type and "$" not in text:
        return

    profile = _build_claim_profile(session.record, session.checklist)
    claim_ref = session.record.policy_number or session.record.claim_fingerprint or ""

    try:
        result = analyze_deviation(
            text=text,
            doc_type_hint=dt_value,
            claim_profile=profile,
            doc_name=doc_name,
            claim_ref=claim_ref,
        )
    except Exception:
        return

    # Only stash if we actually got a financial classification + an amount
    if result.financial_doc_type == "unknown" and not result.actual_amount:
        return

    entry = result.to_dict()
    entry["documentName"] = doc_name
    entry["timestamp"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    session.latest_deviation = entry
    session.deviation_history.append(entry)


# --------------------------------------------------------------------------
# Endpoints — existing
# --------------------------------------------------------------------------

@app.post("/api/parse-acord")
async def parse_acord_endpoint(file: UploadFile = File(...)):
    """Upload an ACORD Form 3 PDF. Resets the session."""
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        shutil.copyfileobj(file.file, tmp)
        tmp_path = Path(tmp.name)

    try:
        record = parse_acord(tmp_path)
        checklist = generate_checklist(record, as_of_date=session.as_of_date)
        chain = EvidenceChain(claim_fingerprint=record.claim_fingerprint)

        # Initial state classification
        sc = classify_state(record, checklist)
        transition = build_state_transition(None, sc)

        initial_entry = EvidenceChainEntry(
            timestamp=datetime.now(),
            trigger_document=file.filename or "acord_upload.pdf",
            trigger_doc_type="acord_form_3",
            trigger_confidence="high",
            state_transition=transition,
        )
        chain.add_entry(initial_entry)

        # Store in session (resets Pro-module state too)
        session.record = record
        session.checklist = checklist
        session.chain = chain
        session.latest_deviation = None
        session.deviation_history = []

        return JSONResponse(_build_full_response())
    finally:
        tmp_path.unlink(missing_ok=True)


@app.post("/api/upload-document")
async def upload_document_endpoint(
    file: UploadFile = File(None),
    doc_type: str = Form(None),
    doc_name: str = Form(None),
):
    """Upload a follow-up document or simulate one by doc_type."""
    if not session.record:
        return JSONResponse({"error": "No claim loaded."}, status_code=400)

    filename = doc_name or (file.filename if file else f"{doc_type}_{datetime.now().strftime('%H%M%S')}")

    # Path to retain after classification for deviation analysis
    persistent_path: Optional[Path] = None

    if file:
        # Preserve the original file extension so the classifier handles
        # .txt, .pdf, etc. correctly instead of forcing everything to .pdf
        orig_name = file.filename or "upload"
        suffix = Path(orig_name).suffix or ".pdf"
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            shutil.copyfileobj(file.file, tmp)
            tmp_path = Path(tmp.name)
        # Rename to preserve original filename for classifier's filename-matching
        named_path = tmp_path.parent / orig_name
        try:
            tmp_path.rename(named_path)
        except (OSError, FileExistsError):
            named_path = tmp_path  # fallback if rename fails
        try:
            classification = classify_document(named_path)
            # Run deviation detection before we delete the file
            _maybe_run_deviation(named_path, filename, classification)
        finally:
            named_path.unlink(missing_ok=True)
            tmp_path.unlink(missing_ok=True)
    elif doc_type:
        # Simulate: create a ClassificationResult directly
        from app.classifier import DocType, ClassificationPath, DOC_TO_CHECKLIST
        try:
            dt = DocType(doc_type)
        except ValueError:
            return JSONResponse({"error": f"Unknown doc_type: {doc_type}"}, status_code=400)
        classification = ClassificationResult(
            doc_type=dt,
            confidence="high",
            classification_path=ClassificationPath.KEYWORD_HEURISTIC,
        )
    else:
        return JSONResponse({"error": "Provide either a file or doc_type."}, status_code=400)

    # Apply to checklist
    old_state = session.chain.current_state
    changes = apply_document_to_checklist(session.checklist, classification, filename)

    # Re-classify state
    sc = classify_state(session.record, session.checklist)
    transition = build_state_transition(old_state, sc)

    # Log to evidence chain
    entry = EvidenceChainEntry(
        timestamp=datetime.now(),
        trigger_document=filename,
        trigger_doc_type=classification.doc_type.value,
        trigger_confidence=classification.confidence,
        checklist_changes=changes,
        state_transition=transition,
    )
    session.chain.add_entry(entry)

    return JSONResponse(_build_full_response())


@app.get("/api/state")
async def get_state():
    return JSONResponse(_build_full_response())


@app.post("/api/reset")
async def reset():
    session.record = None
    session.checklist = None
    session.chain = EvidenceChain()
    session.latest_deviation = None
    session.deviation_history = []
    return JSONResponse({"status": "reset"})


# --------------------------------------------------------------------------
# Endpoints — Pro (Day 8-10)
# --------------------------------------------------------------------------

@app.post("/api/v1/claims/ingest")
async def ingest_endpoint(request: Request):
    """Multi-format claim intake.

    Accepts ACORD JSON, generic JSON, or raw text. Format is auto-detected
    unless the request body includes an explicit "format" key.

    Body shape variants:
      - {"format": "acord_3", "data": {...26 ACORD fields...}}
      - {"format": "generic", "data": {...flexible field names...}}
      - {"format": "raw_text", "data": "Re: Patricia Reyes v. Maplewood..."}
      - {...claim fields...}   (auto-detected)
      - "Re: Patricia Reyes v. Maplewood..."  (raw text body)
    """
    # Accept either JSON or raw text bodies
    content_type = (request.headers.get("content-type") or "").lower()
    if "application/json" in content_type:
        try:
            payload: Any = await request.json()
        except json.JSONDecodeError as e:
            return JSONResponse(
                {"success": False, "errors": [f"Invalid JSON: {e}"]},
                status_code=400,
            )
    else:
        # Treat as raw text
        raw = await request.body()
        try:
            payload = raw.decode("utf-8")
        except UnicodeDecodeError:
            return JSONResponse(
                {"success": False, "errors": ["Body could not be decoded as UTF-8"]},
                status_code=400,
            )

    try:
        result = process_intake(payload)
    except Exception as e:
        return JSONResponse(
            {"success": False, "errors": [f"Intake failed: {type(e).__name__}: {e}"]},
            status_code=500,
        )

    body = result.to_dict()
    status = 200 if result.success else 400
    return JSONResponse(body, status_code=status)


@app.post("/api/benchmark")
async def benchmark_endpoint(file: UploadFile = File(...)):
    """Run all extraction methods on an uploaded financial document and
    return a side-by-side comparison + recommendation.
    """
    if not file or not file.filename:
        return JSONResponse({"error": "No file provided."}, status_code=400)

    orig_name = file.filename
    suffix = Path(orig_name).suffix or ".pdf"

    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        shutil.copyfileobj(file.file, tmp)
        tmp_path = Path(tmp.name)

    try:
        result = benchmark_document(str(tmp_path), doc_name=orig_name)
    except Exception as e:
        tmp_path.unlink(missing_ok=True)
        return JSONResponse(
            {"error": f"Benchmark failed: {type(e).__name__}: {e}"},
            status_code=500,
        )
    finally:
        tmp_path.unlink(missing_ok=True)

    return JSONResponse(result.to_dict())


# --------------------------------------------------------------------------
# Serve frontend + landing page + static files
# --------------------------------------------------------------------------

from fastapi.staticfiles import StaticFiles

# Mount static directory for video background
_static_dir = Path(__file__).parent / "static"
if _static_dir.exists():
    app.mount("/static", StaticFiles(directory=str(_static_dir)), name="static")


@app.get("/", response_class=HTMLResponse)
async def serve_landing():
    landing_path = Path(__file__).parent / "landing.html"
    if landing_path.exists():
        return HTMLResponse(landing_path.read_text(encoding="utf-8"))
    # Fall back to frontend if no landing page
    return await serve_frontend()


@app.get("/app", response_class=HTMLResponse)
async def serve_frontend():
    frontend_path = Path(__file__).parent / "frontend.html"
    if frontend_path.exists():
        return HTMLResponse(frontend_path.read_text(encoding="utf-8"))
    return HTMLResponse("<h1>ClaimCompass</h1><p>frontend.html not found.</p>")