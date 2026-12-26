from __future__ import annotations

import unittest

from scripts.ci.pr_gate import SUITES, UnknownPathError, classify_paths, evaluate_gate


class TestRequiredPrGatePathMap(unittest.TestCase):
    def test_docs_only_requires_offline_validation(self) -> None:
        self.assertEqual(
            classify_paths(["docs/product-overview.md"]),
            {
                "p0": True,
                "p1": False,
                "p2": False,
                "frontend": False,
                "platform": False,
            },
        )

    def test_execution_docs_require_all_backend_regressions(self) -> None:
        self.assertEqual(
            classify_paths(["docs/execution/current-status.md"]),
            {
                "p0": True,
                "p1": True,
                "p2": True,
                "frontend": False,
                "platform": False,
            },
        )

    def test_database_schema_doc_requires_postgres_suite(self) -> None:
        flags = classify_paths(["docs/database-schema.md"])
        self.assertTrue(flags["p0"])
        self.assertTrue(flags["p1"])
        self.assertFalse(flags["p2"])

    def test_tms_contract_doc_requires_tms_suite(self) -> None:
        flags = classify_paths(["docs/tms-integration-spec.md"])
        self.assertTrue(flags["p0"])
        self.assertTrue(flags["p2"])
        self.assertFalse(flags["p1"])

    def test_backend_changes_require_both_backend_suites(self) -> None:
        self.assertEqual(
            classify_paths(["backend/app/services/actions/dispatcher.py"]),
            {
                "p0": False,
                "p1": True,
                "p2": True,
                "frontend": False,
                "platform": False,
            },
        )

    def test_frontend_changes_require_frontend_suite_only(self) -> None:
        self.assertEqual(
            classify_paths(["frontend/src/app/page.tsx"]),
            {
                "p0": False,
                "p1": False,
                "p2": False,
                "frontend": True,
                "platform": False,
            },
        )

    def test_workflow_changes_force_complete_matrix(self) -> None:
        self.assertTrue(
            all(classify_paths([".github/workflows/phase1-backend.yml"]).values())
        )

    def test_gate_implementation_changes_force_complete_matrix(self) -> None:
        self.assertTrue(all(classify_paths(["scripts/ci/pr_gate.py"]).values()))
        self.assertTrue(all(classify_paths(["scripts/tests/test_pr_gate.py"]).values()))

    def test_compose_changes_require_postgres_and_platform_validation(self) -> None:
        flags = classify_paths(["docker-compose.yml"])
        self.assertTrue(flags["p1"])
        self.assertTrue(flags["platform"])
        self.assertFalse(flags["frontend"])

    def test_multiple_path_categories_are_combined(self) -> None:
        flags = classify_paths(
            ["docs/adr.md", "backend/app/main.py", "frontend/src/app/page.tsx"]
        )
        self.assertEqual(
            flags,
            {
                "p0": True,
                "p1": True,
                "p2": True,
                "frontend": True,
                "platform": False,
            },
        )


    def test_all_ci_mapping_and_platform_paths(self) -> None:
        self.assertTrue(all(classify_paths(["scripts/ci/new_gate.py"]).values()))
        self.assertTrue(all(classify_paths(["scripts/tests/test_new_gate.py"]).values()))

        env_flags = classify_paths([".env.example"])
        self.assertTrue(env_flags["p1"])
        self.assertTrue(env_flags["platform"])
        self.assertFalse(env_flags["frontend"])

        docker_flags = classify_paths(["backend/Dockerfile"])
        self.assertTrue(docker_flags["p1"])
        self.assertTrue(docker_flags["p2"])
        self.assertTrue(docker_flags["platform"])

        infra_flags = classify_paths(["infra/worker/runtime.yml"])
        self.assertTrue(infra_flags["platform"])
        self.assertTrue(infra_flags["p1"])

    def test_known_root_and_agent_paths_are_classified(self) -> None:
        self.assertTrue(classify_paths(["README.md"])["p0"])
        self.assertTrue(classify_paths([".agents/skills/tool/SKILL.md"])["platform"])
        self.assertTrue(classify_paths([".dockerignore"])["platform"])
        eval_flags = classify_paths(["eval/metrics.py", "eval/run_eval.py"])
        self.assertTrue(eval_flags["p0"])
        self.assertTrue(eval_flags["p1"])

    def test_absolute_and_windows_paths_fail_closed(self) -> None:
        for path in ("/tmp/unmapped.txt", r"backend\\app\\main.py"):
            with self.subTest(path=path), self.assertRaises(UnknownPathError):
                classify_paths([path])

    def test_full_matrix_is_sticky_across_mixed_paths(self) -> None:
        flags = classify_paths(["frontend/src/page.tsx", ".github/dependabot.yml"])
        self.assertTrue(all(flags.values()))

    def test_platform_and_runtime_paths_select_all_relevant_suites(self) -> None:
        for path in (".dockerignore", ".env.example", "Makefile"):
            with self.subTest(path=path):
                flags = classify_paths([path])
                self.assertTrue(flags["p1"])
                self.assertTrue(flags["platform"])

        infra_flags = classify_paths(["infra/postgres/01-create-app-role.sql"])
        self.assertTrue(infra_flags["p1"])
        self.assertTrue(infra_flags["platform"])

        dockerfile_flags = classify_paths(["backend/Dockerfile"])
        self.assertTrue(dockerfile_flags["p1"])
        self.assertTrue(dockerfile_flags["p2"])
        self.assertTrue(dockerfile_flags["platform"])

    def test_known_root_docs_and_agents_paths(self) -> None:
        self.assertTrue(classify_paths(["README.md"])["p0"])
        self.assertTrue(classify_paths([".agents/skills/tool/SKILL.md"])["platform"])

    def test_malformed_paths_fail_closed(self) -> None:
        for path in (
            "/tmp/unmapped.txt",
            r"backend\\app\\main.py",
            "./README.md",
            "backend//app/main.py",
        ):
            with self.subTest(path=path), self.assertRaises(UnknownPathError):
                classify_paths([path])

    def test_unknown_paths_fail_closed(self) -> None:
        with self.assertRaises(UnknownPathError):
            classify_paths(["new-top-level-runtime/module.py"])

    def test_empty_diff_fails_closed(self) -> None:
        with self.assertRaises(UnknownPathError):
            classify_paths([])

    def test_path_traversal_fails_closed(self) -> None:
        with self.assertRaises(UnknownPathError):
            classify_paths(["../unmapped.txt"])


    def test_benchmark_paths_require_p0(self) -> None:
        for path in (
            "experiments/provider_benchmark/benchmark_groq_30.py",
            "experiments/provider-benchmark/benchmark_groq_30.py",
            "relayx_groq_30case_benchmark_rate_limited.py",
            "tests/test_benchmark_validation.py",
        ):
            with self.subTest(path=path):
                flags = classify_paths([path])
                self.assertTrue(flags["p0"])
                self.assertFalse(flags["p1"])
                self.assertFalse(flags["p2"])
                self.assertFalse(flags["frontend"])
                self.assertFalse(flags["platform"])

    def test_neon_compose_requires_postgres_and_platform(self) -> None:
        flags = classify_paths(["docker-compose.neon.yml"])
        self.assertTrue(flags["p1"])
        self.assertTrue(flags["platform"])
        self.assertFalse(flags["frontend"])


class TestRequiredPrGateAggregation(unittest.TestCase):
    @staticmethod
    def _required(**overrides: bool) -> dict[str, bool]:
        return {suite: overrides.get(suite, False) for suite in SUITES}

    @staticmethod
    def _results(**overrides: str | None) -> dict[str, str | None]:
        return {suite: overrides.get(suite, "skipped") for suite in SUITES}

    def test_selected_suites_success_and_unselected_suites_skipped(self) -> None:
        errors = evaluate_gate(
            "success",
            self._required(p0=True, p1=True, frontend=True),
            self._results(p0="success", p1="success", frontend="success"),
        )
        self.assertEqual(errors, [])

    def test_selected_suite_failure_cancellation_missing_or_skipped_blocks(self) -> None:
        for result in ("failure", "cancelled", None, "skipped", "in_progress"):
            with self.subTest(result=result):
                errors = evaluate_gate(
                    "success",
                    self._required(p1=True),
                    self._results(p1=result),
                )
                self.assertTrue(any("p1" in error for error in errors))

    def test_unselected_suite_must_be_skipped_or_successful(self) -> None:
        for result in ("failure", "cancelled", None, "in_progress", "timed_out"):
            with self.subTest(result=result):
                errors = evaluate_gate(
                    "success",
                    self._required(p0=True),
                    self._results(p0="success", p2=result),
                )
                self.assertTrue(any("p2" in error for error in errors))

        self.assertEqual(
            evaluate_gate(
                "success",
                self._required(p0=True),
                self._results(p0="success", p2="success"),
            ),
            [],
        )

    def test_path_detection_failure_blocks_every_suite(self) -> None:
        errors = evaluate_gate(
            "failure",
            self._required(),
            self._results(),
        )
        self.assertTrue(any("path detection" in error for error in errors))

    def test_missing_or_invalid_suite_decision_fails_closed(self) -> None:
        required = self._required(p0=True)
        del required["p2"]
        errors = evaluate_gate("success", required, self._results(p0="success"))
        self.assertTrue(any("p2" in error for error in errors))

        required = self._required(p0=True)
        required["p2"] = None
        errors = evaluate_gate("success", required, self._results(p0="success"))
        self.assertTrue(any("p2" in error for error in errors))


if __name__ == "__main__":
    unittest.main()
