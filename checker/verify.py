"""Compile on the builder. On a fresh runner judge only the exported data."""
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

from .problem import AXIOMS, CheckerError, Rejected, imports, solver_files, tail

def build(problem, solution, lean, out, batch=None):
    """Compiles untrusted code. Nothing this writes is trusted later on."""
    solution = Path(solution).resolve()
    with tempfile.TemporaryDirectory(prefix="checker-build-") as tmp:
        root = Path(tmp).resolve()
        files = solver_files(solution)
        shutil.copyfile(problem.source, root / "Problem.lean")
        todo = [("Problem", root / "Problem.lean")]
        for module, source in files:
            target = root / (module.replace(".", "/") + ".lean")
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            todo.append((module, target))
            if "Mathlib" in imports(source.read_text("utf-8", "replace")):
                print(f"note: {module} imports all of Mathlib. Naming the parts it needs makes "
                      "the check smaller and faster.", file=sys.stderr)
        for module, target in todo:
            done = lean.compile(target, root)
            if done.returncode and module == "Problem":
                raise CheckerError("internal", f"The registry's Problem.lean does not compile.\n"
                                   + tail(done.text))
            if done.returncode:
                raise Rejected("build_failed", f"{module} does not compile.\n{tail(done.text)}")
        for target in batch or [problem]:
            dest = out / target.part if batch else out
            dest.mkdir(exist_ok=True)
            for filename in ("failure.json", "proof.ndjson"):
                (dest / filename).unlink(missing_ok=True)
            try:
                done = lean.export("Solution", target.theorem, root, dest / "proof.ndjson")
                if done.returncode:
                    raise Rejected("wrong_statement", f"Cannot export {target.theorem}. {tail(done.text, 5)}")
            except (Rejected, CheckerError) as exc:
                (dest / "failure.json").write_text(json.dumps({
                    "verdict": "rejected" if isinstance(exc, Rejected) else "error",
                    "reason": exc.reason, "message": str(exc)}))


# Stage: judge


def challenge(problem, lean, claim, root):
    """Exports what the solution has to match: its theorem with the right statement, unproved."""
    root.mkdir()
    shutil.copyfile(problem.source, root / "Problem.lean")
    statement = problem.statement if claim == "proved" else f"¬ {problem.statement}"
    (root / "Challenge.lean").write_text(
        f"import Problem\n\ntheorem {problem.theorem} : {statement} := sorry\n", "utf-8")
    for name in ["Problem", "Challenge"]:
        done = lean.compile(root / f"{name}.lean", root)
        if done.returncode:
            raise CheckerError("internal", f"{name}.lean does not compile.\n{tail(done.text)}")
    done = lean.export("Challenge", problem.theorem, root, root / "challenge.ndjson")
    if done.returncode:
        raise CheckerError("internal", f"Could not export the problem.\n{tail(done.text)}")
    return root / "challenge.ndjson"


def compare(problem, challenge_file, proof, lean, root, every_kernel, sandbox):
    (root / "comparator.json").write_text(json.dumps({
        "challenge_module": "Challenge",
        "solution_module": "Solution",
        "theorem_names": [problem.theorem],
        "permitted_axioms": AXIOMS,
    }))
    (root / "lakefile.toml").write_text('name = "judge"\n')
    (root / "lake-manifest.json").write_text(json.dumps({
        "version": "1.1.0", "packagesDir": ".lake/packages", "packages": [], "name": "judge",
        "lakeDir": ".lake"}))
    args = ["comparator", "--json", "--challenge-from-export", challenge_file,
            "--solution-from-export", proof]
    if every_kernel:
        args.append("--paranoid")
    if not sandbox:
        args.append("--inadvisably-no-sandbox")
    done = lean.run("lake", args, cwd=root)
    try:
        answer = json.loads(done.stdout)
        report = answer["report"]
    except (ValueError, KeyError):
        raise CheckerError("internal", f"lake comparator gave no report.\n{tail(done.text)}")
    if (answer["judgement"] == "accepted") != (done.returncode == 0):
        raise CheckerError("internal", "lake comparator contradicts itself")
    return answer, report


def step_text(step):
    output = step["output"]
    if "str" in output:
        return output["str"]["string"]
    return tail(output["proc"]["stdout"] + output["proc"]["stderr"], 5)


def judge_proof(problem, proof, lean, every_kernel, sandbox):
    """Returns (verdict, kernels, sandboxed), or raises."""
    with tempfile.TemporaryDirectory(prefix="checker-judge-") as tmp:
        tmp = Path(tmp).resolve()
        lean.isolated = sandbox
        mismatch = ""
        for claim in ["proved", "disproved"]:
            root = tmp / claim
            answer, report = compare(problem, challenge(problem, lean, claim, root), proof, lean,
                                     root, every_kernel, sandbox)
            if report["compare_statements"]["judgement"] != "success":
                mismatch = step_text(report["compare_statements"])
                continue
            if report["check_axioms"]["judgement"] != "success":
                raise Rejected("forbidden_axiom", "The proof uses `sorry` or an axiom that is not "
                               "allowed: " + step_text(report["check_axioms"]))
            kernels = report["kernel_reports"]
            failed = {k: step_text(v) for k, v in kernels.items() if v["judgement"] != "success"}
            if failed:
                text = "; ".join(f"{k}: {v}" for k, v in failed.items())
                crash = re.search(r"exited with (\d+)", text)
                if crash and int(crash[1]) >= 128:
                    raise CheckerError("out_of_memory" if int(crash[1]) == 137 else "internal",
                                       f"A kernel stopped before finishing. {text}")
                raise Rejected("kernel_rejected", f"Not every kernel accepts the proof. {text}")
            if answer["judgement"] != "accepted" or not kernels:
                raise CheckerError("internal", "lake comparator accepted nothing")
            return claim, sorted(kernels), answer["sandboxed"]
        raise Rejected("wrong_statement", f"`{problem.theorem}` states neither "
                       f"{problem.statement} nor its negation. {mismatch}")


def run_build(problem, args, lean, out, batch=None):
    (out / "failure.json").unlink(missing_ok=True)
    (out / "proof.ndjson").unlink(missing_ok=True)
    try:
        build(problem, args.solution, lean, out, batch)
    except (Rejected, CheckerError) as e:
        verdict = "rejected" if isinstance(e, Rejected) else "error"
        (out / "failure.json").write_text(json.dumps(
            {"verdict": verdict, "reason": e.reason, "message": str(e)}))
        (out / "proof.ndjson").unlink(missing_ok=True)
