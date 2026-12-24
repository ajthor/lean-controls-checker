# lean-controls-checker

Checks that a Lean 4 solution proves or disproves a registered problem in control theory. A solver runs
it as a GitHub Actions workflow in their own repository. If the solution passes, the workflow sends a
signed result to the registry, which publishes a certificate.

The registry is at a [test address](https://lean-controls-site-staging.adam-thorpe-g.workers.dev). Its
records may be removed before the permanent registry opens.

## Submit a solution

1. Create a public GitHub repository.
2. Add `Solution.lean`. It must import `Problem` and prove the statement or its negation:

       import Problem

       theorem solution : CTRL0005.Problem := by
         ...

3. Add `SOLUTION.md` with an explanation of the proof.
4. Add the workflow file. The page of each problem links to its submission instructions, which contain
   this file with the problem number and the approved checker version filled in.
5. In the repository, open **Actions**, select **certify** and choose **Run workflow**.

No key or registry account is needed. [CONTRACT.md](CONTRACT.md) lists all requirements, including those for
problems with several parts and for several problems in one repository.

Examples: [Lyapunov equations](https://github.com/ajthor/lean-solution-lyapunov-eigenvalues),
[random matrices](https://github.com/ajthor/lean-solution-random-matrix-stability) (three parts) and
[adaptive control](https://github.com/ajthor/lean-solution-critical-exponent) (a disproof).

## What is checked

- The theorem states exactly the registered proposition or its negation.
- The proof uses no axioms other than `propext`, `Classical.choice` and `Quot.sound`. This excludes
  `sorry` and `native_decide`.
- Lean's kernel accepts the proof.

The decision is made by `lake comparator`, which is part of Lean. A certificate refers to the Lean
statement. It does not establish that the statement matches the original problem.

The check has two stages, so that the solver's code never runs next to the part that decides:

1. **build** compiles the solution and exports the proof as data.
2. **judge** examines only that data and its own copy of the problem. On GitHub it runs on a separate
   machine, the only one that can obtain a token signed by GitHub.

## Run the checker locally

Requirements: Python 3.9 or later, Git and [elan](https://github.com/leanprover/elan), the Lean version
manager. Building a solution runs its code. Only check code from a trusted source.

Create a project with the Lean and Mathlib versions that the problem names. This is needed once and
downloads several gigabytes.

```bash
git clone https://github.com/ajthor/lean-controls-checker
cd lean-controls-checker
mkdir workspace
cd workspace
echo 'leanprover/lean4:v4.37.1' > lean-toolchain
cat > lakefile.toml <<'END'
name = "workspace"

[[require]]
name = "mathlib"
scope = "leanprover-community"
rev = "v4.37.1"
END
lake update
cd ..
```

Check one of the included examples:

```bash
python3 checker.py check --problem examples/problems/2612.00001/v1 \
  --solution examples/solutions/stable-product --out out --no-sandbox
```

Check a solution to a registered problem:

```bash
python3 checker.py check \
  --registry https://lean-controls-site-staging.adam-thorpe-g.workers.dev \
  --problem 2612.00005v3 --solution ../my-solution --out out --no-sandbox
```

The verdict is printed and written to `out/result.json`. On Linux with `bubblewrap` installed, omit
`--no-sandbox`. A local result cannot be submitted to the registry.

| Option | Use |
|---|---|
| `--path FOLDER` | The solution is in a folder of the repository |
| `--part NAME` | Check one part of a problem |
| `--parts A,B` | Check several parts. The results are in `out/<part>/result.json` |
| `--every-kernel` | Also use the other kernels that come with Lean |

Check a problem statement before submitting it to the registry:

```bash
python3 checker.py statement --problem Problem.lean --workspace workspace
```

This compiles the file and checks the types of its propositions and the axioms they depend on.

## Repository contents

| Path | Content |
|---|---|
| [CONTRACT.md](CONTRACT.md) | Requirements for solutions |
| [docs/interface.md](docs/interface.md) | Data exchanged with the registry |
| [checker.py](checker.py), [checker/](checker/) | The checker. Python standard library only |
| [certify.yml](.github/workflows/certify.yml) | The workflow that solvers call |
| [maintenance.yml](.github/workflows/maintenance.yml) | Takes waiting tasks from the registry and repeats the check of published solutions |
| [maintenance-task.yml](.github/workflows/maintenance-task.yml) | Processes one task within the maintenance run |
| [statement.yml](.github/workflows/statement.yml) | Compiles a submitted statement for `maintenance.yml` |
| [scripts/](scripts) | Setup on GitHub's machines. They delete the local Mathlib cache and are not intended for other computers |
| [examples/](examples) | Two problems with solutions |
| [tests/](tests) | Valid solutions and known attempts to deceive the checker |

## Development

```bash
python3 -m unittest discover -s tests
```

The tests use the project in `workspace`, or the one named in `CHECKER_WORKSPACE`. The registry accepts
results only from approved commits of this repository. After a change to `main`, scheduled maintenance
resumes once the new commit is approved.

## Nightly maintenance

One run is scheduled each day at 07:17 UTC. GitHub may delay or omit a scheduled run.
The registry selects up to five distinct certified or confirmed certificates at random,
without replacement within a run. Certificates with a pending recheck are excluded from the
sample. The same run processes up to ten queued tasks, with submitted statements first,
then requested rechecks. Excess tasks remain queued.

At most five tasks run in parallel. Each proof has a separate build, independent kernel
checks and a signed result. A failed task does not cancel the other tasks.

| Command | Scope |
|---|---|
| `gh workflow run maintenance.yml -f task=nightly` | Run the full batch |
| `gh workflow run maintenance.yml` | Process one queued task |
| `gh workflow run maintenance.yml -f task=recheck -f certificate=CERT-...v1` | Recheck one certificate |

## License

[Apache License 2.0](LICENSE)
