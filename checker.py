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
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

VERSION = "0.1.0"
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
MAX_FILES = 500
MAX_SOURCE_BYTES = 20 * 1024 * 1024
MAX_EXPLANATION_BYTES = 200 * 1024
MAX_ABSTRACT_CHARS = 2000
MAX_STEPS = 20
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
        try:
            done = subprocess.run([str(self.bin / tool), *map(str, args)], cwd=cwd, env=env,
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


def solver_files(solution):
    """The solver's Lean files in the order they must be compiled."""
    main = solution / "Solution.lean"
    if main.is_symlink() or not main.is_file():
        raise Rejected("missing_file", "There is no Solution.lean at the top of the repository.")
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


def build(problem, solution, lean, out):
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
        done = lean.export("Solution", problem.theorem, root, out / "proof.ndjson")
        if done.returncode:
            raise Rejected("wrong_statement", f"Could not export a theorem named "
                           f"`{problem.theorem}`.\n" + tail(done.text, 5))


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


def read_export(proof, steps):
    """Which of `steps` are theorems in the export, and which other steps each one rests on, directly
    or through theorems that are not steps. The export lists everything before it is used, so one
    pass is enough. Each expression and declaration gets a set of steps, kept as the bits of a
    number."""
    bit = {name: 1 << i for i, name in enumerate(steps)}
    names, exprs, seen, uses = {0: ""}, {}, {}, {}
    with open(proof, encoding="utf-8") as f:
        for line in f:
            item = json.loads(line)
            if "ie" in item:
                kind = next(k for k in item if k != "ie")
                part, found = item[kind], 0
                if kind == "const":
                    found = seen.get(part["name"], 0)
                elif isinstance(part, dict):
                    for key in ("fn", "arg", "type", "value", "body", "struct", "expr"):
                        found |= exprs.get(part.get(key), 0)
                if found:
                    exprs[item["ie"]] = found
            elif "in" in item:
                part = item.get("str") or item.get("num")
                piece, prefix = part.get("str", part.get("i")), names.get(part["pre"], "")
                names[item["in"]] = f"{prefix}.{piece}" if prefix else str(piece)
            else:
                for kind in ("thm", "def", "opaque", "axiom"):
                    if kind in item:
                        part = item[kind]
                        found = exprs.get(part["type"], 0) | exprs.get(part.get("value"), 0)
                        name = names.get(part["name"])
                        if kind == "thm" and name in bit:
                            uses[name] = [s for s in steps if found & bit[s] and s != name]
                            found = bit[name]
                        if found:
                            seen[part["name"]] = found
    return uses


def find_sources(solution, wanted=None):
    """Where the solver's files state each theorem, the text of the statement, and the comment
    `/-- ... -/` above it. All theorems, unless some are `wanted`. This only helps readers: it is
    read from the source, not from the checked proof."""
    found = {}
    try:
        files = solver_files(Path(solution).resolve())
    except Rejected:
        return found
    for module, path in files:
        text = path.read_text("utf-8", "replace")
        code, scopes = without_comments(text), []
        for match in re.finditer(r"^[ \t]*(?:(namespace|section|end)\b[ \t]*(\S*)|(?:@\[[^\]]*\]\s*)?"
                                 r"(?:(?:private|protected|nonrec)\s+)*(?:theorem|lemma)\s+(\S+))",
                                 code, re.M):
            if match[1] == "end":
                scopes = scopes[:-1]
            elif match[1]:
                scopes.append(match[2] if match[1] == "namespace" else "")
            else:
                name = ".".join([*filter(None, scopes), match[3]]).split(".{")[0]
                if (wanted and name not in wanted) or name in found:
                    continue
                start = match.start(3) - len(re.search(r"(?:theorem|lemma)\s+$",
                                                       code[:match.start(3)])[0])
                depth, end = 0, start
                while end < len(code) and not (depth == 0 and code.startswith(":=", end)):
                    depth += (code[end] in "([{⟨") - (code[end] in ")]}⟩")
                    end += 1
                above = text[:match.start()].rstrip()
                doc = above[above.rfind("/--") + 3:-2] if above.endswith("-/") else ""
                doc = "" if "-/" in doc or "/--" not in above else doc.strip()
                found[name] = {"file": module.replace(".", "/") + ".lean",
                               "line": code.count("\n", 0, start) + 1,
                               "source": text[start:end].strip()[:MAX_STEP_CHARS],
                               "doc": doc[:MAX_STEP_CHARS] or None}
    return found


def front_matter(text):
    """The fields between two lines `---` at the top, each as a list of values, and the text below
    them. Without such lines there are no fields. Reads the simple part of YAML: `field: value`,
    `field: [a, b]`, a field followed by lines `- value`, and text that goes on in indented lines."""
    lines = text.split("\n")
    marks = [i for i, line in enumerate(lines) if line.rstrip() == "---"]
    if len(marks) < 2 or marks[0] != 0:
        return {}, text

    def plain(value):
        value = value.strip()
        quoted = re.fullmatch(r"([\"'])(.*)\1\s*(?:#.*)?", value)
        return quoted[2] if quoted else re.sub(r"(^|\s)#.*", "", value).strip()

    fields, current, open_text = {}, [], False
    for line in lines[1:marks[1]]:
        if open_text and line[:1].isspace():
            current[:] = [" ".join([*current, line.strip()]).strip()]
            continue
        item = re.fullmatch(r"\s*-\s+(.*)", line)
        field = re.fullmatch(r"([A-Za-z][\w-]*):(?:\s+(.*))?", line.rstrip())
        if item:
            current.append(plain(item[1]))
        elif field:
            value = plain(field[2] or "")
            inside = re.fullmatch(r"\[(.*)\]", value)
            folded = value in (">", "|", ">-", "|-")
            open_text = folded or bool(value and not inside)
            current = ([] if folded else [plain(v) for v in inside[1].split(",")] if inside
                       else [value])
            current = fields[field[1]] = [v for v in current if v]
    return {name: [v for v in values if v] for name, values in fields.items()}, "\n".join(
        lines[marks[1] + 1:])


def clip(text, limit):
    return text if len(text) <= limit else text[:limit].rsplit(None, 1)[0] + " …"


def abstract(fields, body):
    """The field `abstract`, or else the first paragraph of the text."""
    stated = " ".join(fields.get("abstract", []))
    text = re.sub(r"^(```|~~~).*?^\1[^\n]*$", "", body, flags=re.M | re.S)
    text = re.sub(r"^ {0,3}#.*$", "\n", text, flags=re.M)
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text)]
    first = next((p for p in paragraphs if p and not re.match(r"[|!<]|(-{3,}|\*{3,})$", p)), "")
    return clip(stated or first, MAX_ABSTRACT_CHARS)


def describe(problem, solution, proof):
    """What the registry shows about a solution: an abstract with a few facts, and the steps of the
    proof, which are the theorems the solver chose or else those that Solution.lean states. The full
    texts stay in the solver's repository. Checks the form of the explanation only, since no program
    can tell whether it is right."""
    file = problem.explanation
    path = Path(solution) / file
    if path.is_symlink() or not path.is_file():
        raise Rejected("missing_file", f"There is no {file} at the top of the repository.")
    if path.stat().st_size > MAX_EXPLANATION_BYTES:
        raise Rejected("bad_explanation", f"{file} is over {MAX_EXPLANATION_BYTES >> 10} KB.")
    try:
        text = path.read_text("utf-8")
    except UnicodeDecodeError:
        raise Rejected("bad_explanation", f"{file} is not UTF-8 text.")
    fields, body = front_matter(text)
    if not body.strip():
        raise Rejected("bad_explanation", f"{file} must explain the proof.")
    sources = find_sources(solution)
    # Names that the proof does not use are left out. They are no reason to turn down a proof.
    for steps in fields.get("steps", []), [s for s in sources
                                           if sources[s]["file"] == "Solution.lean"]:
        uses = read_export(proof, list(dict.fromkeys([*steps, problem.theorem])))
        if len(uses) > 1:
            break
    steps = [s for s in dict.fromkeys([*steps, problem.theorem]) if s in uses][-MAX_STEPS:]
    nowhere = {"file": None, "line": None, "source": None, "doc": None}
    about = {
        "title": clip(", ".join(fields.get("title", [])), 300),
        "authors": [clip(a, 200) for a in fields.get("authors", [])[:50]],
        "license": clip(", ".join(fields.get("license", [])), 500),
        "ai_use": clip(", ".join(fields.get("ai-use", [])), 500),
        "papers": [clip(p, 200) for p in fields.get("paper", [])[:20]],
        "abstract": abstract(fields, body),
    }
    return about, [{"name": s, "uses": [u for u in uses[s] if u in steps],
                   **sources.get(s, nowhere)} for s in steps]


def judge(problem, solution, built, lean, out, kind, repository, commit, every_kernel, sandbox):
    result = {
        "schema": 1, "kind": kind, "problem": problem.name, "part": problem.part,
        "problem_sha256": problem.sha256,
        "repository": repository, "commit": commit, "verdict": "error", "reason": "internal",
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
        result.update(verdict=verdict, reason=None, kernels=kernels, sandboxed=sandboxed,
                      proof_sha256=sha256(proof), proof_bytes=proof.stat().st_size)
    except Rejected as e:
        result.update(verdict="rejected", reason=e.reason, message=str(e)[:4000])
    except CheckerError as e:
        result.update(verdict="error", reason=e.reason, message=str(e)[:4000])
    (out / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n",
                                     "utf-8")
    return result


# Command line


def run_build(problem, args, lean, out):
    (out / "failure.json").unlink(missing_ok=True)
    (out / "proof.ndjson").unlink(missing_ok=True)
    try:
        build(problem, args.solution, lean, out)
    except (Rejected, CheckerError) as e:
        verdict = "rejected" if isinstance(e, Rejected) else "error"
        (out / "failure.json").write_text(json.dumps(
            {"verdict": verdict, "reason": e.reason, "message": str(e)}))
        (out / "proof.ndjson").unlink(missing_ok=True)


def git(solution, *args):
    done = subprocess.run(["git", "-C", str(solution), *args], capture_output=True, text=True)
    return done.stdout.strip() if done.returncode == 0 else ""


def main():
    parser = argparse.ArgumentParser(prog="checker", description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)

    def command(name, text, output=True):
        sub = commands.add_parser(name, help=text)
        sub.add_argument("--problem", required=True,
                         help="a problem ID such as 2612.00001v1 or 2612.00001v1/PartName, or a "
                         "folder with Problem.lean and problem.json")
        sub.add_argument("--part", help="which part to check, if --problem is a folder")
        sub.add_argument("--registry", default=os.environ.get("CHECKER_REGISTRY", ""),
                         help="address of the registry, needed for a problem ID")
        if output:
            sub.add_argument("--out", type=Path, required=True, help="folder for the output")
        return sub

    command("fetch", "download a problem and check its hash")
    command("imports", "list the parts of Mathlib that are needed", output=False).add_argument(
        "--solution", type=Path, help="the solver's repository")
    subs = {name: command(name, text) for name, text in [
        ("build", "compile a solution and export its proof (runs untrusted code)"),
        ("judge", "decide from an exported proof"),
        ("check", "build, then judge")]}
    for name, sub in subs.items():
        sub.add_argument("--solution", type=Path, required=name != "judge",
                         help="the solver's repository")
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

    if args.command == "imports":
        print("\n".join(mathlib_modules(Problem(args.problem, args.part), args.solution)))
        return 0
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    try:
        if (Path(args.problem) / "Problem.lean").is_file():
            problem = Problem(args.problem, args.part)
        else:
            problem = fetch(args.registry, args.problem,
                            out if args.command == "fetch" else out / "problem")
        if args.command == "fetch":
            print(f"{problem.label} {problem.sha256}")
            return 0
        lean = Lean(problem, args.workspace, args.timeout)
        if args.command in ("build", "check"):
            run_build(problem, args, lean, out)
        if args.command == "build":
            return 0
        if args.kind == "certify" and not args.solution:
            parser.error("--solution is needed to read SOLUTION.md")
        repository = args.repository or "local/unpublished"
        commit = args.commit or git(args.solution or ".", "rev-parse", "HEAD") or "0" * 40
        result = judge(problem, args.solution, args.built.resolve() if args.command == "judge"
                       else out, lean, out, args.kind, repository, commit, args.every_kernel,
                       not args.no_sandbox)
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
