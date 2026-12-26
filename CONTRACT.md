# Contract for solvers

The words "must", "must not" and "may" are meant literally. The checker rejects a solution that breaks
a "must".

## 1. Repository

1. The repository must be on GitHub.
2. The repository must be public. (Exception: a solution to your own unpublished problem, below.)
3. The repository must contain `Solution.lean`, `SOLUTION.md` and a workflow file that calls the checker.
4. Supporting Lean files must be in the folder `Solution/`.
5. The Lean files must not be symbolic links.

By default these files are at the top level of the repository. The optional input `path` names another
folder (see section 4).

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

1. For a part named `UpperBound`, the theorem must be named `solution_UpperBound`.
2. For a part named `UpperBound`, the explanation must be named `SOLUTION_UpperBound.md`.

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
| `formalizers` | Authors of the Lean proof, one name or a list | None |
| `contribution` | The contribution in one sentence, at most 160 characters | None |
| `scope` | What the result covers, at most 1500 characters | None |
| `methods` | One method or a list | None |
| `archive` | HTTPS link to an archived copy | None |
| `steps` | Names of the main theorems, in order | An outline of up to 12 theorems |

Other fields are ignored, and so are steps that the proof does not use. The comment `/-- ... -/` above
a theorem is shown as its description.

Without `steps`, the checker follows the proof from the final theorem through all Lean files of the
solution. It lists the theorems closest to the result with the most of the proof behind them, and prefers
those with a comment. A comment on each main theorem therefore makes the outline readable.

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

For one part of a problem, write `problem: 2612.00009v1/UpperBound`. For several parts
of the same problem, name the parts separately:

        with:
          problem: 2612.00009v1
          parts: UpperBound,LowerBound

The files are compiled once. Each selected part must have its theorem and its explanation. Each part gets its
own result and certificate, and a part that fails does not affect the others. At most 20 parts may be named.

### Several problems in one repository

Put each solution in its own folder, with its own `Solution.lean`, `SOLUTION.md` and, if needed,
`Solution/`. Name the folder in the optional input `path`:

    jobs:
      certify:
        strategy:
          fail-fast: false
          matrix:
            include:
              - { problem: 2612.00001v1, path: stable-product }
              - { problem: 2612.00002v1, path: squares }
        permissions:
          contents: read
          id-token: write
        uses: ajthor/lean-controls-checker/.github/workflows/certify.yml@<approved commit>
        with:
          problem: ${{ matrix.problem }}
          path: ${{ matrix.path }}

1. `path` must be relative to the top level of the repository. Its parts must consist of letters, digits,
   `.`, `_` and `-`, and must not begin with `.` or `-`. It must not lead through a symbolic link.
2. Files outside the folder must not be imported.
3. A repository must hold at most one solution to each part of a problem.

Each problem gets its own result and certificate. A solution whose Lean files and explanation are
unchanged keeps its certificate and gets no new version.

Start the workflow by hand from the Actions tab. There is no key to set up. `id-token: write` lets GitHub sign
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

A pass is published with the abstract of your explanation. It certifies the Lean statement. Whether that settles the
original problem is for reviewers to say.
