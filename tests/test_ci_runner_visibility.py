"""Unit and Cucumber acceptance tests for visibility-based CI runner selection (PLT-315)."""
from __future__ import annotations

import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.steps import ci_runner_visibility_steps as steps

FEATURE_FILE = ROOT / "tests" / "features" / "ci_runner_by_repository_visibility.feature"


class TestCiRunnerByRepositoryVisibility(unittest.TestCase):
    def test_cucumber_feature_scenarios_execute_and_pass(self) -> None:
        self.assertTrue(FEATURE_FILE.is_file(), f"Missing Gherkin feature: {FEATURE_FILE}")
        text = FEATURE_FILE.read_text(encoding="utf-8")
        for tag in ("@PLT-315", "@UC-PLT-139", "@PLT-FS-90", "@PLT-F189"):
            self.assertIn(tag, text)
        executed = steps.run_feature_file(FEATURE_FILE)
        self.assertEqual(len(executed), 3)

    def test_public_repo_with_ci_runner_var_uses_unwrapped_ubuntu_latest(self) -> None:
        wf_text = steps.CI_WORKFLOW.read_text(encoding="utf-8")
        jobs = steps.extract_job_runs_on(wf_text)
        self.assertEqual(len(jobs), 1)
        job_id, raw_expr = jobs[0]
        resolved = steps.evaluate_runs_on(
            raw_expr, is_private=False, repo_vars={"CI_RUNNER": "fbx-ci"}
        )
        self.assertEqual(resolved, "ubuntu-latest", f"ci.yml:{job_id} resolved to {resolved!r}")
        self.assertIsInstance(resolved, str)

    def test_private_repo_restores_free_self_hosted_labels(self) -> None:
        wf_text = steps.CI_WORKFLOW.read_text(encoding="utf-8")
        jobs = steps.extract_job_runs_on(wf_text)
        self.assertEqual(len(jobs), 1)
        job_id, raw_expr = jobs[0]
        resolved = steps.evaluate_runs_on(
            raw_expr, is_private=True, repo_vars={"CI_RUNNER": "fbx-ci"}
        )
        self.assertEqual(
            resolved,
            ["self-hosted", "linux", "copur-free"],
            f"ci.yml:{job_id} resolved to {resolved!r}",
        )


if __name__ == "__main__":
    unittest.main()
