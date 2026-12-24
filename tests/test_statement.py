import io
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import urllib.error

from checker.statement import inspect
from checker.problem import VERSION
import maintenance
from maintenance import available, request


class Statements(unittest.TestCase):
    def test_requires_propositions(self):
        self.assertEqual(inspect("namespace X\ndef Problem : Prop := True\nend X"),
                         ("X", ["Problem"]))
        self.assertEqual(inspect("namespace X\nlocal notation \"T\" => True\ndef Problem : Prop := T\nend X")[1],
                         ["Problem"])
        for source in ["def Problem : Nat := 1", "def Problem : Prop := sorry",
                       "def Part : Prop := False", "axiom Problem : Prop",
                       "macro_rules | `(True) => `(False)\ndef Problem : Prop := True",
                       "elab_rules : term | `(x) => pure default\ndef Problem : Prop := True"]:
            with self.assertRaises(ValueError):
                inspect("namespace X\n" + source + "\nend X")

    @patch.dict("os.environ", REGISTRY="https://staging.example",
                ACTIONS_ID_TOKEN_REQUEST_URL="https://example.org/oidc?job=1",
                ACTIONS_ID_TOKEN_REQUEST_TOKEN="test")
    def test_poll_identifies_the_checker(self):
        with patch("urllib.request.urlopen", side_effect=[
                io.BytesIO(b'{"value":"example"}'), io.BytesIO(b'null')]) as send:
            self.assertIsNone(request({"task": "next"}))
            registry = send.call_args.args[0]
            self.assertEqual(registry.get_header("User-agent"), f"checker/{VERSION}")

    def test_a_statement_leaves_no_job_in_the_clear(self):
        job = dict(id=7, hash="a"*64, source="namespace Secret", namespace="Secret", parts=["Problem"],
                   lean="v4.37.1", mathlib="v4.37.1")
        sent = []
        before = os.getcwd()
        with tempfile.TemporaryDirectory() as folder:
            os.chdir(folder)
            try:
                with patch.dict("os.environ", GITHUB_OUTPUT="out"), \
                        patch("maintenance.request", side_effect=[job]):
                    maintenance.pick()
                    out = dict(line.split("=", 1) for line in Path("out").read_text().split())
                self.assertEqual((out["statement"], out["hash"]), ("7", "a"*64))
                self.assertNotIn(b"Secret", maintenance.SEALED.read_bytes())
                with patch.dict("os.environ", STATEMENT_KEY=out["key"], PATH=os.environ["PATH"]), \
                        patch("maintenance.subprocess.run", side_effect=self.no_setup(maintenance.subprocess.run)), \
                        patch("maintenance.validate", side_effect=ValueError("Secret: error")):
                    maintenance.compile_statement()
                self.assertNotIn(b"Secret", maintenance.VERDICT.read_bytes())
                with patch.dict("os.environ", STATEMENT_KEY=out["key"], STATEMENT_ID="7", STATEMENT_HASH="a"*64), \
                        patch("maintenance.request", side_effect=sent.append):
                    maintenance.report()
            finally:
                os.chdir(before)
        self.assertEqual(sent, [dict(task="statement", id=7, hash="a"*64, passed=False,
                                     message="Secret: error")])

    @staticmethod
    def no_setup(run):
        def fake(command, **options):
            if command[0] == "openssl":
                return run(command, **options)
            assert "STATEMENT_KEY" not in options["env"]
            return type("Done", (), {"returncode": 0})
        return fake

    def test_only_reporting_jobs_get_a_token(self):
        text = Path(__file__).parent.parent.joinpath(".github/workflows/statement.yml").read_text()
        jobs = re.split(r"(?m)^  (?=\w+:$)", text.split("\njobs:\n")[1])
        tokens = {j.split(":")[0]: "id-token: write" in j for j in jobs if j.strip()}
        self.assertEqual(tokens, {"compile": False, "report": True})

    def test_unavailable_commit_is_not_a_verdict(self):
        with patch("urllib.request.urlopen") as fetch:
            for status, expected in [(404, False), (410, False), (403, True), (500, True)]:
                fetch.side_effect = urllib.error.HTTPError("", status, "", {}, None)
                self.assertEqual(available("example/repository", "a"*40), expected)
            with self.assertRaises(ValueError):
                available("example/other/path", "a"*40)
