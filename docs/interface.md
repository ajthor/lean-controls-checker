# Interface between the checker and the registry

The `lean-controls-checker` repository produces results. The `lean-controls-site` repository (the
registry) serves problems and accepts results. This file is the only thing they share. Change it
here first, then in both.

## Problems: registry to checker

`GET /api/problems/{id}{version}` returns JSON. `{id}` is like `2612.00001` and `{version}` is like
`v1` or `v2.1`.

    {
      "schema": 1,
      "id": "2612.00001",
      "version": "v1",
      "namespace": "CTRL0001",
      "parts": ["Problem"],
      "status": "open",
      "lean": "v4.37.1",
      "mathlib": "v4.37.1",
      "sha256": "<lowercase hex SHA-256 of the exact bytes of Problem.lean>"
    }

`GET /api/problems/{id}/{version}/Problem.lean` returns those exact bytes as
`text/plain; charset=utf-8`. The checker refuses the file if its hash differs.

`parts` names the propositions in the namespace that can be solved, in order. A problem with a single
question has the one part `Problem`. A problem with several has a name for each, such as
`["UpperBound", "Attained"]`, and none is called `Problem`. A name is a capital letter followed by at
most 49 letters and digits. A part is written `2612.00001v1/UpperBound`. The `/Problem` of a single
question can be left out.

One run of the checker settles one part. The part decides two names in the solver's repository:

| Part | Theorem | Explanation |
|---|---|---|
| `Problem` | `solution` | `SOLUTION.md` |
| `UpperBound` | `solution_UpperBound` | `SOLUTION_UpperBound.md` |

`status` is `submitted`, `review`, `open`, `superseded` or `withdrawn`. Only `open` takes solutions.
A problem that has not been admitted by an editor (`submitted`) is not public: the API answers 404.

## Results: checker to registry

`POST /api/results` with `Content-Type: application/json` and `Authorization: Bearer <token>`.
The body is at most 1 MiB:

    {
      "schema": 1,
      "kind": "certify",                     // or "recheck"
      "problem": "2612.00001v1",
      "part": "Problem",
      "problem_sha256": "<64 hex>",
      "repository": "owner/name",
      "commit": "<40 hex>",
      "verdict": "disproved",                // proved | disproved | rejected | error
      "reason": null,                        // a code, for rejected and error
      "message": "",                         // one or two sentences for people
      "axioms": ["propext", "Classical.choice", "Quot.sound"],   // the permitted list
      "kernels": ["Lean default"],           // the kernels that accepted the proof
      "proof_sha256": "<64 hex>",            // null unless proved or disproved
      "proof_bytes": 123456,                 // likewise
      "explanation": "# ...",                // the solver's text, at most 200 KiB, else null
      "steps": [                             // the theorems named under Key steps, else null
        {
          "name": "solution",
          "uses": ["key_lemma"],             // other steps it rests on, from the checked proof
          "file": "Solution.lean",           // these three come from the source text, or are null
          "line": 12,
          "source": "theorem solution : ¬ CTRL0001.Problem"
        }
      ],
      "solution": "import Problem\n...",     // the text of Solution.lean, else null
      "sandboxed": true,
      "checker": { "version": "0.1.0", "lean": "v4.37.1", "mathlib": "v4.37.1" }
    }

`steps` has at most 50 entries in the author's order and always includes the final theorem. `uses`
is computed from the exported proof, also through theorems that are not steps. `source` is at most
4000 characters and only shows readers what the file says. So does `solution`, which is null if the
file is over 200 KiB.

Reason codes: `missing_file`, `bad_explanation`, `build_failed`, `wrong_statement`,
`forbidden_axiom`, `kernel_rejected`, `out_of_time`, `out_of_memory`, `internal`.
The last three go with the verdict `error`: they say nothing about whether the proof is right.

### The token

An OpenID Connect token from GitHub Actions (RS256, issuer
`https://token.actions.githubusercontent.com`). Its audience is

    lean-registry:<lowercase hex SHA-256 of the exact request body>

which ties the token to this result. The registry must check, in this order, and refuse otherwise:

1. The signature, against GitHub's published keys, and `iss`, `exp`, `nbf`. Accept only RS256.
2. `aud` equals the value above, computed from the raw body bytes received.
3. `job_workflow_ref` names the checker's `certify.yml` (or `recheck.yml` when `kind` is
   `recheck`) in the checker repository, and `job_workflow_sha` is on the registry's list of
   approved versions.
4. `runner_environment` is `github-hosted`.
5. For `certify`: `repository_visibility` is `public`, and `repository` and `sha` equal the body's
   `repository` and `commit`. For `recheck`: `repository` is the checker repository itself.
6. `jti` has not been used before.
7. `problem_sha256` matches the stored statement, and `part` is one of its parts. For `certify`, the problem version is `open`. A
   recheck may also be about a `superseded` or `withdrawn` version.
8. `sandboxed` is true.

Answers: `201` with `{"certificate": {...}, "proof_upload": "/api/certificates/{id}/proof"}` for a
new certificate, `200` with the same body if this repository, commit, problem version and part
already have one, `202` with `{"recorded": true}` for `rejected` and `error`, which are never published,
`400` for a malformed body, `401` for steps 1 and 2, `403` for steps 3 to 5 and 8, `409` for steps
6 and 7, `503` if GitHub's keys cannot be read. A retry needs a new token. Errors are `{"error": {"code": "...", "message": "..."}}`.

### Rechecks

A recheck is matched to the certificate with the same problem version, part, repository
and commit.

| Result of the recheck | Answer | Effect |
|---|---|---|
| Same verdict, same `proof_sha256` | `200` | The certificate becomes `confirmed` |
| Opposite verdict | `200` | It is suspended |
| `rejected` | `202` | It is suspended |
| `error` | `202` | None |
| No such certificate, or another proof | `409` | None |

Only an editor can lift a suspension. A later pass does not.

### The proof

`PUT /api/certificates/{id}/proof` with the exported proof, gzipped. No token is needed: the
registry decompresses it as a stream and refuses anything whose SHA-256 is not the certificate's
`proof_sha256` or whose length is not `proof_bytes`. It is stored once and never replaced.
`GET` on the same address returns it.

`GET /api/certificates/{id}` returns the certificate as JSON. A recheck relies on its fields
`problem` (as in `2612.00001v1`), `part`, `repository`, `commit` and `proof_sha256`.

## Local stand-in for GitHub

GitHub's tokens exist only on GitHub. For local work `lean-controls-site` holds a development
signing key and a script that signs a result file with the same claims. The registry accepts that key only when
`ENVIRONMENT` is `local`. It must be impossible to enable in any deployed configuration, and pages
show a banner while it is on. In local mode only, `sandboxed: false` is accepted too, because the
sandbox needs Linux.
