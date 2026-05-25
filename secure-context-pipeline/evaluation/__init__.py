"""Offline evaluation harnesses for the Secure Context Pipeline.

These are *evals*, not request-path code: they quantify detector quality on a
labeled corpus instead of asserting a single happy path. The first one
(``recall``) closes the README "next step" of measuring the detection-recall
gap — the gap that bounds the "zero PII in transit" guarantee
(docs/review-findings.md: the pre-send guard only catches what the detector
surfaces).
"""
