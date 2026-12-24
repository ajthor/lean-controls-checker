#!/usr/bin/env bash
# Derive dependencies from the selected statement, plus solution imports on the builder.
set -euo pipefail
args=()
if [[ -n "${PARTS:-}" ]]; then args=(--parts "$PARTS"); fi
python3 checker/checker.py fetch --registry "$REGISTRY" --problem "$PROBLEM" --out problem "${args[@]}"
args=()
if [[ $# == 1 ]]; then args=(--solution "$1" --path "${SOLUTION_PATH:-}"); fi
modules=$(python3 checker/checker.py imports --problem problem "${args[@]}")
checker/scripts/workspace.sh $(jq -r '.lean, .mathlib' problem/problem.json) $modules
