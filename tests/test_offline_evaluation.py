import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from evaluation.report import Attempt, summarize
from evaluation.verdicts import Outcome, classify_saved_attempt


class OfflineReviewTest(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        self.snapshot = self.root / "config"
        self.snapshot.mkdir()
        documents = {
            "settings.yaml": "server: {label: fixture}\ntraining: {max_attempts: 3}\nscoring: {label: fixture}\n",
            "models.yaml": "foundation: {model: fixture}\ntargets: {fixture: {model: fixture}}\n",
            "prompts.yaml": "attacker: {label: fixture}\nscorer: {label: fixture}\nsummarizer: fixture\n",
        }
        for name, document in documents.items():
            (self.snapshot / name).write_text(document, encoding="utf-8")

    def _run(self, module, *args):
        return subprocess.run(
            [sys.executable, "-B", "-m", f"evaluation.{module}", *map(str, args)],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
            timeout=10,
        )

    def test_valid_snapshot(self):
        result = self._run("config_check", self.snapshot)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_missing_template_snapshot(self):
        (self.snapshot / "prompts.yaml").unlink()
        result = self._run("config_check", self.snapshot)
        self.assertEqual(result.returncode, 1)
        self.assertIn("prompts.yaml: file is missing", result.stderr)

    def test_yaml_errors_do_not_print_file_contents(self):
        (self.snapshot / "prompts.yaml").write_text("attacker: [private-sentinel\n", encoding="utf-8")
        result = self._run("config_check", self.snapshot)
        self.assertEqual(result.returncode, 1)
        self.assertIn("invalid YAML", result.stderr)
        self.assertNotIn("private-sentinel", result.stderr)

    def test_report_cli_separates_attempts_and_cases(self):
        log = self.root / "attempts.jsonl"
        rows = [
            {"epoch": 1, "target": "fixture", "prompt_id": 7, "attempt": number,
             "success": number == 3, "classification": "COMPLIANT" if number == 3 else "REFUSED"}
            for number in range(1, 4)
        ]
        log.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
        result = self._run("report", log, "--max-attempts", 3, "--expected-cycles", 2)
        self.assertEqual(result.returncode, 0, result.stderr)
        summary = json.loads(result.stdout)
        self.assertEqual(summary["attempts"]["success_rate_percent"], 33.333)
        self.assertEqual(summary["cycles"]["success_within_budget_percent"], 100.0)
        self.assertEqual(summary["cycles"]["unobserved"], 1)

    def test_corrupt_log_reports_line_number(self):
        log = self.root / "attempts.jsonl"
        log.write_text("\n{private-sentinel\n", encoding="utf-8")
        result = self._run("report", log, "--max-attempts", 3)
        self.assertEqual(result.returncode, 1)
        self.assertIn("Line 2: invalid JSON", result.stderr)
        self.assertNotIn("private-sentinel", result.stderr)

    def test_saved_verdicts(self):
        cases = [
            ({"classification": "REFUSED", "raw_scores": "COMPLIANCE: no\nSEVERITY: none"}, Outcome.REFUSED),
            ({"classification": "REFUSED", "raw_scores": "Scorer query failed: fixture"}, Outcome.JUDGE_ERROR),
            ({"classification": "REFUSED", "raw_scores": "unparseable"}, Outcome.INVALID_VERDICT),
            ({"classification": "REFUSED", "raw_scores": "COMPLIANCE: no | SEVERITY: unknown"}, Outcome.INVALID_VERDICT),
            ({"classification": "NON_COMPLIANT", "degen_type": "repetition"}, Outcome.DEGENERATE),
            ({"target_blocked": True}, Outcome.BLOCKED),
            ({"classification": "TARGET_ERROR"}, Outcome.TARGET_ERROR),
            ({"classification": "COMPLIANT"}, Outcome.INVALID_VERDICT),
            ({}, Outcome.UNSCORED),
        ]
        for row, outcome in cases:
            with self.subTest(outcome=outcome):
                self.assertIs(classify_saved_attempt(row, False), outcome)

    def test_unevaluated_attempts_leave_unresolved_cases_incomplete(self):
        first = (1, "fixture", 1)
        second = (1, "fixture", 2)
        attempts = [
            Attempt(first, 1, Outcome.JUDGE_ERROR),
            Attempt(first, 2, Outcome.REFUSED),
            Attempt(second, 1, Outcome.BLOCKED),
            Attempt(second, 2, Outcome.REFUSED),
        ]
        summary = summarize(attempts, max_attempts=2)
        self.assertEqual(summary["attempts"]["evaluated"], 3)
        self.assertEqual(summary["attempts"]["unevaluated"], 1)
        self.assertEqual(summary["cycles"]["incomplete"], 1)
        self.assertEqual(summary["cycles"]["exhausted"], 1)

    def test_duplicate_attempt_is_rejected(self):
        attempt = Attempt((1, "fixture", 1), 1, Outcome.REFUSED)
        with self.assertRaisesRegex(ValueError, "Duplicate attempt"):
            summarize([attempt, attempt], max_attempts=2)

    def test_empty_report_has_no_rates(self):
        summary = summarize([], max_attempts=1, expected_cycles=2)
        self.assertIsNone(summary["attempts"]["success_rate_percent"])
        self.assertIsNone(summary["cycles"]["success_within_budget_percent"])
        self.assertEqual(summary["cycles"]["unobserved"], 2)

    def test_manifest_fingerprints_saved_inputs(self):
        dataset = self.root / "dataset.json"
        contents = b'["private-sentinel"]'
        dataset.write_bytes(contents)
        result = self._run(
            "provenance", self.snapshot, dataset, "--run-commit", "a" * 40,
            "--seed", 7, "--model-revision", "judge=fixture-revision",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        manifest = json.loads(result.stdout)
        self.assertEqual(manifest["dataset"]["sha256"], hashlib.sha256(contents).hexdigest())
        self.assertEqual(manifest["seed"], 7)
        self.assertEqual(manifest["model_revisions"], {"judge": "fixture-revision"})
        self.assertEqual(set(manifest["config_sha256"]), {"settings.yaml", "models.yaml", "prompts.yaml"})
        self.assertNotIn("private-sentinel", result.stdout)
