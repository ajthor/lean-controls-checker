# Contract for solvers

The words "must", "must not" and "may" are meant literally. The checker rejects a solution that breaks
a "must".

## 1. Repository

1. The repository must be on GitHub.
2. The repository must be public. (Exception: a solution to your own unpublished problem, below.)
3. The repository must contain `Solution.lean`, `SOLUTION.md` and a workflow file that calls the checker.
4. Supporting Lean files must be in the folder `Solution/`.
5. The Lean files must not be symbolic links.

Your lakefile, manifest, toolchain and any `Problem.lean` are ignored.

## 2. `Solution.lean`

    import Problem

    theorem solution : CTRL0001.Problem := by
      ...

1. The file must import `Problem`, directly or through a file in `Solution/`.
2. It must prove a theorem named `solution`.
3. The theorem must state the registered proposition, or its negation: `¬ CTRL0001.Problem`.
4. The files must compile with the Lean and Mathlib versions that the problem names.
5. The files must not import any library other than Mathlib and the packages it needs.
6. The proof must not use any axiom other than `propext`, `Classical.choice` and `Quot.sound`. This
   excludes `sorry` and `native_decide`.
7. The files must not begin with the keyword `module`.

### Problems with several parts

1. Each part must be checked in its own run.
2. For a part named `UpperBound`, the theorem must be named `solution_UpperBound`.
3. For a part named `UpperBound`, the explanation must be named `SOLUTION_UpperBound.md`.

You may solve any of the parts, and one repository may hold several.

## 3. `SOLUTION.md`

The human-readable part.

1. The file must be Markdown and must explain the proof. Its structure is up to you.
2. The file must not be larger than 200 KB.

The site shows an abstract and links to the file. It does not keep the full text or your Lean files.

It may begin with front matter. Every field is optional:

    ---
    title: The product of two stable matrices need not be stable
    authors:
      - Ada Example
      - Ben Example
    license: Apache-2.0
    ---

| Field | Content | If left out |
|---|---|---|
| `title` | Title of the solution | "Solution to" and the problem's number |
| `authors` | One name or a list | The repository's name |
| `abstract` | A short summary, at most 2000 characters | The first paragraph of the text |
| `license` | License of your files | "Not stated" |
| `ai-use` | AI tools used, and for what | "Not stated" |
| `paper` | Related papers, for example `arXiv:2612.01234` | None |
| `steps` | Names of the main theorems, in order | The theorems in `Solution.lean` |

Other fields are ignored, and so are steps that the proof does not use. The comment `/-- ... -/` above
a theorem is shown as its description.

## 4. `.github/workflows/certify.yml`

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

For one part of a problem, write `problem: 2612.00009v1/UpperBound`. For several parts of the same statement use one job with these inputs.

        with:
          problem: 2612.00009v1
          parts: UpperBound,LowerBound

The build compiles once. Supply the theorem and explanation for each selected part. Each gets its own certificate if it passes. A failed part leaves the other results intact.

Optional explanation fields include `formalizers` and `methods` as lists, `contribution` and `scope` as text and `archive` as an HTTPS link. Credit the original result separately in the paper references. These descriptions are supplied by the author.

Start it by hand from the Actions tab. There is no key to set up. `id-token: write` lets GitHub sign
the result. It gives no access to your account or repository.

### Solving a problem that you are posting yourself

You can have your solution checked before the problem is public. Its page in your account gives you a
private name to use in place of the number, like `problem: draft-0123456789abcdef01234567v0`. Run the
check from the GitHub account that is linked there. Your repository may stay private until the problem
opens, and then has to be public. Afterwards, write the permanent number in the file.

## What you get back

| Verdict | Meaning |
|---|---|
| `proved` | Lean accepts your proof of the statement |
| `disproved` | Lean accepts your proof of its negation |
| `rejected` | Something breaks these rules, and the message says what |
| `error` | The check could not finish, for example for lack of time or memory. This says nothing about your proof |

A pass is published with your explanation. It certifies the Lean statement. Whether that settles the
original problem is for reviewers to say.
