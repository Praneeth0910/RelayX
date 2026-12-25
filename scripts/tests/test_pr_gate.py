from __future__ import annotations

import unittest

from scripts.ci.pr_gate import UnknownPathError, classify_paths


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
        self.assertFalse(infra_flags["p1"])

    def test_known_root_and_agent_paths_are_classified(self) -> None:
        self.assertTrue(classify_paths(["README.md"])["p0"])
        self.assertTrue(classify_paths([".agents/skills/tool/SKILL.md"])["platform"])
        self.assertTrue(classify_paths([".dockerignore"])["platform"])

    def test_absolute_and_windows_paths_fail_closed(self) -> None:
        for path in ("/tmp/unmapped.txt", r"backend\\app\\main.py"):
            with self.subTest(path=path), self.assertRaises(UnknownPathError):
                classify_paths([path])

    def test_full_matrix_is_sticky_across_mixed_paths(self) -> None:
        flags = classify_paths(["frontend/src/page.tsx", ".github/dependabot.yml"])
        self.assertTrue(all(flags.values()))

    def test_unknown_paths_fail_closed(self) -> None:
        with self.assertRaises(UnknownPathError):
            classify_paths(["new-top-level-runtime/module.py"])

    def test_empty_diff_fails_closed(self) -> None:
        with self.assertRaises(UnknownPathError):
            classify_paths([])

    def test_path_traversal_fails_closed(self) -> None:
        with self.assertRaises(UnknownPathError):
            classify_paths(["../unmapped.txt"])


if __name__ == "__main__":
    unittest.main()
