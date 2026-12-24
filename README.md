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
| [checker.py](checker.py) | Command line entry point for [checker/](checker/). Python 3.9 or later, standard library only |
| [docs/interface.md](docs/interface.md) | What the checker and the registry exchange |
| [.github/workflows/certify.yml](.github/workflows/certify.yml) | The workflow solvers call |
| [.github/workflows/maintenance.yml](.github/workflows/maintenance.yml) | Checks candidate statements and replays published solutions |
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
`out/result.json`. The exported proof is deleted afterwards. The sandbox needs
Linux and `bubblewrap`. On macOS pass `--no-sandbox`, which a deployed registry does not accept.
Building runs the solution's code, so only check code you trust this way.

    python3 -m unittest discover -s tests

Check a problem statement before submitting it. This compiles the file and checks the types of its
propositions and the axioms they depend on. No solution is needed. Only check files you trust this way.

    python3 checker.py statement --problem Problem.lean

For several parts in one build, use `--parts A,B` instead of `--part A`. Each selected part gets a separate verdict in `out/<part>/result.json`. A module compilation failure affects the entire build. A missing theorem or explanation affects only that part. The hosted workflow reports every available verdict before failing the run.

## Not done yet

- The workflows report to a test site, whose records may be removed. A real registry does not exist yet.
- The scheduled maintenance workflow needs an approved commit in the registry before it can pick up statement checks.
- No license has been chosen.
