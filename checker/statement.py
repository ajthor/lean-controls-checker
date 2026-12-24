"""Validate proposition signatures in a separate module, without supplying a proof."""
import argparse
import os
import re
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

from .problem import AXIOMS, CheckerError, FILE_PART, Lean, PART, without_comments


def inspect(source, targets=None, namespace=None):
    code = without_comments(source)
    match = re.search(r"(?m)^namespace[ \t]+(\w+)[ \t]*$", code)
    if not match or not FILE_PART.fullmatch(match[1]) or namespace and namespace != match[1]:
        raise ValueError("Use one named namespace matching the submitted namespace.")
    blocked = re.search(r"(?<![\w.])(sorry|admit|axiom|unsafe|native_decide|implemented_by|"
                        r"extern|run_cmd|run_tac|run_meta|(?:builtin_)?initialize|macro|macro_rules|"
                        r"elab|elab_rules|by_elab|syntax|declare_syntax_cat|simproc|#eval)(?!\w)", code)
    if blocked:
        raise ValueError(f"Remove {blocked[1]} on line {code[:blocked.start()].count(chr(10))+1}.")
    names = re.findall(r"(?m)^[ \t]*(?:noncomputable\s+)?def\s+(\w+)\s*:\s*Prop\b", code)
    if not targets:
        targets = ["Problem"] if "Problem" in names else [n for n in names if PART.fullmatch(n)]
    if (not targets or len(targets) > 20 or len(set(targets)) != len(targets)
            or (len(targets) == 1) != ("Problem" in targets)
            or not all(PART.fullmatch(n) and n in names for n in targets)):
        raise ValueError("Define Problem : Prop or name two or more distinct proposition parts.")
    return match[1], targets


def validate(source, workspace, targets=None, namespace=None, release=None, isolated=False):
    namespace, targets = inspect(source, targets, namespace)
    release = release or os.environ.get("CHECKER_RELEASE", "v4.37.1")
    lean = Lean(SimpleNamespace(lean=release, mathlib=release), workspace, 180)
    lean.isolated = isolated
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        path = root / "Problem.lean"
        path.write_text(source)
        compiled = lean.compile(path, root)
        if compiled.returncode:
            raise ValueError(compiled.text[:3000])
        names = [f"{namespace}.{n}" for n in targets]
        probe = root / "Targets.lean"
        probe.write_text("import Problem\n" + "".join(
            f"example : Prop := {name}\n#print axioms {name}\n" for name in names))
        done = lean.compile(probe, root)
        if done.returncode:
            raise ValueError(done.text[:3000])
        for name in names:
            line = re.search(r"'" + re.escape(name) + r"' (does not depend on any axioms|"
                             r"depends on axioms: \[([^\]]*)\])", done.text)
            if not line or line[2] and set(re.split(r",\s*", line[2])) - set(AXIOMS):
                raise ValueError(f"Could not establish permitted dependencies for {name}.")
    return names


def statement_main():
    parser = argparse.ArgumentParser(prog="checker statement")
    parser.add_argument("--problem", type=Path, required=True)
    parser.add_argument("--parts", help="comma-separated names of the target propositions")
    parser.add_argument("--workspace", default=os.environ.get("CHECKER_WORKSPACE", "."))
    args = parser.parse_args(sys.argv[2:])
    try:
        names = validate(args.problem.read_text(), args.workspace,
                         [n.strip() for n in args.parts.split(",")] if args.parts else None)
        print("Compiled and checked proposition signatures:", ", ".join(names))
        return 0
    except (OSError, ValueError, CheckerError) as exc:
        print(f"Statement validation failed: {exc}", file=sys.stderr)
        return 1
