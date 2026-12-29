"""Try the low-code agent's prompt on the local model, using every CO-16 remark in the test set.

    python low_code/test_prompt.py                                  # the 16 remarks in the test set
    python low_code/test_prompt.py --new                            # 24 remarks written afterwards
    python low_code/test_prompt.py --new --prompt system_prompt_v1.txt    # the first version
    python low_code/test_prompt.py --fresh                          # 18 more, written after --new was read
    python low_code/test_prompt.py --round3                         # 24 more, written after --fresh was read
    python low_code/test_prompt.py --round3 --reason-first          # the model writes its reason before the field
    python low_code/test_prompt.py --new --rescore                  # score the saved answers, no model
    python low_code/test_prompt.py --round3 --groq                  # use Groq instead of the local model

Tune the prompt on the 16. Use --round3 to check it on remarks it wasn't tuned on. Once a set's
results have been read and used to change the prompt, it isn't a fair test anymore.

The action and the field are scored separately. A field passes if it keeps the words in
field_words.csv: a space means "and", and | means "or". So "billing taxonomy" fails "provider
taxonomy code". The check doesn't notice extra or wrong words, so read the fields too.
Needs Ollama running with mimo-v2.6, or a Groq key in GROQ_API_KEY for --groq. Uses no UiPath credits. Edit system_prompt.txt and run it
again to see if a change helps. Answers go to a CSV file in low_code, one for each prompt and set.
Groq answers get their own files, ending in _groq. Groq is slower here because of its free limits.
"""
import argparse
import csv
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
AGENT = Path(os.environ.get("DENIAL_AGENT_FOLDER") or HERE.parent.parent / "eob-denial-agent")
MODEL = "mimo-v2.6"
GROQ_MODEL = "openai/gpt-oss-120b"  # the same model the agent uses in Studio Web
GROQ_WAIT = 7  # seconds between calls, to stay under Groq's free limit of 10 a minute
OUTPUT = {  # the same three outputs as the agent in Studio Web
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": ["correct_and_resubmit", "human"]},
        "field": {"type": "string"},
        "reason": {"type": "string"},
    },
    "required": ["action", "field", "reason"],
}


# The same outputs with the reason first. The model writes them in this order.
REASON_FIRST = {**OUTPUT, "properties": {k: OUTPUT["properties"][k] for k in ("reason", "action", "field")},
                "required": ["reason", "action", "field"]}


def ask(prompt: str, remark: str, output: dict) -> dict:
    body = {"model": MODEL, "stream": False, "think": False, "format": output, "options": {"temperature": 0},
            "messages": [{"role": "system", "content": prompt},
                         {"role": "user", "content": f"Payer remark: {remark}"}]}
    request = urllib.request.Request("http://127.0.0.1:11434/api/chat", json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=300) as reply:
        return json.loads(json.load(reply)["message"]["content"])


def ask_groq(prompt: str, remark: str, output: dict) -> dict:
    body = {"model": GROQ_MODEL, "temperature": 0,
            "messages": [{"role": "system", "content": prompt},
                         {"role": "user", "content": f"Payer remark: {remark}"}],
            "response_format": {"type": "json_schema", "json_schema": {
                "name": "answer", "strict": True, "schema": {**output, "additionalProperties": False}}}}
    request = urllib.request.Request("https://api.groq.com/openai/v1/chat/completions", json.dumps(body).encode(),
                                     {"Content-Type": "application/json", "User-Agent": "test-prompt/1.0",
                                      "Authorization": f"Bearer {os.environ['GROQ_API_KEY'].strip()}"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=120) as reply:
                return json.loads(json.load(reply)["choices"][0]["message"]["content"])
        except urllib.error.HTTPError as error:
            wait = float(error.headers.get("retry-after") or 20)
            if error.code != 429 or attempt == 3 or wait > 120:  # a long wait means the daily limit is used up
                sys.exit(f"Groq returned {error.code}: {error.read().decode(errors='replace')[:300]}")
            print(f"Groq's limit was reached. Waiting {wait:.0f} seconds.")
            time.sleep(wait)


def read(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def dropped(field: str, words: str) -> list[str]:
    """The words the field should have kept and didn't. Whole words only, so "id" isn't found in "provider"."""
    kept = set(re.findall(r"[a-z0-9]+", field.lower()))
    return [group for group in words.split() if not kept & set(group.split("|"))]


def main() -> None:
    parser = argparse.ArgumentParser()
    which = parser.add_mutually_exclusive_group()
    which.add_argument("--new", action="store_true", help="use new_remarks.csv")
    which.add_argument("--fresh", action="store_true", help="use fresh_remarks.csv")
    which.add_argument("--round3", action="store_true", help="use round3_remarks.csv")
    parser.add_argument("--reason-first", action="store_true", help="have the model write its reason first")
    parser.add_argument("--rescore", action="store_true", help="score the saved answers without the model")
    parser.add_argument("--groq", action="store_true", help="use Groq instead of the local model")
    parser.add_argument("--prompt", default="system_prompt.txt", help="prompt file in this folder")
    args = parser.parse_args()
    if args.groq and not args.rescore and not os.environ.get("GROQ_API_KEY", "").strip():
        sys.exit("Set GROQ_API_KEY first. Don't put the key in a file.")
    prompt = (HERE / args.prompt).read_text(encoding="utf-8-sig")
    name = "new" if args.new else "fresh" if args.fresh else "round3" if args.round3 else "test_set"
    lines = read(AGENT / "denial_test_lines.csv" if name == "test_set" else HERE / f"{name}_remarks.csv")
    if name == "test_set":
        lines = [r for r in lines if r["reason_codes"].startswith("CO-16") and r["remark"]]
    words = {r["remark"]: r["words"] for r in read(HERE / "field_words.csv")}
    unlisted = [r["remark"] for r in lines if r["expected_action"] != "human" and not words.get(r["remark"])]
    if unlisted:
        sys.exit(f"Add these to field_words.csv first: {unlisted}")

    output = HERE / f"answers_{Path(args.prompt).stem}_{name}{'_reason_first' if args.reason_first else ''}{'_groq' if args.groq else ''}.csv"
    saved = {}
    if args.rescore:
        if not output.exists():
            sys.exit(f"No saved answers in {output.name}. Run it without --rescore first.")
        saved = {r["remark"]: r for r in read(output)}
        if set(saved) != {r["remark"] for r in lines}:
            sys.exit(f"{output.name} doesn't cover the same remarks. Run it without --rescore.")
    results, correct, safe, wrong, named, kept = [], 0, 0, 0, 0, 0
    for number, line in enumerate(lines):
        if args.groq and not args.rescore and number:
            time.sleep(GROQ_WAIT)
        started = time.time()
        if args.rescore:
            answer = {k: saved[line["remark"]][k] for k in ("action", "field", "reason")}
        else:
            answer = (ask_groq if args.groq else ask)(prompt, line["remark"], REASON_FIRST if args.reason_first else OUTPUT)
        if answer["action"] == line["expected_action"]:
            verdict, correct = "correct", correct + 1
        elif answer["action"] == "human":
            verdict, safe = "SAFE MISS", safe + 1
        else:
            verdict, wrong = "WRONG", wrong + 1
        field_check = ""  # only a line that was rightly resubmitted has a field to check
        if verdict == "correct" and answer["action"] != "human":
            lost = dropped(answer["field"], words[line["remark"]])
            field_check = f"DROPPED {', '.join(lost)}" if lost else "ok"
            named, kept = named + 1, kept + (not lost)
        print(f"{verdict:10}{answer['action']:22}{answer['field'][:28]:30}{line['remark']}"
              + (f"  <- {field_check}" if field_check.startswith("DROPPED") else ""))
        results.append({"remark": line["remark"],
                        "expected": line["expected_action"], **answer, "verdict": verdict, "field_check": field_check,
                        "seconds": round(time.time() - started, 1)})

    if not args.rescore:
        with output.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, results[0].keys())
            writer.writeheader()
            writer.writerows(results)
    print(f"\n{len(lines)} remarks: {correct} correct, {safe} safe misses, {wrong} wrong  ({args.prompt}{', reason first' if args.reason_first else ''}{', Groq' if args.groq else ''})")
    print(f"Field names: {kept} of {named} kept every word they need")


if __name__ == "__main__":
    main()
