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

Each part is judged on its own, also when one run covers several. The part decides two names in the solver's repository:

| Part | Theorem | Explanation |
|---|---|---|
| `Problem` | `solution` | `SOLUTION.md` |
| `UpperBound` | `solution_UpperBound` | `SOLUTION_UpperBound.md` |

### Problems that are not public yet

The author of a problem can have a solution checked before anybody else sees either. For this the
registry gives them the name `draft-` followed by 24 hex digits, with the version `v0`:
`draft-0123456789abcdef01234567v0`. It works in both addresses above, with the status `draft`, and in
results. The name cannot be guessed, and only the author gets it. Once the problem is open, the
name stops working (`409`) and the message gives the permanent number.

`status` is `review`, `open`, `superseded` or `withdrawn`. Only `open` takes solutions. A problem that
no editor has accepted yet is not public: the API answers 404.

## Results: checker to registry

`POST /api/results` with `Content-Type: application/json` and `Authorization: Bearer <token>`.
The body is at most 256 KiB:

    {
      "schema": 1,
      "kind": "certify",                     // or "recheck"
      "problem": "2612.00001v1",
      "part": "Problem",
      "problem_sha256": "<64 hex>",
      "repository": "owner/name",
      "path": "",                            // folder of the solution, "" for the top level
      "commit": "<40 hex>",
      "verdict": "disproved",                // proved | disproved | rejected | error
      "reason": null,                        // a code, for rejected and error
      "message": "",                         // one or two sentences for people
      "axioms": ["propext", "Classical.choice", "Quot.sound"],   // the permitted list
      "kernels": ["Lean default"],           // the kernels that accepted the proof
      "proof_sha256": "<64 hex>",            // null unless proved or disproved
      "proof_bytes": 123456,                 // likewise
      "source_sha256": "<64 hex>",           // the Lean files and the explanation, else null
      "about": {                             // what the solver says, else null
        "title": "...",                      // "" if not stated, like the other texts
        "authors": ["Ada Example"],
        "license": "Apache-2.0",
        "ai_use": "",
        "papers": ["arXiv:2612.01234"],
        "abstract": "The answer is no. ..."  // Markdown, at most 2000 characters
      },
      "steps": [                             // the main theorems of the proof, else null
        {
          "name": "solution",
          "uses": ["key_lemma"],             // other steps it rests on, from the checked proof
          "file": "Solution.lean",           // these three come from the source text, or are null
          "line": 12,
          "source": "theorem solution : ¬ CTRL0001.Problem",
          "doc": "Two matrices ..."         // the comment `/-- -/` above it, or null
        }
      ],
      "sandboxed": true,
      "checker": { "version": "0.2.0", "lean": "v4.37.1", "mathlib": "v4.37.1" }
    }

`path` is relative, at most 200 characters, and has no part that begins with `.` or `-`. File names in
`steps` are relative to it. `path` and `source_sha256` may be missing, as in results from older
checkers. That means the top level and an unknown hash.

`source_sha256` hashes the lines `<SHA-256>  <file name>` of the Lean files that `Solution.lean` needs
and of the explanation, in the order of their names. File names are relative to `path`.

`about` comes from `SOLUTION.md`. The file may begin with front matter between two lines `---`, a small
part of YAML. Every field is optional, and unknown fields are ignored. `abstract` is the field of that
name, or else the first paragraph. The full text and the Lean files are never sent.

`steps` holds the theorems that the front matter names under `steps`, at most 20. Otherwise it is an
outline of at most 12 theorems from any of the solver's files: those closest to the final theorem with
the most of the proof behind them, preferring theorems with a comment. The final theorem is always the
last one, and each theorem comes after those it uses. `uses` is computed from the exported proof, also through theorems that are not steps. `source` and `doc` are
at most 2000 characters each and only show readers what the file says.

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
3. Certification requires the checker's `certify.yml` in `job_workflow_ref` and an approved
   `job_workflow_sha`. A direct recheck uses the maintenance identity described below.
4. `runner_environment` is `github-hosted`.
5. For `certify`: `repository_visibility` is `public`, and `repository` and `sha` equal the body's
   `repository` and `commit`. For `recheck`: `repository` is the checker repository itself.
6. `jti` has not been used before.
7. `problem_sha256` matches the stored statement, and `part` is one of its parts. For `certify`, the problem version is `open`. A
   recheck may also be about a `superseded` or `withdrawn` version.
8. `sandboxed` is true.

Answers: `201` with `{"certificate": {...}}` for a
new certificate, `200` with the same body if this repository, commit, problem version and part
already have one, or if the solver's latest certificate for them has the same `source_sha256` and is
valid, `409` if the certificate of this commit is for another `path`, `202` with `{"recorded": true}` for `rejected` and `error`, which are never published,
`400` for a malformed body, `401` for steps 1 and 2, `403` for steps 3 to 5 and 8, `409` for steps
6 and 7, `503` if GitHub's keys cannot be read. A retry needs a new token. Errors are `{"error": {"code": "...", "message": "..."}}`.

### Results for a draft

The same checks apply to a `certify` result whose `problem` is a draft, with two differences. The
repository may be private. And the token's `actor_id` must be the GitHub account linked to the author
of the problem (`403` otherwise). The answer is `201`, or `200` for a repeated commit, with

    {"certificate": {"id": "CERT-...v1", "status": "held", ...}}

The registry holds the result privately. When an editor opens the problem with the same Lean text,
it becomes an ordinary certificate with this number and the time at which it was received. The
repository has to be public by then. A held result that is published more than seven days after
that gets the later time. A recheck is possible once the certificate is public.

### Rechecks

A recheck is matched to the certificate with the same problem version, part, repository, path
and commit.

| Result of the recheck | Answer | Effect |
|---|---|---|
| Same verdict | `200` | The certificate becomes `confirmed` |
| Opposite verdict | `200` | It is suspended |
| `rejected` | `202` | It is suspended |
| `error` | `202` | None |
| No such certificate | `409` | None |

Only an editor can lift a suspension. A later pass does not.

A maintainer can recheck any certificate. For a single random recheck,
`GET /api/certificates/random` returns `{"id": "CERT-...v1"}`, or `{"id": null}` if there is
none. A GitHub runner in the checker repository clones the
solver's repository at the certified commit, runs both stages again and discards everything but the
verdict. If the repository is gone, there is nothing to recheck and the certificate stays as it is.

### What the registry keeps

The result, its signed token, and nothing else. The explanation and the Lean files stay in the solver's
repository, which the registry links to. The exported proof can take hundreds of megabytes. It
is handed from one job to the next on GitHub and never sent to the registry. `proof_sha256` and
`proof_bytes` only describe the one that was judged.

`GET /api/certificates/{id}` returns the certificate as JSON. A recheck relies on its fields
`problem` (as in `2612.00001v1`), `part`, `repository`, `path` and `commit`.

## Local stand-in for GitHub

GitHub's tokens exist only on GitHub. For local work `lean-controls-site` holds a development
signing key and a script that signs a result file with the same claims. The registry accepts that key only when
`ENVIRONMENT` is `local`. It must be impossible to enable in any deployed configuration, and pages
show a banner while it is on. In local mode only, `sandboxed: false` is accepted too, because the
sandbox needs Linux.

## Batch certification and maintenance

The optional workflow input `parts` is a comma-separated subset (max 20) of a single problem
version's declared parts. Omit the /Part suffix when using it. Each part keeps its own explanation,
export, signature, result and certificate. A failure in one part does not cancel other verdicts.
The optional about fields `contribution`, `methods`, `scope`, `formalizers`, `archive` are
respectively a string, string array, string, string array and HTTPS link. Papers also accept
DOI, ISBN, HTTPS and plain bibliographic text. They are contributor claims.

Direct maintenance runs use the approved checker's workflow_ref and workflow_sha for
maintenance.yml and must originate in the checker repository. The body-bound authentication
is the same as for results.

A signed `POST /api/maintenance` with `{"task":"nightly"}` returns a plan such as
`{"queue":2,"certificates":["CERT-...v1","CERT-...v2"]}`. The queue count is the number
of available tasks, capped at ten. The sample contains at most five distinct certified
or confirmed certificate IDs chosen at random from those without a pending request.
A deferred retry remains a pending request. An empty plan starts no workers.
Each worker claims its queued task when it starts. The plan contains no submission text.
Workers exchange encrypted statements, encrypted verdicts and exported proofs by
artifact ID within the same run.

A signed POST to /api/maintenance with {"task":"next"} returns
a screened private submission (id, hash, source, namespace, parts, lean, mathlib), a pending
recheck (certificate, repository, commit), or null. POST a signed {"task":"statement","id":number,"hash":string,
"passed":boolean,"message":string} to record a validation. The hash binds the exact normalized
submission revision, Lean source, namespace, ordered target names and both toolchain releases. No private draft text
or key belongs in logs, inputs, or readable artifacts. The job that compiles a statement cannot obtain
a token: it receives the statement and returns the verdict as artifacts encrypted with a one-time key,
and a separate job takes the id and hash from the registry's own answer and reports. Rechecks still use POST /api/results.
A signed {"task":"unavailable","certificate":string} for a leased recheck records an
unreachable public commit and schedules another attempt after seven days. It leaves the
mathematical verdict untouched. Rate limits and transport errors are inconclusive.
