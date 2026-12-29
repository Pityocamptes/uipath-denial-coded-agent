"""Run all 130 test lines through the agent and compare them with the answer key.

    python test_agent.py

Uses the model answers saved in eob-denial-agent, so it doesn't need Ollama. Exits with 1 if any
action is wrong, fewer than 129 are correct, or a line that should wait for a person doesn't.
"""
import csv
import os
import sys

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

import main

BASELINE = 129
os.chdir(main.AGENT)  # the answer keys are there
from work_line import sample  # noqa: E402


def rows(name: str) -> list[dict]:
    with open(name, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


saved = {(r["file"], r["line"]): r for r in rows("model_answers_mimo-v2.6.csv")}
graph = main.builder.compile(checkpointer=InMemorySaver())
correct = asked_model = waited = 0
failures = []

for key in rows("denial_test_lines.csv"):
    ref = f"{key['file']}|{key['line']}"
    answer = saved[key["file"], key["line"]]

    def saved_answer(line, llm, answer=answer):
        global asked_model
        asked_model += 1
        return {"action": answer["action"], "reason": answer["reason"]}, "model"

    main.decide = saved_answer
    config = {"configurable": {"thread_id": ref}}
    result = graph.invoke(main.ClaimLine(**sample(ref)), config)
    action = result.get("action")
    if "__interrupt__" in result:
        waited += 1
        action = "human"
        question = result["__interrupt__"][0].value
        if question["billed"] != key["billed"]:
            failures.append(f"{ref}: the question shows the wrong amount")
        result = graph.invoke(Command(resume={"action": "appeal"}), config)
        if (result["action"], result["decided_by"]) != ("appeal", "person"):
            failures.append(f"{ref}: did not resume with the person's answer")
    elif action == "human":
        failures.append(f"{ref}: needs a person but did not stop")
    if action in key["acceptable_actions"].split("|"):
        correct += 1
    elif action == "human":
        print(f"Safe miss: {ref} went to a person, expected {key['expected_action']}")
    else:
        failures.append(f"{ref}: wrong action {action}, expected {key['expected_action']}")

if correct < BASELINE:
    failures.append(f"{correct} correct is below the baseline of {BASELINE}")
print(f"{correct} of {len(saved)} correct. {asked_model} went to the model, {waited} waited for a person and resumed.")
print("\n".join(["FAIL"] + failures) if failures else "PASS")
sys.exit(1 if failures else 0)
