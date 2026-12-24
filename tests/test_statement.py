import io
import unittest
from unittest.mock import patch
import urllib.error

from checker.statement import inspect
from checker.problem import VERSION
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

    def test_unavailable_commit_is_not_a_verdict(self):
        with patch("urllib.request.urlopen") as fetch:
            for status, expected in [(404, False), (410, False), (403, True), (500, True)]:
                fetch.side_effect = urllib.error.HTTPError("", status, "", {}, None)
                self.assertEqual(available("example/repository", "a"*40), expected)
            with self.assertRaises(ValueError):
                available("example/other/path", "a"*40)
