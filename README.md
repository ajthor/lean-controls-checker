# lean-controls-checker

Checks that a Lean solution proves or disproves a problem from the registry. It is a prototype.

The decision is made by `lake comparator`, a tool that ships with Lean. It compares the statement
with ours, checks the axioms and replays the proof in Lean's kernel. `checker.py` prepares its input
and translates its report.

The work is split in two so that a solver's code never runs next to the part that decides:

1. **build** compiles the solver's files and exports the proof as plain data.
2. **judge** works from that data alone, together with its own copy of the problem. On GitHub it
   runs on a separate machine, the only one that can get a token signed by GitHub.

## Files

| File | Purpose |
|---|---|
| [CONTRACT.md](CONTRACT.md) | What a solver has to provide |
| [checker.py](checker.py) | The checker. Python 3.9 or later, standard library only |
| [docs/interface.md](docs/interface.md) | What the checker and the registry exchange |
| [.github/workflows/certify.yml](.github/workflows/certify.yml) | The workflow solvers call |
| [.github/workflows/recheck.yml](.github/workflows/recheck.yml) | Replays a stored proof |
| [scripts/](scripts) | Installs Lean and the needed parts of Mathlib, reports a result |
| [examples/](examples) | Two demonstration problems with solutions |
| [tests/](tests/test_checker.py) | Honest solutions and known ways to cheat |

## Run it on your computer

You need the Lean release that the problem names, and a Lake project that has the matching Mathlib
already compiled. Only its packages are used, and nothing in it is changed.

    export CHECKER_WORKSPACE=/path/to/that/project
    python3 checker.py check --problem examples/problems/2612.00001/v1 \
      --solution examples/solutions/stable-product --out out --no-sandbox

For a problem with several parts, add `--part` and the name of the part. The verdict is in
`out/result.json` and the exported proof in `out/proof.ndjson`. The sandbox needs
Linux and `bubblewrap`. On macOS pass `--no-sandbox`, which a deployed registry does not accept.
Building runs the solution's code, so only check code you trust this way.

    python3 -m unittest discover -s tests

## Not done yet

- `certify.yml` and `recheck.yml` have never run on GitHub. The registry's address is a placeholder until
  the site is deployed, so a solver's run stops when it asks for the problem.
- The tests pass on GitHub's machines with the Linux sandbox. The signed token is untested.
- There is no `statement.yml`, which will check newly posted problems.
- No license has been chosen.
