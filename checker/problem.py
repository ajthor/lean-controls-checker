import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

VERSION = "0.2.0"
AXIOMS = ["propext", "Classical.choice", "Quot.sound"]

# Constants the kernel treats specially. `lake comparator` requires both exports to contain them, so
# that nobody can swap in another definition of, say, addition. Same list as in Lake/CLI/Check.lean.
KERNEL_CONSTANTS = """
Quot Quot.mk Quot.lift Quot.ind Nat.add Nat.sub Nat.mul Nat.pow Nat.gcd Nat.div Nat.mod Nat.beq
Nat.ble Nat.land Nat.lor Nat.xor Nat.shiftLeft Nat.shiftRight String.ofList Char.ofNat List
eagerReduce Nat String String.mk Char optParam autoParam semiOutParam outParam
""".split()

PART = re.compile(r"[A-Z][A-Za-z0-9]{0,49}")
# `draft-` names a problem that its author has not published yet. The registry alone knows which.
PROBLEM_ID = re.compile(r"([0-9]{4}\.[0-9]{5}|draft-[0-9a-f]{24})(v[0-9]+(?:\.[0-9]+)?)"
                        rf"(?:/({PART.pattern}))?")
FILE_PART = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
LEAN_VERSION = re.compile(r"v[0-9]+\.[0-9]+\.[0-9]+(?:-rc[0-9]+)?")
# Relative, without `.` or `..`. No part may begin with a dot.
SOLUTION_PATH = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]*(?:/[A-Za-z0-9_][A-Za-z0-9._-]*)*")
MAX_PATH_CHARS = 200
MAX_FILES = 500
MAX_SOURCE_BYTES = 20 * 1024 * 1024
MAX_EXPLANATION_BYTES = 200 * 1024
MAX_ABSTRACT_CHARS = 2000
MAX_STEPS = 20
MAX_OUTLINE = 12
MAX_STEP_CHARS = 2000
REASONS = ["missing_file", "bad_explanation", "build_failed", "wrong_statement", "forbidden_axiom",
           "kernel_rejected", "out_of_time", "out_of_memory", "internal"]


class Rejected(Exception):
    """The submission breaks a rule. This says something about the submission."""

    def __init__(self, reason, message):
        super().__init__(message)
        self.reason = reason


class CheckerError(Exception):
    """The check could not finish. This says nothing about whether the proof is right."""

    def __init__(self, reason, message):
        super().__init__(message)
        self.reason = reason


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def tail(text, lines=30, limit=4000):
    return "\n".join(text.strip().splitlines()[-lines:])[-limit:]


# Problems


class Problem:
    """One part of a problem, from a directory holding `Problem.lean` and `problem.json`."""

    def __init__(self, directory, part=None):
        self.source = Path(directory).resolve() / "Problem.lean"
        info = json.loads((self.source.parent / "problem.json").read_text())
        self.name = f"{info['id']}{info['version']}"
        self.namespace = info["namespace"]
        self.lean = info["lean"]
        self.mathlib = info["mathlib"]
        if not PROBLEM_ID.fullmatch(self.name) or not FILE_PART.fullmatch(self.namespace):
            raise CheckerError("internal", "problem.json is malformed")
        if not LEAN_VERSION.fullmatch(self.lean):
            raise CheckerError("internal", "problem.json names no Lean release")
        parts = info.get("parts", ["Problem"])
        if not parts or not all(isinstance(p, str) and PART.fullmatch(p) for p in parts):
            raise CheckerError("internal", "problem.json has a malformed list of parts")
        part = part or info.get("part")  # `fetch` leaves the chosen part there.
        if part is None and len(parts) == 1:
            part = parts[0]
        if part not in parts:
            raise CheckerError("internal", (f"{self.name} has no part {part}" if part else
                               f"{self.name} has several parts, so name one") + ". Its parts are "
                               + ", ".join(f"{self.name}/{p}" for p in parts))
        self.part = part
        suffix = "" if part == "Problem" else f"_{part}"
        self.label = self.name if part == "Problem" else f"{self.name}/{part}"
        self.statement = f"{self.namespace}.{part}"
        self.theorem = f"solution{suffix}"
        self.explanation = f"SOLUTION{suffix}.md"
        self.sha256 = sha256(self.source)
        if info.get("sha256", self.sha256) != self.sha256:
            raise CheckerError("internal", "Problem.lean does not match the hash in problem.json")


def fetch(registry, name, out):
    match = PROBLEM_ID.fullmatch(name)
    if not match:
        raise CheckerError("internal", f"not a problem ID: {name!r}. Expected, e.g., 2612.00001v1 "
                           "or 2612.00001v1/PartName")
    url = f"{registry.rstrip('/')}/api/problems/{match[1]}{match[2]}"
    scheme, host = urllib.parse.urlparse(url)[:2]
    if scheme != "https" and host.split(":")[0] not in ("localhost", "127.0.0.1"):
        raise CheckerError("internal", "the registry address must use https")
    out.mkdir(parents=True, exist_ok=True)
    for address, file in [(url, "problem.json"), (url + "/Problem.lean", "Problem.lean")]:
        request = urllib.request.Request(address, headers={"User-Agent": f"checker/{VERSION}"})
        with urllib.request.urlopen(request, timeout=60) as answer:
            (out / file).write_bytes(answer.read(5 * 1024 * 1024))
    info = json.loads((out / "problem.json").read_text())
    if (info["id"], info["version"]) != match.group(1, 2) or "sha256" not in info:
        raise CheckerError("internal", "the registry answered with a different problem")
    problem = Problem(out, match[3])
    # Later stages read the folder only.
    (out / "problem.json").write_text(json.dumps({**info, "part": problem.part}, indent=2) + "\n")
    return problem


# Running Lean


class Lean:
    """One Lean release together with a workspace that holds compiled Mathlib."""

    def __init__(self, problem, workspace, timeout):
        elan = Path(os.environ.get("ELAN_HOME", Path.home() / ".elan"))
        self.prefix = elan / "toolchains" / f"leanprover--lean4---{problem.lean}"
        self.bin = self.prefix / "bin"
        self.timeout = timeout
        if not (self.bin / "leanexport").exists():
            raise CheckerError("internal", f"Lean {problem.lean} is not installed. Run: elan "
                               f"toolchain install leanprover/lean4:{problem.lean}")
        workspace = Path(workspace).resolve()
        manifest = json.loads((workspace / "lake-manifest.json").read_text())
        revs = {p["name"]: p.get("inputRev") for p in manifest["packages"]}
        if revs.get("mathlib") != problem.mathlib:
            raise CheckerError("internal", f"{workspace} has Mathlib {revs.get('mathlib')}, but the "
                               f"problem needs {problem.mathlib}")
        # Only the packages, never the workspace's own library.
        self.packages = [workspace / ".lake/packages" / name / ".lake/build/lib/lean"
                         for name in sorted(revs)]

    def run(self, tool, args, cwd, path=(), stdout=None):
        env = {
            "PATH": f"{self.bin}:/usr/bin:/bin",
            "HOME": str(cwd),
            "LEAN_PATH": ":".join(map(str, [*self.packages, *path])),
            "LEAN_ABORT_ON_PANIC": "1",
        }
        command = [str(self.bin / tool), *map(str, args)]
        if getattr(self, "isolated", False) and tool != "lake":
            # Only the temporary project is writable. Expose no credentials, network or home.
            mounts = []
            for directory in ["/usr", "/bin", "/lib", "/lib64", self.prefix, *self.packages]:
                if Path(directory).exists():
                    mounts.extend(["--ro-bind", str(directory), str(directory)])
            command = ["bwrap", "--unshare-all", "--die-with-parent", "--new-session",
                       "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", *mounts,
                       "--bind", str(cwd), str(cwd), "--chdir", str(cwd), "--", *command]
        try:
            done = subprocess.run(command, cwd=cwd, env=env,
                                  stdin=subprocess.DEVNULL, stdout=stdout or subprocess.PIPE,
                                  stderr=subprocess.PIPE, timeout=self.timeout)
        except subprocess.TimeoutExpired:
            raise CheckerError("out_of_time", f"{tool} ran for more than {self.timeout} seconds")
        done.text = ((done.stdout or b"") + done.stderr).decode("utf-8", "replace")
        if done.returncode in (-9, 137) or "out of memory" in done.text:
            raise CheckerError("out_of_memory", f"{tool} ran out of memory")
        return done

    def compile(self, source, root):
        return self.run("lean", ["-o", source.with_suffix(".olean"), source.relative_to(root)],
                        cwd=root, path=[root])

    def export(self, module, theorem, root, target):
        with open(target, "wb") as f:
            return self.run("leanexport",
                            [module, "--", theorem, *AXIOMS, *KERNEL_CONSTANTS],
                            cwd=root, path=[root], stdout=f)


def without_comments(text):
    """The same text with comments blanked out, so that positions and lines stay the same. Comments
    nest in Lean, so this is done by hand."""
    code, depth, i = [], 0, 0
    while i < len(text):
        pair = text[i:i + 2]
        if pair == "/-":
            depth, width = depth + 1, 2
        elif pair == "-/" and depth:
            depth, width = depth - 1, 2
        elif pair == "--" and not depth:
            width = (text.find("\n", i) if "\n" in text[i:] else len(text)) - i
        else:
            code.append(text[i] if not depth or text[i] == "\n" else " ")
            i += 1
            continue
        code.append(" " * width)
        i += width
    return "".join(code)


def imports(text):
    """The modules a file imports."""
    return re.findall(r"^\s*(?:public\s+)?(?:meta\s+)?import\s+(?:all\s+)?([^\s]+)",
                      without_comments(text), re.M)


# Stage: build


def solution_folder(solution, path=""):
    """The folder in the solver's repository that holds Solution.lean. The top level by default."""
    if not path:
        return Path(solution)
    if len(path) > MAX_PATH_CHARS or not SOLUTION_PATH.fullmatch(path):
        raise CheckerError("internal", f"Invalid path: {path!r}. Give a folder relative to the top "
                           "level of the repository, such as proofs/stability.")
    folder = Path(solution)
    for part in path.split("/"):
        folder = folder / part
        if folder.is_symlink() or not folder.is_dir():
            raise CheckerError("internal", f"The repository has no folder {path}.")
    return folder


def solver_files(solution):
    """The solver's Lean files in the order they must be compiled."""
    main = solution / "Solution.lean"
    if main.is_symlink() or not main.is_file():
        raise Rejected("missing_file", "Solution.lean was not found.")
    files, size = {"Solution": main}, main.stat().st_size
    folder = solution / "Solution"
    if folder.is_symlink():
        raise Rejected("missing_file", "Solution/ must be a folder, not a link.")
    for path in sorted(folder.rglob("*")) if folder.is_dir() else []:
        if path.is_symlink():
            raise Rejected("missing_file", f"{path.relative_to(solution)} is a link. Links are "
                           "not followed.")
        if path.suffix != ".lean" or not path.is_file():
            continue
        parts = path.relative_to(solution).with_suffix("").parts
        if not all(FILE_PART.fullmatch(part) for part in parts):
            raise Rejected("missing_file", f"{path.relative_to(solution)}: use only letters, "
                           "digits and underscores in file names.")
        files[".".join(parts)] = path
        size += path.stat().st_size
    if len(files) > MAX_FILES or size > MAX_SOURCE_BYTES:
        raise Rejected("missing_file", f"At most {MAX_FILES} Lean files and "
                       f"{MAX_SOURCE_BYTES >> 20} MB of source are accepted.")
    order, visiting = [], set()

    def visit(module):
        if module in order:
            return
        if module in visiting:
            raise Rejected("build_failed", f"{module} imports itself through other files.")
        visiting.add(module)
        for needed in imports(files[module].read_text("utf-8", "replace")):
            if needed in files:
                visit(needed)
        order.append(module)

    sys.setrecursionlimit(10000)
    visit("Solution")  # Files that Solution.lean does not need are left out.
    return [(module, files[module]) for module in order]


def mathlib_modules(problem, solution):
    files = [problem.source]
    if solution:
        try:
            files += [path for _, path in solver_files(Path(solution).resolve())]
        except Rejected:
            pass  # `build` reports it.
    found = {m for f in files for m in imports(f.read_text("utf-8", "replace"))}
    return sorted(m for m in found if m.split(".")[0] == "Mathlib"
                  and all(FILE_PART.fullmatch(part) for part in m.split(".")))
