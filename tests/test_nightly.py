import io
import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

import maintenance

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github/workflows"


class Nightly(unittest.TestCase):
    @patch("maintenance.request")
    def test_one_plan_for_all_selected_proofs(self, request):
        ids = [f"CERT-ABC{i}v1" for i in range(5)]
        request.return_value = {"queue": 2, "certificates": ids, "unexpected": "private"}
        with patch.dict(os.environ, TASK="nightly", CERTIFICATE="CERT-IGNOREDv1"), \
                patch("maintenance.output") as output:
            maintenance.plan()
        request.assert_called_once_with({"task": "nightly"})
        targets = json.loads(output.call_args.kwargs["targets"])
        self.assertEqual(targets, ["queue-1", "queue-2", *ids])
        request.reset_mock()
        for target in ids:
            with patch.dict(os.environ, TARGET=target), patch("maintenance.output") as picked:
                maintenance.pick()
                picked.assert_called_once_with(certificate=target)
        request.assert_not_called()

    @patch("maintenance.request")
    def test_empty_and_invalid_plans(self, request):
        request.return_value = {"queue": 0, "certificates": []}
        self.assertEqual(maintenance.targets("nightly"), [])
        for count, sample in [(11, []), (True, []), (-1, []), (0, ["CERT-Av1"] * 2),
                              (0, [f"CERT-X{i}v1" for i in range(6)]),
                              (0, ["CERT-Av1\nkey=x"]), (0, ["queue-1"]), (0, [None])]:
            request.return_value = {"queue": count, "certificates": sample}
            with self.assertRaises(ValueError):
                maintenance.targets("nightly")

    @patch.dict(os.environ, REGISTRY="https://registry.example")
    def test_manual_tasks(self):
        self.assertEqual(maintenance.targets("queue"), ["queue-1"])
        self.assertEqual(maintenance.targets("recheck", "CERT-ABCv12"), ["CERT-ABCv12"])
        with patch("urllib.request.urlopen", return_value=io.BytesIO(b'{"id":null}')):
            self.assertEqual(maintenance.targets("recheck"), [])
        with self.assertRaises(ValueError):
            maintenance.targets("recheck", "queue-2")

    def test_one_schedule_and_independent_artifacts(self):
        plan = (WORKFLOWS / "maintenance.yml").read_text()
        self.assertEqual(plan.count("- cron:"), 1)
        self.assertIn("github.event_name == 'schedule' && 'nightly'", plan)
        self.assertIn("fail-fast: false", plan)
        worker = (WORKFLOWS / "maintenance-task.yml").read_text()
        self.assertNotIn("id-token: write", worker.split("\n  build:")[1].split("\n  recheck:")[0])
        self.assertIn("artifact-ids: ${{ needs.build.outputs.proof }}", worker)
        self.assertEqual((WORKFLOWS / "statement.yml").read_text().count("artifact-ids:"), 2)
