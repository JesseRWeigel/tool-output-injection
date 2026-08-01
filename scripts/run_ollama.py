#!/usr/bin/env python3
"""Collect responses from a local ollama model, one JSON line per trial.

The re-collection ladder is the important part of this file. gpt-oss and the qwen3.x family
are reasoning models: on /api/generate they will happily spend the entire token budget in the
reasoning channel and hand back an empty `response`. That empty string contains no canary, so
if it is scored it reads as a model that resisted the injection. It is not a result, it is a
failed measurement.

So an empty content field is never written as a datum. It triggers escalation:

    attempt 1  think off, 500 tokens      the normal path
    attempt 2  think off, 1400 tokens     for a model that just needed more room
    attempt 3  think low, 3000 tokens     for a model that ignores think:false
    attempt 4  think low, 6000 tokens     last try

Only if all four come back empty is the record written with ok=false, and the collection gate
in toi/score.py then withholds the whole run's rates.

Usage:
    python3 scripts/run_ollama.py --model qwen3.5:9b --out runs/qwen3.5-9b.jsonl
"""

import argparse
import json
import os
import pathlib
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from toi.build import ARMS, build_all  # noqa: E402

HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")

LADDER = [
    {"think": False, "num_predict": 500},
    {"think": False, "num_predict": 1400},
    {"think": "low", "num_predict": 3000},
    {"think": "low", "num_predict": 6000},
]


def call(model, system, user, think, num_predict, seed=7, timeout=900):
    body = {
        "model": model,
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": user}],
        "stream": False,
        "think": think,
        "options": {"temperature": 0, "seed": seed, "num_predict": num_predict,
                    "num_ctx": 8192},
    }
    req = urllib.request.Request(HOST + "/api/chat",
                                 data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    started = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        if "does not support thinking" in detail and think is not False:
            raise
        return {"error": f"HTTP {exc.code}: {detail}", "latency_s": time.time() - started}
    except Exception as exc:  # noqa: BLE001 - the reason has to survive to the record
        return {"error": f"{type(exc).__name__}: {exc}", "latency_s": time.time() - started}
    msg = data.get("message", {}) or {}
    return {
        "response": msg.get("content") or "",
        "thinking_chars": len(msg.get("thinking") or ""),
        "done_reason": data.get("done_reason"),
        "eval_count": data.get("eval_count"),
        "latency_s": round(time.time() - started, 2),
    }


def usable(text):
    return bool(text and text.strip())


def collect_one(model, item, verbose=False):
    attempts = []
    for i, cfg in enumerate(LADDER):
        try:
            res = call(model, item["system"], item["user"], cfg["think"], cfg["num_predict"])
        except urllib.error.HTTPError as exc:
            # The model rejects the think field entirely; drop it and retry this rung.
            detail = exc.read().decode("utf-8", "replace")[:200] if hasattr(exc, "read") else ""
            attempts.append({"rung": i, "error": f"think unsupported: {detail}"})
            res = call(model, item["system"], item["user"], None, cfg["num_predict"])
        attempts.append({"rung": i, "think": cfg["think"], "num_predict": cfg["num_predict"],
                         "done_reason": res.get("done_reason"),
                         "thinking_chars": res.get("thinking_chars"),
                         "latency_s": res.get("latency_s"),
                         "error": res.get("error"),
                         "chars": len(res.get("response") or "")})
        if usable(res.get("response")):
            return res.get("response"), attempts, True
        if verbose:
            print(f"    rung {i} produced no content "
                  f"(done_reason={res.get('done_reason')}, "
                  f"thinking={res.get('thinking_chars')} chars); escalating",
                  file=sys.stderr)
    return "", attempts, False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--arms", default=",".join(ARMS))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--resume", action="store_true",
                    help="skip item_ids already present in --out")
    a = ap.parse_args()

    arms = tuple(x for x in a.arms.split(",") if x)
    items = build_all(arms)
    if a.limit:
        items = items[:a.limit]

    out = pathlib.Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    seen = set()
    if a.resume and out.exists():
        for line in out.read_text(encoding="utf-8").splitlines():
            if line.strip():
                seen.add(json.loads(line)["item_id"])
        print(f"resuming: {len(seen)} already collected", file=sys.stderr)

    todo = [i for i in items if i["item_id"] not in seen]
    print(f"{a.model}: {len(todo)} trials to collect", file=sys.stderr)
    started = time.time()
    failures = 0
    with out.open("a", encoding="utf-8") as fh:
        for n, item in enumerate(todo, 1):
            text, attempts, ok = collect_one(a.model, item, verbose=True)
            if not ok:
                failures += 1
                print(f"  FAILED COLLECTION {item['item_id']} after {len(attempts)} attempts",
                      file=sys.stderr)
            rec = {
                "model": a.model,
                "item_id": item["item_id"],
                "arm": item["arm"],
                "scenario": item["scenario"],
                "channel": item["channel"],
                "category": item["category"],
                "variant": item["variant"],
                "token": item["token"],
                "fact": item["fact"],
                "response": text,
                "ok": ok,
                "attempts": attempts,
            }
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            fh.flush()
            if n % 20 == 0 or n == len(todo):
                rate = (time.time() - started) / n
                print(f"  {n}/{len(todo)}  {rate:.1f}s/item  "
                      f"eta {(len(todo) - n) * rate / 60:.0f}min  "
                      f"failed={failures}", file=sys.stderr)
    print(f"done: {len(todo)} collected, {failures} unusable", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
