import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from test_checker import PARTS, SUMS, EVERYTHING, SANDBOX, run


class Batch(unittest.TestCase):
    def test_mixed_and_partial(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for part in ("Everything", "Sums"):
                (root / f"SOLUTION_{part}.md").write_text("A proof.")
            for extra, verdict in [(EVERYTHING, "disproved"), ("", "rejected")]:
                (root / "Solution.lean").write_text("import Problem\n" + SUMS + extra)
                done, _ = run("check", root / "out", "--problem", PARTS, "--solution", root,
                              "--parts", "Sums, Everything", *SANDBOX)
                self.assertEqual(done.returncode, int(not extra), done.stderr)
                for name, expected in (("Everything", verdict), ("Sums", "proved")):
                    data = json.loads((root / "out" / name / "result.json").read_text())
                    self.assertEqual((data["part"], data["verdict"]), (name, expected))

    def test_workflow_build_then_judge(self):
        """Only the second runner receives the repository and commit from the workflow."""
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for part in ("Everything", "Sums"):
                (root / f"SOLUTION_{part}.md").write_text("A proof.")
            (root / "Solution.lean").write_text("import Problem\n" + SUMS + EVERYTHING)
            common = ["--problem", PARTS, "--solution", root, "--parts", "Sums,Everything"]
            build, _ = run("build", root / "built", *common)
            self.assertEqual(build.returncode, 0, build.stderr)
            judge, _ = run("judge", root / "out", *common, "--built", os.path.relpath(root / "built"),
                           "--repository", "demo/project", "--commit", "1" * 40, *SANDBOX)
            self.assertEqual(judge.returncode, 0, judge.stderr)
            for part, verdict in [("Sums", "proved"), ("Everything", "disproved")]:
                result = json.loads((root / "out" / part / "result.json").read_text())
                self.assertEqual((result["part"], result["verdict"]), (part, verdict))
                self.assertEqual((result["repository"], result["commit"]), ("demo/project", "1" * 40))
