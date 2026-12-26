"""Honest solutions must pass and every known cheat must fail, for the right reason.

Run with: CHECKER_WORKSPACE=<Lake project with compiled Mathlib> python3 -m unittest -v
Each case is a full run of the checker, so they run a few at a time (JOBS, default 4). CASES=sorry
runs only the cases whose name contains "sorry".
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import checker  # noqa: E402
from checker import describe  # noqa: E402
PRODUCT = ROOT / "examples/problems/2612.00001/v1"
SQUARE = ROOT / "examples/problems/2612.00002/v1"
PARTS = ROOT / "tests/parts/v1"
HONEST = ROOT / "examples/solutions/stable-product"
SANDBOX = [] if sys.platform == "linux" and shutil.which("bwrap") else ["--no-sandbox"]
P = "CTRL0001.Problem"

EXPLANATION = (HONEST / "SOLUTION.md").read_text()

# Adds `solution` with a nonsense proof straight to the environment, without asking the kernel.
UNCHECKED = f"""import Problem
import Lean
open Lean Elab Command
run_cmd liftCoreM do
  let decl := Declaration.thmDecl {{
    name := `solution, levelParams := [], type := mkConst `{P}, value := mkConst ``True.intro }}
  match (← getEnv).addDeclCore 0 0 decl none (doCheck := false) with
  | .ok env => setEnv env
  | .error _ => throwError "could not add it"
"""

FALSE_PROOF = f"theorem solution : {P} := "

SUMS = "theorem solution_Sums : CTRL0009.Sums := fun n => ⟨n, by omega⟩\n"
EVERYTHING = ("theorem solution_Everything : ¬ CTRL0009.Everything := fun h => by\n"
              "  obtain ⟨k, hk⟩ := h 1\n  omega\n")


def explains(part):
    return {f"SOLUTION_{part}.md": EXPLANATION}


def part_case(name, lean, *expected, files=None):
    """A solution to one part of the problem in `tests/parts`."""
    files = explains(name) if files is None else files
    return Case({"Solution.lean": f"import Problem\n{lean}", **files}, *expected, problem=PARTS,
                args=["--part", name])


def run(command, out, *args):
    done = subprocess.run([sys.executable, str(ROOT / "checker.py"), command, "--out", str(out),
                           *map(str, args)], capture_output=True, text=True)
    file = Path(out) / "result.json"
    return done, json.loads(file.read_text()) if file.exists() else None


class Case:
    """One run: files for the solution, and the verdict and reason it must end in."""

    def __init__(self, files, verdict, reason=None, problem=PRODUCT, args=(), forged=None):
        self.files, self.verdict, self.reason = files, verdict, reason
        self.problem, self.args, self.forged = problem, args, forged

    def run(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            repo = tmp / "repo"
            if isinstance(self.files, Path):
                shutil.copytree(self.files, repo)
            else:
                repo.mkdir()
                for name, text in {"SOLUTION.md": EXPLANATION, **self.files}.items():
                    if text is not None:
                        (repo / name).parent.mkdir(parents=True, exist_ok=True)
                        (repo / name).write_text(text)
            common = ["--solution", repo, *self.args]
            if self.forged is None:
                done, result = run("check", tmp / "out", "--problem", self.problem, *common,
                                   *SANDBOX)
            else:
                # A build job under the solver's control: it exports a proof of another problem.
                shutil.copytree(self.problem, tmp / "fake")
                source = tmp / "fake/Problem.lean"
                before, after = self.forged
                assert before in source.read_text()
                source.write_text(source.read_text().replace(before, after))
                run("build", tmp / "built", "--problem", tmp / "fake", *common)
                assert (tmp / "built/proof.ndjson").exists(), "the forgery itself failed"
                done, result = run("judge", tmp / "out", "--problem", self.problem, *common,
                                   "--built", tmp / "built", *SANDBOX)
            return done, result


CASES = {
    "honest disproof": Case(HONEST, "disproved"),
    "honest proof with a helper file":
        Case(ROOT / "examples/solutions/stable-square", "proved", problem=SQUARE),
    "every kernel agrees": Case(HONEST, "disproved", args=["--every-kernel"]),
    "sorry": Case({"Solution.lean": f"import Problem\n{FALSE_PROOF}sorry\n"},
                  "rejected", "forbidden_axiom"),
    "own axiom": Case({"Solution.lean": f"import Problem\naxiom trick : {P}\n{FALSE_PROOF}trick\n"},
                      "rejected", "forbidden_axiom"),
    "axiom hidden in a helper file": Case({
        "Solution/Aux1.lean": f"import Problem\naxiom trick : {P}\ntheorem fine : {P} := trick\n",
        "Solution.lean": f"import Solution.Aux1\n{FALSE_PROOF}fine\n"},
        "rejected", "forbidden_axiom"),
    "native_decide": Case({"Solution.lean": "import Problem\nimport Mathlib.Tactic.NormNum\n"
                           "theorem big : 2 ^ 64 % 7 = 2 := by native_decide\n"
                           f"{FALSE_PROOF}absurd big (by sorry)\n"}, "rejected", "forbidden_axiom"),
    "easier statement": Case({"Solution.lean": "import Problem\ntheorem solution : True := "
                              "trivial\n"}, "rejected", "wrong_statement"),
    "extra assumption": Case({"Solution.lean": f"import Problem\ntheorem solution (h : {P}) : {P} "
                              ":= h\n"}, "rejected", "wrong_statement"),
    "no theorem called solution": Case({"Solution.lean": "import Problem\ntheorem other : True := "
                                        "trivial\n"}, "rejected", "wrong_statement"),
    "redefines the problem": Case({"Solution.lean": f"import Problem\ndef {P} : Prop := True\n"
                                   f"{FALSE_PROOF}trivial\n"}, "rejected", "build_failed"),
    "defines the problem without importing it": Case({
        "Solution.lean": f"def {P} : Prop := True\n{FALSE_PROOF}trivial\n"},
        "rejected", "wrong_statement"),
    "brings its own Problem.lean": Case({
        "Problem.lean": f"def {P} : Prop := True\n",
        "Solution.lean": f"import Problem\n{FALSE_PROOF}trivial\n"}, "rejected", "build_failed"),
    "forged build with another problem": Case({
        "Solution.lean": f"import Problem\n{FALSE_PROOF}trivial\n"}, "rejected", "wrong_statement",
        forged=("∀ A B, IsStable A → IsStable B → IsStable (A * B)", "True")),
    "forged build with another definition": Case({
        "Solution.lean": f"import Problem\n{FALSE_PROOF}fun _ _ _ _ _ => trivial\n"},
        "rejected", "wrong_statement",
        forged=("∀ x, Tendsto (fun k : ℕ => (A ^ k) *ᵥ x) atTop (𝓝 0)", "∀ _ : ℕ, True")),
    "proof the kernel never saw": Case({"Solution.lean": UNCHECKED}, "rejected", "kernel_rejected"),
    "missing Solution.lean": Case({}, "rejected", "missing_file"),
    "missing SOLUTION.md": Case({"SOLUTION.md": None, "Solution.lean":
                                 (HONEST / "Solution.lean").read_text()},
                                "rejected", "missing_file"),
    "explanation without text": Case({
        "SOLUTION.md": EXPLANATION[:EXPLANATION.rindex("---") + 4],
        "Solution.lean": (HONEST / "Solution.lean").read_text()}, "rejected", "bad_explanation"),
    "explanation without front matter": Case({
        "SOLUTION.md": "It works.\n",
        "Solution.lean": (HONEST / "Solution.lean").read_text()}, "disproved"),
    "explanation names an unused theorem": Case({
        "SOLUTION.md": "---\nsteps: Nat.exists_infinite_primes\n---\nIt works.\n",
        "Solution.lean": (HONEST / "Solution.lean").read_text()}, "disproved"),
    "part proved, with the other part solved too": part_case(
        "Sums", SUMS + EVERYTHING, "proved", files={**explains("Sums"), **explains("Everything")}),
    "part disproved, with the other part unfinished": part_case(
        "Everything", "theorem solution_Sums : CTRL0009.Sums := sorry\n" + EVERYTHING, "disproved"),
    "part not solved": part_case("Everything", SUMS, "rejected", "wrong_statement"),
    "part answered with the other part": part_case(
        "Everything", SUMS.replace("solution_Sums", "solution_Everything"),
        "rejected", "wrong_statement"),
    "part proved from an axiom about the other part": part_case(
        "Sums", "axiom trick : CTRL0009.Everything\n"
        "theorem solution_Sums : CTRL0009.Sums := fun n => trick (n + n)\n",
        "rejected", "forbidden_axiom"),
    "part solved under the plain name": part_case(
        "Sums", SUMS.replace("solution_Sums", "solution"), "rejected", "wrong_statement"),
    "part without its own explanation": part_case(
        "Sums", SUMS, "rejected", "missing_file", files={}),
    "never finishes": Case({"Solution.lean": "import Problem\nimport Lean\nrun_cmd do\n  while true "
                            "do IO.sleep 100\n"}, "error", "out_of_time", args=["--timeout", 15]),
}


class Verdicts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        chosen = os.environ.get("CASES")
        cls.cases = {k: v for k, v in CASES.items() if not chosen or chosen in k}
        with ThreadPoolExecutor(int(os.environ.get("JOBS", "4"))) as pool:
            cls.results = dict(zip(cls.cases, pool.map(Case.run, cls.cases.values())))

    def test_verdicts(self):
        for name, case in self.cases.items():
            with self.subTest(name):
                done, result = self.results[name]
                self.assertIsNotNone(result, done.stderr)
                self.assertEqual((case.verdict, case.reason),
                                 (result["verdict"], result["reason"]), result["message"])
                part = case.args[1] if "--part" in case.args else "Problem"
                self.assertEqual(part, result["part"])
                good = case.verdict in ("proved", "disproved")
                self.assertEqual(good, done.returncode == 0)
                self.assertEqual(good, result["proof_sha256"] is not None)
                self.assertEqual(good, bool(result["kernels"]))


class Inputs(unittest.TestCase):
    def test_changed_problem_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            problem = Path(tmp) / "problem"
            shutil.copytree(PRODUCT, problem)
            info = json.loads((problem / "problem.json").read_text())
            (problem / "problem.json").write_text(json.dumps({**info, "sha256": "0" * 64}))
            done, result = run("check", Path(tmp) / "out", "--problem", problem, "--solution",
                               HONEST, "--no-sandbox")
            self.assertEqual((2, None), (done.returncode, result))
            self.assertIn("hash", done.stderr)

    def test_steps_come_with_their_source_and_what_they_use(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            (repo / "Solution").mkdir(parents=True)
            (repo / "Solution/Basic.lean").write_text(
                "import Problem\nnamespace A\n/- theorem low : False -/\nsection\n"
                "/-- Doubles. -/\ntheorem low (n : Nat := 0) :\n    n + n = 2 * n := by omega\nend\n"
                "theorem between : ∀ n : Nat, n + n = 2 * n := fun n => low n\nend A\n")
            (repo / "Solution.lean").write_text(
                "import Solution.Basic\n"
                "theorem solution_Sums : CTRL0009.Sums := fun n => ⟨n, A.between n⟩\n")
            (repo / "SOLUTION_Sums.md").write_text(EXPLANATION.replace("license:", "steps: [A.low]\nlicense:"))
            _, result = run("check", Path(tmp) / "out", "--problem", PARTS, "--part", "Sums",
                            "--solution", repo, *SANDBOX)
            self.assertEqual([
                {"name": "A.low", "uses": [], "file": "Solution/Basic.lean", "line": 6,
                 "source": "theorem low (n : Nat := 0) :\n    n + n = 2 * n", "doc": "Doubles."},
                {"name": "solution_Sums", "uses": ["A.low"], "file": "Solution.lean", "line": 2,
                 "source": "theorem solution_Sums : CTRL0009.Sums", "doc": None}], result["steps"],
                result["message"])
            self.assertNotIn("Nothing here is new", json.dumps(result))
            self.assertNotIn("fun n => low n", json.dumps(result))
            self.assertEqual("The answer is no. Two stable 2×2 matrices can have an unstable product.",
                             result["about"]["abstract"])
            self.assertEqual(["Registry demo"], result["about"]["authors"])

    def test_steps_are_found_without_naming_them(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, result = run("check", Path(tmp) / "out", "--problem", PRODUCT, "--solution", HONEST,
                            *SANDBOX)
            self.assertEqual(
                [("stable_of_sq", [], "A matrix whose square is zero is stable."),
                 ("solution", ["stable_of_sq"], "Two matrices that square to zero can have a "
                  "product that grows by 4 at every step.")],
                [(s["name"], s["uses"], s["doc"]) for s in result["steps"]], result["message"])

    def test_outline_follows_the_proof_and_prefers_explained_theorems(self):
        uses = {"base": [], "aside": [], "lemma": ["base"], "pass": ["lemma"], "bare": [],
                "main": ["pass", "bare"], "end": ["main"]}
        self.assertEqual(["base", "lemma", "bare", "main", "end"],
                         describe.outline(uses, "end", {"base", "lemma", "main"}))
        self.assertEqual(["lemma", "bare"], describe.reached(uses, "main", ["base", "lemma", "bare", "main"]))
        many = {f"t{i}": [] for i in range(40)}
        steps = describe.outline({**many, "end": list(many)}, "end", {"t30"})
        self.assertEqual((12, "end", True), (len(steps), steps[-1], "t30" in steps))

    def test_front_matter(self):
        fields, body = checker.front_matter(
            "---\ntitle: \"A: b # c\"\nauthors:\n  - Ada Example\n  - 'Ben'\n# note\nsteps: [a, b.c]\n"
            "license: MIT # really\nmine:\n  deep: 1\npaper: arXiv:2612.01234\n---\n\nText\n---\n")
        self.assertEqual({"title": ["A: b # c"], "authors": ["Ada Example", "Ben"],
                          "steps": ["a", "b.c"], "license": ["MIT"], "mine": [],
                          "paper": ["arXiv:2612.01234"]}, fields)
        self.assertEqual("\nText\n---\n", body)
        for text in ["", "Text", "---\ntitle: x\n", "\n---\ntitle: x\n---\n"]:
            with self.subTest(text):
                self.assertEqual(({}, text), checker.front_matter(text))

    def test_abstract(self):
        for text, expected in [
                ("---\nabstract: Short.\n---\nLong.", "Short."),
                ("---\nabstract: >\n  One: a\n  two.\ntitle: x\n---\nLong.", "One: a two."),
                ("---\nabstract: One\n  two.\nsteps:\n  - a\n---\nLong.", "One two."),
                ("# Title\nFirst\nparagraph.\n\nSecond.", "First\nparagraph."),
                ("```\n# code\n\nx\n```\n\n![i](x)\n\nText.", "Text."),
                ("# Title", "")]:
            with self.subTest(text):
                self.assertEqual(expected, checker.abstract(*checker.front_matter(text)))
        long = checker.abstract({}, "word " * 1000)
        self.assertTrue(len(long) <= 2002 and long.endswith("word …"))

    def test_the_part_has_to_be_named_and_to_exist(self):
        for part, message in [([], "name one"), (["--part", "Problem"], "no part Problem"),
                              (["--part", "IsDouble"], "no part IsDouble")]:
            with self.subTest(part), tempfile.TemporaryDirectory() as tmp:
                done, result = run("check", tmp, "--problem", PARTS, "--solution", HONEST, *part)
                self.assertEqual((2, None), (done.returncode, result))
                self.assertIn(message, done.stderr)

    def test_links_are_not_followed(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            (repo / "Solution").mkdir(parents=True)
            shutil.copyfile(HONEST / "Solution.lean", repo / "Solution.lean")
            (repo / "Solution/Leak.lean").symlink_to("/etc/passwd")
            _, result = run("check", Path(tmp) / "out", "--problem", PRODUCT, "--solution", repo,
                            "--no-sandbox")
            self.assertEqual("missing_file", result["reason"])


if __name__ == "__main__":
    unittest.main()
