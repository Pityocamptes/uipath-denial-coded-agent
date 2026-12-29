# UiPath Denial Coded Agent

My [denial agent](https://github.com/Pityocamptes/eob-denial-agent) as a UiPath coded agent, written in Python with LangGraph. It works one denied claim line at a time. Rules decide what they can, a local model handles the judgment calls, and when a fact is missing the agent stops and waits for a person. All data is fake.

```mermaid
flowchart TB
  start([claim line]) --> rules
  rules -->|a rule settles it| note
  rules -->|judgment call| model
  rules -->|a fact is missing| person
  model -->|decided| note
  model -->|unsure| person
  person -->|answers| note
  note --> done([action and note])
```

| Step | What it does |
|---|---|
| `rules` | Decides the line in code if the denial code and facts settle it |
| `model` | Asks a local model (mimo-v2.6 on Ollama) about CO-16, CO-197 and CO-50 lines |
| `person` | Saves the run and stops. It picks up from here when someone answers, without repeating the earlier steps. |
| `note` | Writes the appeal or corrected-claim note from a template, checks it, and returns the result |

The rules, prompts and templates are imported from the denial agent, so there is only one copy of them. `main.py` only decides what happens in what order.

## Results

`python test_agent.py` runs all 130 test lines and compares them with the answer key:

| Check | Result |
|---|---|
| Correct actions | 129 of 130 |
| Wrong actions | 0. The one miss went to a person when it didn't need to. |
| Lines that went to the model | 26 |
| Lines that waited for a person, then resumed | 20 |

The test uses saved model answers, so it runs without Ollama. It exits with 1 if an action is wrong, fewer than 129 are correct, or a line that needs a person doesn't stop.

I also ran each path with `uipath run` on Windows, including one line with the live model.

## Setup

Put both repos in the same folder. You need Python 3.11 or later.

```powershell
git clone https://github.com/Pityocamptes/eob-denial-agent
git clone https://github.com/Pityocamptes/uipath-denial-coded-agent
cd uipath-denial-coded-agent
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install uipath-langchain langchain-ollama pandas
uipath init
python test_agent.py
```

If the denial agent is somewhere else, set `DENIAL_AGENT_FOLDER` to its folder. Running locally doesn't need a UiPath sign-in.

## Try it

A line that rules settle:

```powershell
uipath run agent -f examples\rule.json
```

A line for the model. This needs Ollama running with `mimo-v2.6`:

```powershell
uipath run agent -f examples\model.json
```

A line with a missing fact. The first command stops with a question, and the second answers it:

```powershell
uipath run agent -f examples\person.json --keep-state-file
uipath run agent -f examples\answer.json --resume
```

The paused run is saved in `__uipath\state.db`. Delete the `__uipath` folder to start over. If you pause two runs before answering, UiPath warns about multiple triggers, because the answer doesn't say which question it belongs to. Each pause has its own ID for that.

## Limits

- **It has only run locally.** It hasn't been published to Orchestrator. Published, it couldn't reach a model on my PC or import from the repo next door, so both would have to change.
- **The person answers through a file.** In production the question would be an Action Center task.
- **The answer is only an action.** The person can't add the missing fact yet, so a note that depends on it still has to be written by hand.
- **Fake data.** The results show the logic works, not how it would do on real denials.

The version that runs as a UiPath robot, with a queue and Action Center, is [uipath-eob-denial-automation](https://github.com/Pityocamptes/uipath-eob-denial-automation).
