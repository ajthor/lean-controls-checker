#!/usr/bin/env python3
"""Checks a Lean solution to a registered problem.

The work is split into stages so that the solver's code never runs next to the part that decides.

    fetch   download a problem from the registry and check its hash
    imports list the parts of Mathlib that are needed, without running anything
    build   compile the solver's files and export the proof as plain data (runs untrusted code)
    judge   decide from that data alone (never loads anything the solver compiled)
    check   all of these in a row, for use on your own computer

`judge` hands the decision to `lake comparator`, which ships with Lean. It compares the statement,
checks the axioms and replays the proof in Lean's kernel. This file only prepares its input and
translates its report. It uses nothing outside Python's standard library.
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from checker.problem import CheckerError, Lean, Problem, fetch, mathlib_modules, solution_folder
from checker.verify import run_build
from checker.result import judge
from checker.statement import statement_main
from checker.batch import batch_main, requested

def git(solution, *args):
    done = subprocess.run(["git", "-C", str(solution), *args], capture_output=True, text=True)
    return done.stdout.strip() if done.returncode == 0 else ""


def main():
    if sys.argv[1:2] == ["statement"]:
        return statement_main()
    parser = argparse.ArgumentParser(prog="checker", description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)

    def command(name, text, output=True):
        sub = commands.add_parser(name, help=text)
        sub.add_argument("--problem", required=True,
                         help="a problem ID such as 2612.00001v1 or 2612.00001v1/PartName, or a "
                         "folder with Problem.lean and problem.json")
        sub.add_argument("--parts", help="comma-separated target names to compile together")
        sub.add_argument("--part", help="which part to check, if --problem is a folder")
        sub.add_argument("--registry", default=os.environ.get("CHECKER_REGISTRY", ""),
                         help="address of the registry, needed for a problem ID")
        if output:
            sub.add_argument("--out", type=Path, required=True, help="folder for the output")
        return sub

    command("fetch", "download a problem and check its hash")
    listing = command("imports", "list the parts of Mathlib that are needed", output=False)
    path = {"default": "", "help": "folder with Solution.lean, relative to the repository. The "
            "top level by default"}
    listing.add_argument("--solution", type=Path, help="the solver's repository")
    listing.add_argument("--path", **path)
    subs = {name: command(name, text) for name, text in [
        ("build", "compile a solution and export its proof (runs untrusted code)"),
        ("judge", "decide from an exported proof"),
        ("check", "build, then judge")]}
    for name, sub in subs.items():
        sub.add_argument("--solution", type=Path, required=name != "judge",
                         help="the solver's repository")
        sub.add_argument("--path", **path)
        sub.add_argument("--workspace", default=os.environ.get("CHECKER_WORKSPACE", "workspace"),
                         help="Lake project with compiled Mathlib")
        sub.add_argument("--timeout", type=int, default=3600, help="seconds for each Lean process")
    for name in ["judge", "check"]:
        sub = subs[name]
        sub.add_argument("--kind", choices=["certify", "recheck"], default="certify")
        sub.add_argument("--repository", help="owner/name, for the result")
        sub.add_argument("--commit", help="full commit hash, for the result")
        sub.add_argument("--every-kernel", action="store_true",
                         help="also use the other kernels that come with Lean")
        sub.add_argument("--no-sandbox", action="store_true",
                         help="needed on macOS. A registry does not accept such a result")
    subs["judge"].add_argument("--built", type=Path, required=True, help="output of `build`")
    args = parser.parse_args()

    if getattr(args, "path", "") and args.solution:
        try:
            args.solution = solution_folder(args.solution, args.path)
        except CheckerError as error:
            parser.error(str(error))
    if args.parts:
        if args.part or args.command == "imports" or getattr(args, "kind", "") == "recheck":
            parser.error("--parts is for certification only, without --part")
        try:
            args.part = requested(args.parts)[0]
        except CheckerError as error:
            parser.error(str(error))
    if args.command == "imports":
        print("\n".join(mathlib_modules(Problem(args.problem, args.part), args.solution)))
        return 0
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    try:
        if (Path(args.problem) / "Problem.lean").is_file():
            problem = Problem(args.problem, args.part)
        else:
            target = args.problem + "/" + args.part if args.parts else args.problem
            problem = fetch(args.registry, target,
                            out if args.command == "fetch" else out / "problem")
        if args.command == "fetch":
            print(f"{problem.label} {problem.sha256}")
            return 0
        lean = Lean(problem, args.workspace, args.timeout)
        if args.command != "build" and args.kind == "certify" and not args.solution:
            parser.error("--solution is needed to read SOLUTION.md")
        if args.parts:
            if args.command == "check" and not args.commit:
                args.commit = git(args.solution, "rev-parse", "HEAD")
            return batch_main(args, problem, lean, out)
        if args.command in ("build", "check"):
            run_build(problem, args, lean, out)
        if args.command == "build":
            return 0
        repository = args.repository or "local/unpublished"
        commit = args.commit or git(args.solution or ".", "rev-parse", "HEAD") or "0" * 40
        result = judge(problem, args.solution, args.built.resolve() if args.command == "judge"
                       else out, lean, out, args.kind, repository, commit, args.every_kernel,
                       not args.no_sandbox, args.path)
        if args.command == "check":
            (out / "proof.ndjson").unlink(missing_ok=True)   # can be hundreds of MB
    except (CheckerError, OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(f"{problem.label}: {result['verdict']}"
          + (f" ({result['reason']})" if result["reason"] else ""))
    if result["message"]:
        print(result["message"])
    return {"proved": 0, "disproved": 0, "rejected": 1}.get(result["verdict"], 2)


if __name__ == "__main__":
    sys.exit(main())
