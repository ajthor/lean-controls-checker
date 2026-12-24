import unittest
from unittest.mock import patch
import urllib.error

from checker.statement import inspect
from maintenance import available


class Statements(unittest.TestCase):
    def test_requires_propositions(self):
        self.assertEqual(inspect("namespace X\ndef Problem : Prop := True\nend X"),
                         ("X", ["Problem"]))
        for source in ["def Problem : Nat := 1", "def Problem : Prop := sorry",
                       "def Part : Prop := False", "axiom Problem : Prop"]:
            with self.assertRaises(ValueError):
                inspect("namespace X\n" + source + "\nend X")

    def test_unavailable_commit_is_not_a_verdict(self):
        with patch("urllib.request.urlopen") as fetch:
            for status, expected in [(404, False), (410, False), (403, True), (500, True)]:
                fetch.side_effect = urllib.error.HTTPError("", status, "", {}, None)
                self.assertEqual(available("example/repository", "a"*40), expected)
            with self.assertRaises(ValueError):
                available("example/other/path", "a"*40)
