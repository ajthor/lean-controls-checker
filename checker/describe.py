"""Presentation metadata from the explanation, source and proof graph."""
import hashlib
import json
import math
import re
from pathlib import Path

from .problem import (MAX_ABSTRACT_CHARS, MAX_EXPLANATION_BYTES, MAX_OUTLINE, MAX_STEP_CHARS,
                      MAX_STEPS, Rejected, sha256, solver_files, without_comments)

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


def source_digest(solution, explanation):
    """One hash for the Lean files that Solution.lean needs and the explanation. It stays the same
    if a commit changes other files only, or if the folder moves."""
    digest = hashlib.sha256()
    files = [(module.replace(".", "/") + ".lean", path) for module, path in solver_files(Path(solution).resolve())]
    for name, path in sorted([*files, (explanation, Path(solution) / explanation)]):
        digest.update(f"{sha256(path)}  {name}\n".encode())
    return digest.hexdigest()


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
    proof, which are the theorems the solver chose or else the main ones behind the final theorem. The full
    texts stay in the solver's repository. Checks the form of the explanation only, since no program
    can tell whether it is right."""
    file = problem.explanation
    path = Path(solution) / file
    if path.is_symlink() or not path.is_file():
        raise Rejected("missing_file", f"{file} was not found.")
    if path.stat().st_size > MAX_EXPLANATION_BYTES:
        raise Rejected("bad_explanation", f"{file} is over {MAX_EXPLANATION_BYTES >> 10} KB.")
    try:
        text = path.read_text("utf-8")
    except UnicodeDecodeError:
        raise Rejected("bad_explanation", f"{file} is not UTF-8 text.")
    fields, body = front_matter(text)
    if not body.strip():
        raise Rejected("bad_explanation", f"{file} must explain the proof.")
    try:
        steps = proof_steps(solution, proof, problem, fields)
    except (OSError, ValueError, KeyError, TypeError, StopIteration, IndexError, AttributeError):
        steps = []
    def items(field, limit):
        return [v for v in fields.get(field, []) if v.strip()
                and len(v.encode("utf-16-le")) <= 800][:limit]

    archive = " ".join(fields.get("archive", []))
    about = {
        "title": clip(", ".join(fields.get("title", [])), 300),
        "authors": items("authors", 50),
        "license": clip(", ".join(fields.get("license", [])), 500),
        "ai_use": clip(", ".join(fields.get("ai-use", [])), 500),
        "papers": items("paper", 20),
        "contribution": clip(" ".join(fields.get("contribution", [])), 160),
        "formalizers": items("formalizers", 50),
        "methods": items("methods", 10),
        "scope": clip(" ".join(fields.get("scope", [])), 1500),
        "archive": archive if re.fullmatch(r"https://[!-~]{1,1000}", archive) else "",
        "abstract": abstract(fields, body),
    }
    return about, steps


def proof_steps(solution, proof, problem, fields):
    """The steps that the author names, or else an outline of the whole proof."""
    sources = find_sources(solution)
    final, named = problem.theorem, fields.get("steps", [])
    uses = read_export(proof, list(dict.fromkeys([*named, final]))) if named else {}
    if len(uses) > 1:
        steps = [s for s in dict.fromkeys([*named, final]) if s in uses][-MAX_STEPS:]
    else:
        uses = read_export(proof, list(dict.fromkeys([*sources, final])))
        steps = outline(uses, final, {s for s in sources if sources[s]["doc"]})
        uses = {s: reached(uses, s, steps) for s in steps}
    nowhere = {"file": None, "line": None, "source": None, "doc": None}
    return [{"name": s, "uses": [u for u in uses[s] if u in steps], **sources.get(s, nowhere)}
            for s in steps]


def reached(uses, start, steps):
    """Which of `steps` the theorem `start` rests on, directly or through theorems that are no steps."""
    found, seen, left = [], {start}, [start]
    while left:
        for name in uses[left.pop()]:
            if name not in seen:
                seen.add(name)
                (found if name in steps else left).append(name)
    return [s for s in steps if s in found]


def outline(uses, final, explained):
    """The main theorems of a proof, each after those it uses. A theorem counts for more if it is
    close to the final one and if much of the proof is behind it, and for less without a comment."""
    depth, left = {final: 0}, [final]
    for name in left:
        for used in uses.get(name, []):
            if used not in depth:
                depth[used] = depth[name] + 1
                left.append(used)

    def weight(name):
        behind, left = {name}, [name]
        for one in left:
            new = [u for u in uses[one] if u not in behind]
            behind.update(new)
            left.extend(new)
        return math.log2(len(behind)) - depth[name] - (0 if name in explained else 3)

    # A theorem that only passes on another one, without a comment, tells a reader nothing.
    others = [s for s in uses if s in depth and s != final and (s in explained or len(uses[s]) != 1)]
    chosen = {final, *sorted(others, key=weight, reverse=True)[:MAX_OUTLINE - 1]}
    return [s for s in uses if s in chosen]
