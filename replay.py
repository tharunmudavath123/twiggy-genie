"""Replay each fallback once on a fresh account. Never overwrite the original score."""

import json
from pathlib import Path
from evaluate import load, run

if __name__ == "__main__":
    baseline = json.loads(Path("hosted.json").read_text())["results"]
    intents = {x["id"]: x for x in load("intents")}
    rows = []
    for old in baseline:
        if "fallback" in old["planner"]:
            result = run(intents[old["id"]])
            rows.append(result)
            print(result["id"], result["planner"], result["success"], flush=True)
            Path("replays.json").write_text(json.dumps(rows, indent=2))
