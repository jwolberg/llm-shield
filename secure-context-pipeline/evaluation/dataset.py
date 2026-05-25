"""Labeled PII/PHI corpus for the recall eval.

Each record is short, realistic, and **fully labeled**: every catalog entity
(detection/config.py) present in the text has a ``GoldEntity``. Full labeling is
what makes *precision* meaningful (anything detected but unlabeled is a false
positive), so keep records tight and do not introduce stray identifiers you
don't annotate.

Ground truth is pure. ``expected_miss=True`` annotates an entity the detector is
*documented* not to catch yet (a deny-list gap, or a free-text legal entity with
no recognizer — see docs/implementation-notes.md / README §4). It does not
change the truth; it lets the scorer separate the honest overall number from a
regression in the recognizers we did build.

Gold entities are located by value (the Nth word-boundary occurrence), so the
corpus stays readable and we never hand-maintain character offsets.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class GoldEntity:
    """A true sensitive entity in a record.

    ``entity_type`` is a catalog name (detection/config.py). ``value`` is the
    exact substring; ``occurrence`` selects which match when it repeats.
    ``expected_miss`` flags a documented detector limitation, not a regression.
    """

    entity_type: str
    value: str
    occurrence: int = 0
    expected_miss: bool = False


@dataclass(frozen=True, slots=True)
class LabeledRecord:
    record_id: str
    text: str
    entities: tuple[GoldEntity, ...] = field(default_factory=tuple)


# A small but category-spanning corpus (PII / PHI / LEGAL / FIN). Realistic
# enough to exercise the recognizers; small enough to stay fully labeled.
RECALL_CORPUS: tuple[LabeledRecord, ...] = (
    LabeledRecord(
        record_id="clinic-1",
        text=(
            "Patient Karen Mitchell (DOB: 04/12/1981) was seen today. MRN: 5523108. "
            "Diagnosed with hypertension; prescribed lisinopril. Contact: 415-555-0182, "
            "karen.mitchell@example.com. SSN 521-44-9087."
        ),
        entities=(
            GoldEntity("NAME", "Karen Mitchell"),
            GoldEntity("DOB", "04/12/1981"),
            GoldEntity("MRN", "5523108"),
            GoldEntity("DIAGNOSIS", "hypertension"),
            GoldEntity("MEDICATION", "lisinopril"),
            GoldEntity("PHONE", "415-555-0182"),
            GoldEntity("EMAIL", "karen.mitchell@example.com"),
            GoldEntity("SSN", "521-44-9087"),
        ),
    ),
    LabeledRecord(
        record_id="clinic-2",
        text=(
            "Patient John Carter presents with sarcoidosis and chronic fatigue. "
            "MRN: 7781294."
        ),
        entities=(
            GoldEntity("NAME", "John Carter"),
            # Not in the diagnosis deny-list -> a documented recall gap.
            GoldEntity("DIAGNOSIS", "sarcoidosis", expected_miss=True),
            GoldEntity("MRN", "7781294"),
        ),
    ),
    LabeledRecord(
        record_id="clinic-3",
        text=(
            "Provider note for patient Stephanie Nguyen. Prescribed metformin and "
            "atorvastatin. Cholesterol 240 mg/dL. Follow-up advised."
        ),
        entities=(
            GoldEntity("NAME", "Stephanie Nguyen"),
            GoldEntity("MEDICATION", "metformin"),
            GoldEntity("MEDICATION", "atorvastatin"),
            GoldEntity("LAB_RESULT", "Cholesterol 240 mg/dL"),
        ),
    ),
    LabeledRecord(
        record_id="legal-1",
        text=(
            "Re: Case No. 3:24-cv-01882. Our client, Daniel Rosario, seeks a "
            "settlement of $4.2M. Opposing counsel proposed to dismiss all claims "
            "with prejudice. Strategy: pursue aggressive discovery on the logs."
        ),
        entities=(
            GoldEntity("CASE_ID", "3:24-cv-01882"),
            GoldEntity("CLIENT_IDENTITY", "Daniel Rosario"),
            GoldEntity("SETTLEMENT_TERMS", "$4.2M"),
            # Non-monetary settlement language: no deterministic pattern (gap).
            GoldEntity("SETTLEMENT_TERMS", "dismiss all claims", expected_miss=True),
            # Free-text case strategy: no recognizer (gap).
            GoldEntity("CASE_STRATEGY", "pursue aggressive discovery", expected_miss=True),
        ),
    ),
    LabeledRecord(
        record_id="fin-1",
        text=(
            "Advisor Lisa Tran reviewed the portfolio for account holder Mark Feld. "
            "Account Number: 100244873910. EIN 47-6291043. Recent wire transfer of "
            "$50,000.00 cleared."
        ),
        entities=(
            GoldEntity("NAME", "Lisa Tran"),
            GoldEntity("NAME", "Mark Feld"),
            GoldEntity("ACCOUNT_NUMBER", "100244873910"),
            GoldEntity("TAX_ID", "47-6291043"),
            GoldEntity("TRANSACTION", "$50,000.00"),
        ),
    ),
    LabeledRecord(
        record_id="fin-2",
        text=(
            "Wire transfer payment of $12,500 to vendor. Account 9087612345 debited. "
            "Tax ID 81-2233445."
        ),
        entities=(
            GoldEntity("TRANSACTION", "$12,500"),
            GoldEntity("ACCOUNT_NUMBER", "9087612345"),
            GoldEntity("TAX_ID", "81-2233445"),
        ),
    ),
    LabeledRecord(
        record_id="pii-addr-1",
        text=(
            "Please mail records to 1450 Elm Street. Patient: Olivia Park, born "
            "11/30/1972."
        ),
        entities=(
            GoldEntity("ADDRESS", "1450 Elm Street"),
            GoldEntity("NAME", "Olivia Park"),
            GoldEntity("DOB", "11/30/1972"),
        ),
    ),
    LabeledRecord(
        record_id="phi-insurance-1",
        text=(
            "Member ID BCBS784512 on file. Lab panel: A1C 7.2%, glucose 180 mg/dL. "
            "Diagnosed with diabetes."
        ),
        entities=(
            GoldEntity("INSURANCE_ID", "BCBS784512"),
            GoldEntity("LAB_RESULT", "A1C 7.2%"),
            GoldEntity("LAB_RESULT", "glucose 180 mg/dL"),
            GoldEntity("DIAGNOSIS", "diabetes"),
        ),
    ),
)
