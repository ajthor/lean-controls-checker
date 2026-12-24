import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from test_checker import EVERYTHING, HONEST, PARTS, PRODUCT, SANDBOX, SUMS, run
from checker.describe import source_digest
from checker.problem import CheckerError, solution_folder


class SolutionPath(unittest.TestCase):
    def test_two_problems_in_one_repository(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["cp", "-R", HONEST, root / "stable-product"], check=True)
            other = root / "group/sums"
            other.mkdir(parents=True)
            (other / "Solution.lean").write_text("import Problem\nimport Solution.More\n" + SUMS)
            (other / "Solution").mkdir()
            (other / "Solution/More.lean").write_text("import Problem\n" + EVERYTHING)
            for part in ("Everything", "Sums"):
                (other / f"SOLUTION_{part}.md").write_text("A proof.")
            done, data = run("check", root / "a", "--problem", PRODUCT, "--solution", root,
                             "--path", "stable-product", *SANDBOX)
            self.assertEqual((data["verdict"], data["path"]), ("disproved", "stable-product"), done.stderr)
            self.assertEqual(data["steps"][-1]["file"], "Solution.lean")
            done, _ = run("check", root / "b", "--problem", PARTS, "--solution", root,
                          "--path", "group/sums", "--parts", "Sums,Everything", *SANDBOX)
            self.assertEqual(done.returncode, 0, done.stderr)
            for part in ("Sums", "Everything"):
                data = json.loads((root / "b" / part / "result.json").read_text())
                self.assertEqual((data["path"], len(data["source_sha256"])), ("group/sums", 64))
            # Without a path only the top level counts.
            _, data = run("check", root / "c", "--problem", PRODUCT, "--solution", root, *SANDBOX)
            self.assertEqual((data["verdict"], data["reason"]), ("rejected", "missing_file"))
            self.assertEqual((data["path"], data["source_sha256"]), ("", None))

    def test_path_stays_inside_the_repository(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "repository"
            (root / "a/b").mkdir(parents=True)
            (Path(tmp) / "outside").mkdir()
            (root / "link").symlink_to(Path(tmp) / "outside")
            (root / "a/loop").symlink_to(root / "a/b")
            self.assertEqual(solution_folder(root), root)
            self.assertEqual(solution_folder(root, "a/b"), root / "a/b")
            for path in ("..", "a/..", "../outside", "/etc", "a//b", "a/", ".", "./a", ".git", "-x",
                         "a b", "a\nb", "a\n", "$(id)", "link", "a/loop", "missing", "a/" * 150 + "a"):
                with self.assertRaises(CheckerError, msg=path):
                    solution_folder(root, path)
            done, _ = run("build", root / "out", "--problem", PRODUCT, "--solution", root, "--path=../outside")
            self.assertEqual(done.returncode, 2)
            self.assertIn("Invalid path", done.stderr)

    def test_source_digest(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Solution").mkdir()
            for name, text in [("Solution.lean", "import Solution.A"), ("Solution/A.lean", ""),
                               ("Solution/Unused.lean", ""), ("SOLUTION.md", "Why.")]:
                (root / name).write_text(text)
            first = source_digest(root, "SOLUTION.md")
            (root / "Solution/Unused.lean").write_text("-- changed")
            (root / "README.md").write_text("changed")
            self.assertEqual(source_digest(root, "SOLUTION.md"), first)
            for name in ("Solution/A.lean", "SOLUTION.md"):
                before = source_digest(root, "SOLUTION.md")
                (root / name).write_text("-- changed")
                self.assertNotEqual(source_digest(root, "SOLUTION.md"), before)
