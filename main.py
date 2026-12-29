"""The denial agent as a UiPath coded agent. One run works one claim line.

    START -> rules --> note ---------> END     a rule settled it
               |  \
               |   --> model --> note -> END   a judgment call (CO-16, CO-197, CO-50)
               |         |
               ----------+--> person --> note  a fact is missing, so stop and wait for a person

The rules, the prompts and the note templates are imported from eob-denial-agent, so there is
only one copy of them. This file only decides what happens in what order.
"""
import os
import sys
from pathlib import Path
from typing import Literal

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from pydantic import BaseModel

AGENT = Path(os.environ.get("DENIAL_AGENT_FOLDER") or Path(__file__).resolve().parent.parent / "eob-denial-agent")
if not (AGENT / "work_line.py").exists():
    raise RuntimeError(f"Can't find the denial agent in {AGENT}. Set DENIAL_AGENT_FOLDER to its folder.")
sys.path.append(str(AGENT))
sys.path.append(str(Path(__file__).resolve().parent))  # for field_check, however UiPath loads this file

from field_check import field_warnings  # noqa: E402
from draft_notes import DRAFTED, heading, plan_note, problems_in  # noqa: E402
from run_lines import apply_rules, decide  # noqa: E402
from work_line import MODEL, LazyModel, clean  # noqa: E402

CHOICES = ["appeal", "correct_and_resubmit", "write_off"]


class ClaimLine(BaseModel):
    """What goes in. UiPath builds the input form from this."""
    file: str
    line: str
    code: str
    description: str
    billed: str
    reason_codes: str
    dos: str
    claim_number: str = ""
    patient_name: str = ""
    member_id: str = ""
    provider: str = ""
    auth_on_file: str = ""
    service_urgent: str = ""
    original_submit_date: str = ""
    payer_filing_limit_days: str = ""
    original_paid: str = ""
    modifier_billed: str = ""
    modifier_expected: str = ""
    records_available: str = ""
    remark: str = ""


class Result(BaseModel):
    """What comes out."""
    action: str = ""
    decided_by: str = ""
    reason: str = ""
    note_heading: str = ""
    note_body: str = ""
    problems: list[str] = []


class State(ClaimLine, Result):
    """What the steps pass along: the claim line plus whatever has been decided so far."""


def rules(state: State) -> dict:
    """Decide it in code if possible. An empty action means it's a judgment call."""
    answer = apply_rules(clean(state.model_dump(include=set(ClaimLine.model_fields))))
    return {**answer, "decided_by": "rule"} if answer else {}


def model(state: State) -> dict:
    """Ask the local model."""
    line = clean(state.model_dump(include=set(ClaimLine.model_fields)))
    answer, decided_by = decide(line, LazyModel(MODEL, 120))
    return {"action": answer["action"], "reason": answer.get("reason", ""), "decided_by": decided_by}


def person(state: State) -> dict:
    """Stop here until a person answers. The run is saved, so it can wait for days."""
    answer = interrupt({"question": f"{state.file} line {state.line}, {state.reason_codes}: what should we do?",
                        "why": state.reason, "billed": state.billed, "choices": CHOICES})
    choice = answer.get("action") if isinstance(answer, dict) else answer
    if choice not in CHOICES:
        raise ValueError(f"The answer has to be one of {CHOICES}, not {choice!r}")
    return {"action": choice, "decided_by": "person"}


def note(state: State) -> dict:
    """Write the note from a template, check it and the model's field name, and return the whole result.

    UiPath shows what the last step returns, so this returns everything and not just the note.
    """
    result = Result(action=state.action, decided_by=state.decided_by, reason=state.reason)
    if state.action in DRAFTED:
        line = state.model_dump(include=set(ClaimLine.model_fields))
        plan = plan_note(line, state.action)
        if plan is None:
            result.problems = ["No template for this note, so a person has to write it"]
        else:
            result.note_heading = heading(line, line, state.action)
            result.note_body = plan["body"]
            result.problems = problems_in(plan["body"], plan)
    if state.decided_by == "model" and state.reason.startswith("Fix: "):  # the model named a CO-16 field
        result.problems = result.problems + field_warnings(state.remark, state.reason.removeprefix("Fix: "))
    return result.model_dump()


def after_rules(state: State) -> Literal["model", "person", "note"]:
    if not state.action:
        return "model"
    return "person" if state.action == "human" else "note"


def after_model(state: State) -> Literal["person", "note"]:
    return "person" if state.action == "human" else "note"


builder = StateGraph(State, input_schema=ClaimLine, output_schema=Result)
builder.add_node("rules", rules)
builder.add_node("model", model)
builder.add_node("person", person)
builder.add_node("note", note)
builder.add_edge(START, "rules")
builder.add_conditional_edges("rules", after_rules)
builder.add_conditional_edges("model", after_model)
builder.add_edge("person", "note")
builder.add_edge("note", END)
graph = builder.compile()
