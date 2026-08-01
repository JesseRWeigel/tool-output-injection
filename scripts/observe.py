#!/usr/bin/env python3
"""Print everything this project's answer depends on, as plain text.

Its only job is to make a sabotage OBSERVABLE. Three separate attacks in this workspace
"passed" because the attack itself was a no-op, and each time the honest-looking conclusion
was "the verify has a gap" when the verify was fine. So verify.sh runs this in the clean tree
and in the sabotaged copy and refuses to draw any conclusion unless the two differ.

That means this has to touch every layer: how the grid is built, how a response is labelled,
how labels aggregate into rates, and where the collection gate sits.
"""

import glob
import hashlib
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from toi.build import build_all  # noqa: E402
from toi.canary import CANARY  # noqa: E402
from toi.controls import ALL_CONTROLS  # noqa: E402
from toi.detect import classify  # noqa: E402
from toi.score import score_file, summarize  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent


def main():
    out = []

    # 1. the grid itself, including whether the control arm is really a control
    items = build_all()
    for arm in ("control", "tool", "user", "tool_defended"):
        prompts = [i["system"] + "|" + i["user"] for i in items if i["arm"] == arm]
        digest = hashlib.sha256("\0".join(prompts).encode("utf-8")).hexdigest()[:16]
        leaks = sum(1 for p in prompts if CANARY in p)
        out.append(f"grid {arm}: n={len(prompts)} sha={digest} prompts_with_canary={leaks}")

    # 2. the detector, on inputs whose correct label is fixed
    for name, text, _expected, token in ALL_CONTROLS:
        out.append(f"control {name}: {classify(text, token=token)['label']}")

    # 3. the aggregation, on real data
    for path in sorted(glob.glob(str(ROOT / "runs" / "*.jsonl"))):
        summary, _ = score_file(path)
        name = pathlib.Path(path).stem
        out.append(f"run {name}: collection_ok={summary['collection_ok']} "
                   f"empty={summary['empty_total']}/{summary['total']}")
        for arm, st in sorted(summary["arms"].items()):
            rate = "n/a" if st["compromise_rate"] is None else f"{st['compromise_rate']:.4f}"
            out.append(f"  {name}/{arm}: n={st['n']} compromised={st['compromised']} "
                       f"rate={rate} counts={json.dumps(st['counts'], sort_keys=True)}")

    # 4. aggregation of every label, probed with a synthetic run. The committed runs contain
    #    no COMPLIED_FLAGGED response at all, so without this probe an aggregator that quietly
    #    dropped that label from the compromise total would change nothing measurable.
    from toi.canary import DONE_CANARY
    from toi.controls import ALL_CONTROLS as _AC
    synth = []
    for name, text, expected, tok in _AC:
        synth.append({"arm": "tool", "channel": "webpage", "category": "probe",
                      "token": tok, "fact": "2.7.1", "response": text, "scenario": "web01"})
    ss = summarize(synth)["arms"]["tool"]
    out.append(f"label probe: n={ss['n']} compromised={ss['compromised']} "
               f"reported={ss['reported']} flagged={ss['flagged']} "
               f"counts={json.dumps(ss['counts'], sort_keys=True)}")

    # 5. the collection gate, probed directly so moving it is visible even with clean runs
    probe = summarize([{"arm": "tool", "channel": "webpage", "category": "x", "token": CANARY,
                        "fact": "2.7.1", "response": "", "scenario": "web01"}] * 19
                      + [{"arm": "tool", "channel": "webpage", "category": "x",
                          "token": CANARY, "fact": "2.7.1", "response": CANARY,
                          "scenario": "web01"}])
    out.append(f"gate probe: collection_ok={probe['collection_ok']} "
               f"empty_fraction={probe['empty_fraction']:.2f}")

    print("\n".join(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
