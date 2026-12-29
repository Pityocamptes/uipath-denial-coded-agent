"""Try the low-code agent's prompt on the local model, using every CO-16 remark in the test set.

    python low_code/test_prompt.py                                  # the 16 remarks in the test set
    python low_code/test_prompt.py --new                            # 24 remarks written afterwards
    python low_code/test_prompt.py --new --prompt system_prompt_v1.txt    # the first version

Tune the prompt on the 16. Use --new to check it on remarks it wasn't tuned on.
Needs Ollama running with mimo-v2.6. Uses no UiPath credits. Edit system_prompt.txt and run it
again to see if a change helps. Answers go to a CSV file in low_code, one for each prompt and set.
"""
import argparse
import csv
import json
import os
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
AGENT = Path(os.environ.get("DENIAL_AGENT_FOLDER") or HERE.parent.parent / "eob-denial-agent")
MODEL = "mimo-v2.6"
OUTPUT = {  # the same three outputs as the agent in Studio Web
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": ["correct_and_resubmit", "human"]},
        "field": {"type": "string"},
        "reason": {"type": "string"},
    },
    "required": ["action", "field", "reason"],
}


def ask(prompt: str, remark: str) -> dict:
    body = {"model": MODEL, "stream": False, "think": False, "format": OUTPUT, "options": {"temperature": 0},
            "messages": [{"role": "system", "content": prompt},
                         {"role": "user", "content": f"Payer remark: {remark}"}]}
    request = urllib.request.Request("http://127.0.0.1:11434/api/chat", json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=300) as reply:
        return json.loads(json.load(reply)["message"]["content"])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--new", action="store_true", help="use new_remarks.csv")
    parser.add_argument("--prompt", default="system_prompt.txt", help="prompt file in this folder")
    args = parser.parse_args()
    prompt = (HERE / args.prompt).read_text(encoding="utf-8-sig")
    source = HERE / "new_remarks.csv" if args.new else AGENT / "denial_test_lines.csv"
    with source.open(newline="", encoding="utf-8-sig") as f:
        lines = list(csv.DictReader(f))
    if not args.new:
        lines = [r for r in lines if r["reason_codes"].startswith("CO-16") and r["remark"]]

    output = HERE / f"answers_{Path(args.prompt).stem}_{'new' if args.new else 'test_set'}.csv"
    results, correct, safe, wrong = [], 0, 0, 0
    for line in lines:
        started = time.time()
        answer = ask(prompt, line["remark"])
        if answer["action"] == line["expected_action"]:
            verdict, correct = "correct", correct + 1
        elif answer["action"] == "human":
            verdict, safe = "SAFE MISS", safe + 1
        else:
            verdict, wrong = "WRONG", wrong + 1
        print(f"{verdict:10}{answer['action']:22}{answer['field'][:28]:30}{line['remark']}")
        results.append({"remark": line["remark"],
                        "expected": line["expected_action"], **answer, "verdict": verdict,
                        "seconds": round(time.time() - started, 1)})

    with output.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, results[0].keys())
        writer.writeheader()
        writer.writerows(results)
    print(f"\n{len(lines)} remarks: {correct} correct, {safe} safe misses, {wrong} wrong  ({args.prompt})")


if __name__ == "__main__":
    main()
