import json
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
