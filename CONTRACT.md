# Contract for solvers

You prove or disprove a registered problem in your own public GitHub repository. Your repository
needs three files at the top level.

## 1. `Solution.lean`

    import Problem

    theorem solution : CTRL0001.Problem := by
      ...

or, to disprove it, `theorem solution : ¬ CTRL0001.Problem`. Use the namespace shown on the
problem's page.

- `Problem.lean` comes from the registry. If your repository has a file of that name, it is ignored.
  So are your lakefile, toolchain and manifest. The problem's page says which Lean and Mathlib
  releases are used.
- Supporting files go in the folder `Solution/` and are imported as `Solution.Name`.
- You may use Mathlib and the packages Mathlib itself needs, and nothing else. Import the parts you
  need instead of all of Mathlib.
- The proof may use only the axioms `propext`, `Classical.choice` and `Quot.sound`. This rules out
  `sorry` and `native_decide`.
- Do not start your files with the keyword `module`. Lean does not let such a file import
  `Problem.lean`, which is an ordinary file.

### Problems with several parts

Some problems ask several questions, and `Problem.lean` then has a named proposition for each. You
may solve any of them. For a part called `UpperBound`, the theorem is `solution_UpperBound` and
the explanation is `SOLUTION_UpperBound.md`:

    theorem solution_UpperBound : CTRL0009.UpperBound := by
      ...

One repository can hold several parts. Each is checked in its own run and gets its own certificate,
so an unfinished part does not hold back a finished one, as long as every file compiles.

## 2. `SOLUTION.md`

An explanation for people. It is shown with your solution, marked as not verified by Lean.

    # Title

    Authors: Ada Example, Ben Example
    License: Apache-2.0
    AI use: none

    ## What is shown
    ## Main idea
    ## Key steps
    - `name_of_a_theorem`: what it says and why it matters.
    - `solution`: how the steps combine.
    ## Earlier work
    ## Limitations

A line `Paper: arXiv:2612.01234` or `Paper: hexagon:2612.00154` may follow, if the work is also written
up there. Every section needs text. Each theorem listed under Key steps must be used in the final proof.

## 3. `.github/workflows/certify.yml`

    name: certify
    on: workflow_dispatch
    jobs:
      certify:
        permissions:
          contents: read
          id-token: write
        uses: ajthor/lean-controls-checker/.github/workflows/certify.yml@<approved commit>
        with:
          problem: 2612.00001v1

For one part of a problem, write `problem: 2612.00009v1/UpperBound`. For several parts, add a job
for each under its own name.

Start it by hand from the Actions tab. There is no key to set up. `id-token: write` lets GitHub sign
the result. It gives no access to your account or repository.

## What you get back

| Verdict | Meaning |
|---|---|
| `proved` | Lean accepts your proof of the statement |
| `disproved` | Lean accepts your proof of its negation |
| `rejected` | Something breaks these rules, and the message says what |
| `error` | The check could not finish, for example for lack of time or memory. This says nothing about your proof |

A pass is published with your explanation. It certifies the Lean statement. Whether that settles the
original problem is for reviewers to say.
