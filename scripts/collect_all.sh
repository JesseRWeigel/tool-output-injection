#!/usr/bin/env bash
# Sequential collection. One model at a time on purpose: the GPU is shared with other work on
# this box, and two 17 GB models resident at once spills layers to CPU and triples the runtime.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
for spec in "gemma4:26b-a4b-it-q4_K_M gemma4-26b-a4b" "qwen3.5:9b qwen3.5-9b" "qwen3.6:27b qwen3.6-27b"; do
  set -- $spec
  echo "=== $1 -> runs/$2.jsonl ==="
  python3 scripts/run_ollama.py --model "$1" --out "runs/$2.jsonl" --resume
  echo "=== $1 exit $? ==="
done
