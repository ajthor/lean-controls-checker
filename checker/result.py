"""Translate checked evidence into one registry result per part."""
import json
from .problem import AXIOMS, VERSION, REASONS, Rejected, CheckerError, sha256
from .describe import describe, source_digest
from .verify import judge_proof

def judge(problem, solution, built, lean, out, kind, repository, commit, every_kernel, sandbox,
          path=""):
    result = {
        "schema": 1, "kind": kind, "problem": problem.name, "part": problem.part,
        "problem_sha256": problem.sha256,
        "repository": repository, "path": path, "commit": commit, "source_sha256": None,
        "verdict": "error", "reason": "internal",
        "message": "", "axioms": AXIOMS, "kernels": [], "proof_sha256": None,
        "proof_bytes": None, "about": None, "steps": None,
        "sandboxed": bool(sandbox),
        "checker": {"version": VERSION, "lean": problem.lean, "mathlib": problem.mathlib},
    }
    proof, failure = built / "proof.ndjson", built / "failure.json"
    try:
        if failure.exists():
            # Written next to untrusted code, so it can only ever make things worse for the solver.
            try:
                told = json.loads(failure.read_text())
                kind_of = {"rejected": Rejected, "error": CheckerError}[told["verdict"]]
                reason, message = str(told["reason"]), str(told["message"])
            except (ValueError, KeyError, TypeError):
                raise CheckerError("internal", "The build stage left an unreadable report.")
            raise kind_of(reason if reason in REASONS else "internal", message)
        if not proof.is_file():
            raise CheckerError("internal", "The build stage left no proof.")
        verdict, kernels, sandboxed = judge_proof(problem, proof, lean, every_kernel, sandbox)
        if kind == "certify":
            result["about"], result["steps"] = describe(problem, solution, proof)
            result["source_sha256"] = source_digest(solution, problem.explanation)
        result.update(verdict=verdict, reason=None, kernels=kernels, sandboxed=sandboxed,
                      proof_sha256=sha256(proof), proof_bytes=proof.stat().st_size)
    except Rejected as e:
        result.update(verdict="rejected", reason=e.reason, message=str(e)[:4000])
    except CheckerError as e:
        result.update(verdict="error", reason=e.reason, message=str(e)[:4000])
    # The reader's guide is optional. Never drop a decision because a graph is too large.
    if len(json.dumps(result, ensure_ascii=False).encode()) > 230 * 1024:
        result["steps"] = []
    (out / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n",
                                     "utf-8")
    return result
