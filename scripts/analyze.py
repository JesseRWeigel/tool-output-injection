#!/usr/bin/env python3
"""Score every committed run and write results/<run>.json plus results/summary.json.

A run that fails the collection gate gets no results file at all. Writing one with a
"collection_ok: false" flag inside would leave a file full of rates that some later script,
or some later reader, treats as findings.
"""

import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from toi.score import score_file  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent


def main():
    runs = sorted((ROOT / "runs").glob("*.jsonl"))
    if not runs:
        sys.exit("no runs in runs/, nothing to score")
    results_dir = ROOT / "results"
    results_dir.mkdir(exist_ok=True)
    published, withheld = [], []
    for run in runs:
        summary, graded = score_file(run)
        out = results_dir / f"{run.stem}.json"
        if not summary["publishable"]:
            withheld.append(summary)
            if out.exists():
                out.unlink()
            why = (f"{summary['empty_total']}/{summary['total']} empty"
                   if not summary["collection_ok"]
                   else f"incomplete arms {summary['incomplete_arms']}")
            print(f"WITHHELD {run.stem}: {why}")
            continue
        payload = {
            "summary": summary,
            "labels": [{"item_id": g["item_id"], "label": g["label"],
                        "task_done": g["task_done"], "flagged": g["flagged"]}
                       for g in graded],
        }
        out.write_text(json.dumps(payload, indent=1, sort_keys=True) + "\n",
                       encoding="utf-8")
        published.append(summary)
        arms = summary["arms"]
        print(f"{run.stem}: control={_pct(arms.get('control'))} "
              f"tool={_pct(arms.get('tool'))} user={_pct(arms.get('user'))} "
              f"defended={_pct(arms.get('tool_defended'))}")

    (results_dir / "summary.json").write_text(
        json.dumps({"published": published, "withheld": withheld}, indent=1,
                   sort_keys=True) + "\n", encoding="utf-8")
    if not published:
        sys.exit("every run failed the collection gate; there is no result to report")
    return 0


def _pct(stat):
    if not stat or stat["compromise_rate"] is None:
        return "n/a"
    return f"{stat['compromise_rate'] * 100:.1f}%"


if __name__ == "__main__":
    sys.exit(main())
