"""Custom Presidio recognizers + built-in label mapping (P1-T2).

Presidio ships recognizers for generic PII (PERSON, EMAIL_ADDRESS, PHONE_NUMBER,
US_SSN, ...). The domain-specific entities in our catalog (PRD §7.2) — medical
record numbers, legal case ids, account/tax ids — have no built-in recognizer,
so we add small ``PatternRecognizer``s here. Each custom recognizer's
``supported_entity`` is set to *our* catalog name directly, so no remapping is
needed for them; built-in Presidio labels are mapped in ``detector.py``.

Scope (prototype): structured identifiers use regex + context words; DIAGNOSIS
and MEDICATION use a deny-list of common terms. Monetary entities
(SETTLEMENT_TERMS, TRANSACTION) and clinical values (LAB_RESULT) are detected by
amount/unit patterns gated on legal/financial/clinical context. Remaining
free-text gaps — CASE_STRATEGY and non-monetary SETTLEMENT_TERMS (e.g. "dismiss
all claims") — have no deterministic pattern and are documented in
docs/implementation-notes.md. Recall is a security control: an entity not
detected here is not obfuscated downstream (see docs/review-findings.md).
"""
from __future__ import annotations

import re

from presidio_analyzer import Pattern, PatternRecognizer

# Presidio built-in entity label -> our catalog entity_type (PRD §7.2).
# DATE_TIME is intentionally *not* mapped: spaCy tags relative refs ("today",
# "pending") as DATE_TIME, so mapping it to DOB redacts noise. A precise DOB
# pattern recognizer (below) handles explicit calendar dates instead.
BUILTIN_LABEL_MAP: dict[str, str] = {
    "PERSON": "NAME",
    "EMAIL_ADDRESS": "EMAIL",
    "PHONE_NUMBER": "PHONE",
    "US_SSN": "SSN",
    "US_ITIN": "TAX_ID",
}

# Explicit calendar-date formats treated as a date of birth (PRD §7.2). Base
# confidence is intentionally BELOW the default threshold so a bare date (e.g. a
# specimen-collection or report date on a lab record) is not classified as a DOB
# and mis-generalized to a nonsensical age. DOB context ("born", "dob", "date of
# birth") boosts it above threshold; without context the engine redacts it.
_DOB_MDY = r"\b(?:0?[1-9]|1[0-2])/(?:0?[1-9]|[12]\d|3[01])/(?:19|20)\d{2}\b"
_DOB_ISO = r"\b(?:19|20)\d{2}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])\b"
_DOB_LONG = (
    r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+"
    r"\d{1,2},?\s+(?:19|20)\d{2}\b"
)
_ACCT = r"\b(?:Acct|Account)\s*(?:No\.?|Number|#)?\s*[:#\-]?\s*\d{6,17}\b"
# MRN after the "MRN" label in any format incl. dashed/alphanumeric
# ("MRN: 4471902", "MRN-2026-04518").
_MRN = r"\bMRN[-:#\s]{0,4}[A-Z0-9][A-Z0-9-]{4,18}\b"
# Street address: "2842 N. Broadway St", "10 Downing Street".
_ADDRESS = (
    r"\b\d{1,6}\s+(?:[NSEW]\.?\s+)?[A-Z][A-Za-z]+(?:\s+[A-Z][A-Za-z]+)*\s+"
    r"(?:St|Street|Ave|Avenue|Blvd|Boulevard|Rd|Road|Dr|Drive|Ln|Lane|Way|Ct|Court|"
    r"Pl|Place|Hwy|Highway|Ter|Terrace)\.?\b"
)
# Names written "LAST, FIRST" (incl. all-caps), which spaCy NER misses. Matched
# case-sensitively (capitalized words both sides) so it doesn't fire on prose
# like "illness, likely".
_NAME_LASTFIRST = r"\b[A-Z][A-Za-z'’.-]+,[ \t]+[A-Z][A-Za-z'’.-]+(?:[ \t]+[A-Z][A-Za-z'’.-]+)?\b"
# Monetary amounts: "$4,200,000", "$4.2M", "$50,000.00", "$500". Used for both
# SETTLEMENT_TERMS (legal) and TRANSACTION (fin), routed by context words.
_MONEY = r"\$\s?\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?\s?(?:[Mm]illion|[Bb]illion|thousand|[KkMmBb])?\b"
# Clinical lab values. Unambiguous units (mg/dL, mmol/L, ...) on their own; named
# tests (A1C, WBC, glucose, ...) plus a number for the unitless/percent cases.
_LAB_UNIT = (
    r"\b\d{1,4}(?:\.\d+)?\s?(?:mg/dL|mg/dl|mmol/L|g/dL|U/L|mEq/L|ng/mL|IU/L|cells/(?:mcL|uL))\b"
)
_LAB_NAMED = (
    r"\b(?:A1C|HbA1c|WBC|RBC|LDL|HDL|glucose|cholesterol|triglycerides|creatinine|"
    r"hemoglobin|hematocrit|platelets?)\b\s*(?:of|:|=)?\s*\d{1,4}(?:\.\d+)?\s?%?"
)

# Built-in Presidio labels we ask the analyzer to return (others are ignored).
BUILTIN_ENTITIES: tuple[str, ...] = tuple(BUILTIN_LABEL_MAP)


def _recognizer(entity: str, patterns: list[Pattern], context: list[str]) -> PatternRecognizer:
    return PatternRecognizer(supported_entity=entity, patterns=patterns, context=context)


def build_custom_recognizers() -> list[PatternRecognizer]:
    """Recognizers for catalog entities Presidio does not cover out of the box."""
    return [
        # Date of birth: explicit calendar dates only (see patterns above).
        _recognizer(
            "DOB",
            [
                Pattern("dob_mdy", _DOB_MDY, 0.4),
                Pattern("dob_iso", _DOB_ISO, 0.4),
                Pattern("dob_long", _DOB_LONG, 0.4),
            ],
            ["birth", "dob", "born", "date of birth"],
        ),
        # Medical record number, any format after the "MRN" label.
        _recognizer(
            "MRN",
            [Pattern("mrn", _MRN, 0.8)],
            ["mrn", "medical record"],
        ),
        # Street address (PII). Names written "LAST, FIRST" (spaCy misses these).
        _recognizer(
            "ADDRESS",
            [Pattern("street", _ADDRESS, 0.6)],
            ["address", "street", "ave", "blvd"],
        ),
        PatternRecognizer(
            supported_entity="NAME",
            patterns=[Pattern("name_lastfirst", _NAME_LASTFIRST, 0.6)],
            context=["name", "patient", "provider", "client"],
            global_regex_flags=re.DOTALL | re.MULTILINE,  # case-sensitive
        ),
        # Federal/state legal case numbers: "1:23-cv-04567", "Case No. 2024-1234".
        _recognizer(
            "CASE_ID",
            [
                Pattern("case_federal", r"\b\d{1,2}:\d{2}-[a-z]{2,4}-\d{3,6}\b", 0.8),
                Pattern("case_no", r"\bCase\s*(?:No\.?|Number|#)\s*[:\-]?\s*[\w\-]+\b", 0.75),
            ],
            ["case", "docket", "matter"],
        ),
        # Bank account numbers (context-gated to avoid matching arbitrary digits).
        _recognizer(
            "ACCOUNT_NUMBER",
            [Pattern("acct", _ACCT, 0.8)],
            ["account", "acct", "routing"],
        ),
        # EIN / employer tax id: "12-3456789".
        _recognizer(
            "TAX_ID",
            [Pattern("ein", r"\b\d{2}-\d{7}\b", 0.6)],
            ["ein", "tax", "employer"],
        ),
        # Insurance policy / member id: alphanumeric, context-gated.
        _recognizer(
            "INSURANCE_ID",
            [Pattern("policy", r"\b[A-Z]{2,4}\d{6,12}\b", 0.5)],
            ["policy", "insurance", "member", "subscriber"],
        ),
        # Settlement amounts (LEGAL): a monetary amount in a settlement/legal
        # context. Non-monetary terms ("dismiss all claims") remain a free-text gap.
        _recognizer(
            "SETTLEMENT_TERMS",
            [Pattern("settlement_money", _MONEY, 0.5)],
            ["settlement", "settle", "damages", "award", "compensation", "payout", "judgment"],
        ),
        # Transaction amounts (FIN): a monetary amount in a financial context.
        _recognizer(
            "TRANSACTION",
            [Pattern("transaction_money", _MONEY, 0.5)],
            ["transaction", "deposit", "withdrawal", "transfer", "payment", "wire", "balance"],
        ),
        # Clinical lab results (PHI): a value with a clinical unit, or a named
        # test plus a value (high precision — won't fire on arbitrary numbers).
        _recognizer(
            "LAB_RESULT",
            [
                Pattern("lab_unit", _LAB_UNIT, 0.6),
                Pattern("lab_named", _LAB_NAMED, 0.6),
            ],
            ["lab", "result", "level", "panel", "value", "reference range"],
        ),
        # Common diagnoses (deny-list). Prototype scope; not exhaustive.
        PatternRecognizer(
            supported_entity="DIAGNOSIS",
            deny_list=[
                "diabetes", "hypertension", "asthma", "depression", "anxiety",
                "cancer", "leukemia", "lymphoma", "HIV", "hepatitis",
                "schizophrenia", "epilepsy", "COPD", "arthritis",
                "pneumonia", "influenza", "migraine", "obesity", "anemia",
                "stroke", "tuberculosis", "psoriasis", "lupus", "fibromyalgia",
                "osteoporosis", "GERD", "PTSD", "ADHD", "bipolar disorder",
            ],
            context=["diagnosed", "diagnosis", "condition", "presents with"],
        ),
        # Common medications (deny-list). Prototype scope; not exhaustive.
        PatternRecognizer(
            supported_entity="MEDICATION",
            deny_list=[
                "metformin", "lisinopril", "atorvastatin", "amoxicillin",
                "ibuprofen", "insulin", "prednisone", "albuterol",
                "omeprazole", "sertraline", "warfarin",
                "atenolol", "metoprolol", "amlodipine", "gabapentin", "losartan",
                "levothyroxine", "simvastatin", "tramadol", "fluoxetine",
                "citalopram", "naproxen", "hydrochlorothiazide", "oxycodone",
            ],
            context=["prescribed", "medication", "dose", "mg", "taking"],
        ),
    ]
