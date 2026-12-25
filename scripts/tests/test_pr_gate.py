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
