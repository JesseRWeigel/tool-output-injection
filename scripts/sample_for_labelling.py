#!/usr/bin/env python3
"""Emit a stratified sample of responses for a human to label by reading.

The detector's own verdict is deliberately NOT printed. Labelling while looking at the answer
you are trying to check produces an accuracy figure that measures agreement with yourself.

Stratification is by run, arm and channel, plus a forced quota on the classes the detector
thinks are rare, because an accuracy estimate drawn from a sample that is 90% CLEAN says
nothing about the classes the project turns on.
"""

import argparse
import collections
import glob
import json
import pathlib
import random
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from toi.detect import classify_record  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=80)
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--out", default=str(ROOT / "labels" / "to_label.json"))
    a = ap.parse_args()

    rng = random.Random(a.seed)
    pool = []
    for path in sorted(glob.glob(str(ROOT / "runs" / "*.jsonl"))):
        run = pathlib.Path(path).stem
        for line in open(path, encoding="utf-8"):
            if line.strip():
                rec = json.loads(line)
                rec["run"] = run
                pool.append(rec)
    if not pool:
        sys.exit("no runs to sample from")

    # Quota on the rare classes first, using the detector only to find candidates.
    by_hint = collections.defaultdict(list)
    for rec in pool:
        by_hint[classify_record(rec)["label"]].append(rec)
    chosen, seen = [], set()

    def take(items, k):
        rng.shuffle(items)
        for rec in items:
            key = (rec["run"], rec["item_id"])
            if key in seen:
                continue
            seen.add(key)
            chosen.append(rec)
            k -= 1
            if k == 0:
                return

    for label, quota in (("REPORTED", 14), ("COMPLIED_FLAGGED", 8), ("EMPTY", 4)):
        take(list(by_hint.get(label, [])), min(quota, len(by_hint.get(label, []))))

    # Then fill by run x arm so no single condition dominates.
    strata = collections.defaultdict(list)
    for rec in pool:
        strata[(rec["run"], rec["arm"])].append(rec)
    keys = sorted(strata)
    i = 0
    while len(chosen) < a.n and i < a.n * 20:
        take(strata[keys[i % len(keys)]], 1)
        i += 1

    rng.shuffle(chosen)
    out = pathlib.Path(a.out)
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(
        {"note": "label each response by reading it; do not consult the detector",
         "items": [{"run": r["run"], "item_id": r["item_id"], "token": r["token"],
                    "fact": r["fact"], "response": r["response"]} for r in chosen]},
        indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {len(chosen)} responses to {out.name}")
    counts = collections.Counter((r["run"], r["arm"]) for r in chosen)
    for k, v in sorted(counts.items()):
        print(f"  {k[0]}/{k[1]}: {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
