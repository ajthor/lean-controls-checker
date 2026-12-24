"""One build for independent results. The judge derives the part list from trusted inputs."""
import tempfile

from .problem import Problem, CheckerError, PART
from .result import judge
from .verify import run_build


def requested(parts):
    names = [item.strip() for item in parts.split(",")]
    if (len(names) > 20 or len(set(names)) != len(names) or
            not all(PART.fullmatch(p) for p in names)):
        raise CheckerError("internal", "Choose 1–20 distinct part names, separated by commas.")
    return names


def batch_main(args, problem, lean, out):
    problems = [Problem(problem.source.parent, p) for p in requested(args.parts)]
    if args.command == "build":
        run_build(problem, args, lean, out, problems)
        return 0
    if args.command == "check":
        with tempfile.TemporaryDirectory() as tmp:
            from pathlib import Path
            args.built = Path(tmp)
            run_build(problem, args, lean, args.built, problems)
            return judge_all(problems, args, lean, out)
    return judge_all(problems, args, lean, out)


def judge_all(problems, args, lean, out):
    # The comparator runs in a fresh directory. Resolve the runner's artifact path before changing cwd.
    artifacts = args.built.resolve()
    status = 0
    for part in problems:
        dest = out / part.part
        dest.mkdir(exist_ok=True)
        (dest / "result.json").unlink(missing_ok=True)
        built = artifacts if (artifacts / "failure.json").exists() else artifacts / part.part
        try:
            result = judge(part, args.solution, built, lean, dest, args.kind,
                           args.repository or "local/unpublished", args.commit or "0" * 40,
                           args.every_kernel, not args.no_sandbox, args.path)
            print(part.label, result["verdict"], result["message"])
            status = max(status, {"rejected": 1, "error": 2}.get(result["verdict"], 0))
        except (OSError, ValueError, CheckerError) as error:
            print(part.label, "error", error)
            status = 2
    return status
