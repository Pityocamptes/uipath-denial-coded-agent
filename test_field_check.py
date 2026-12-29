"""Prove the dropped-word check works: planted drops are caught, and good field names aren't flagged.

    python test_field_check.py

Uses no model. The good field names are the saved answers in low_code that kept every word in
field_words.csv. Exits with 1 if anything is missed or wrongly flagged.
"""
import csv
import sys
from pathlib import Path

import main
from field_check import WHOSE, dropped_words

LOW_CODE = Path(__file__).resolve().parent / "low_code"
# One way a payer might write each word. The ones added at the end are shorthand or another name for the word.
PLANTED = [(word, word) for word in WHOSE] + [("patient", "Pt"), ("insured", "subscr"), ("insured", "Subscriber"),
                                              ("service facility", "Svc location"), ("service facility", "Facility")]
# Real answers that dropped a word. The first four are from the local model and the rest are from Groq.
REAL = [("Rendering prov ID invalid/missing", "provider ID", ["rendering"]),
        ("Taxonomy cd reqd for billing prov", "provider taxonomy code", ["billing"]),
        ("Address incomplete for pay-to prov", "payee address", ["pay-to"]),
        ("Rendering prov specialty code not on file", "provider specialty code", ["rendering"]),
        ("License # reqd for supervising prov", "license number", ["supervising"]),
        ("Signature missing for insured", "signature", ["insured"]),
        ("Tax ID does not match billing provider", "tax id", ["billing"]),
        ("ZIP code reqd for svc location", "zip code", ["service facility"])]


def read(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def kept(field: str, words: str) -> bool:
    """True if the field has every word the answer key asks for."""
    found = set("".join(c if c.isalnum() else " " for c in field.lower()).split())
    return all(found & set(group.split("|")) for group in words.split())


def note_problems(remark: str, field: str, decided_by: str = "model") -> list[str]:
    """What the agent's last step tells the reviewer about this line."""
    line = main.ClaimLine(file="TEST.pdf", line="1", code="00731", description="Anesthesia, upper GI endoscopy",
                          billed="100.00", reason_codes="CO-16", dos="09/18/2026", claim_number="12345678901",
                          patient_name="Test Patient", member_id="ZX00000000", provider="Test Clinic", remark=remark)
    state = main.State(**line.model_dump(), action="correct_and_resubmit", decided_by=decided_by, reason=f"Fix: {field}")
    result = main.note(state)
    assert result["action"] == "correct_and_resubmit", "the check must never change the action"
    return [p for p in result["problems"] if p.startswith("The field may be missing")]


def run() -> int:
    failures = []
    for word, written in PLANTED:
        remark = f"{written} NPI missing"
        if dropped_words(remark, "NPI") != [word]:
            failures.append(f"planted drop not caught: {remark}")
        if dropped_words(remark, f"{written} NPI"):
            failures.append(f"flagged a field that kept its word: {remark}")
    print(f"{len(PLANTED)} planted drops")

    for remark, field, lost in REAL:
        if dropped_words(remark, field) != lost:
            failures.append(f"real drop not caught: {remark} -> {field}")
        if len(note_problems(remark, field)) != 1:
            failures.append(f"the agent didn't warn the reviewer: {remark} -> {field}")
    print(f"{len(REAL)} real drops")

    words = {r["remark"]: r["words"] for r in read(LOW_CODE / "field_words.csv")}
    good = {(r["remark"], r["field"]) for path in LOW_CODE.glob("answers_*.csv") for r in read(path)
            if r["action"] == r["expected"] == "correct_and_resubmit" and kept(r["field"], words[r["remark"]])}
    if not good:
        failures.append("no saved answers to check for false alarms")
    for remark, field in sorted(good):
        if dropped_words(remark, field) or note_problems(remark, field):
            failures.append(f"false alarm: {remark} -> {field}")
    print(f"{len(good)} different good field names from the saved runs")

    if note_problems(*REAL[0][:2], decided_by="person"):
        failures.append("warned about a line that a person decided")
    print("\n".join(["FAIL"] + failures) if failures else "PASS")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(run())
