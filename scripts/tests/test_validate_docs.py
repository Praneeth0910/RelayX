from __future__ import annotations

import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.validate_docs import ALL_STATES, ACTIVE_STATES, TERMINAL_STATES, parse_status_list, validate_documents


class TestConversationStatusContract(unittest.TestCase):
    def test_canonical_state_sets_are_complete_and_disjoint(self) -> None:
        self.assertEqual(len(ALL_STATES), 12)
        self.assertEqual(len(set(ACTIVE_STATES)), len(ACTIVE_STATES))
        self.assertEqual(len(set(TERMINAL_STATES)), len(TERMINAL_STATES))
        self.assertTrue(set(ACTIVE_STATES).isdisjoint(TERMINAL_STATES))

    def test_parse_status_list(self) -> None:
        self.assertEqual(parse_status_list("'ACTIVE','HUMAN_QUEUE','RESOLVED'"),
                         ("ACTIVE", "HUMAN_QUEUE", "RESOLVED"))

    def test_current_repository_documents_match_canonical_contract(self) -> None:
        schema = (ROOT / "docs/database-schema.md").read_text(encoding="utf-8")
        workflow = (ROOT / "docs/workflow-state-machine.md").read_text(encoding="utf-8")
        diagrams = (ROOT / "docs/diagrams.md").read_text(encoding="utf-8")
        self.assertEqual(validate_documents(schema, workflow, diagrams), [])

    def test_inconsistent_active_index_is_rejected(self) -> None:
        schema = (ROOT / "docs/database-schema.md").read_text(encoding="utf-8")
        workflow = (ROOT / "docs/workflow-state-machine.md").read_text(encoding="utf-8")
        diagrams = (ROOT / "docs/diagrams.md").read_text(encoding="utf-8")
        bad_schema = schema.replace(
            "'HUMAN_QUEUE','HUMAN_ACTIVE')",
            "'HUMAN_QUEUE','HUMAN_ACTIVE','WAITING_FOR_CUSTOMER')",
            1,
        )
        self.assertTrue(validate_documents(bad_schema, workflow, diagrams))


if __name__ == "__main__":
    unittest.main()
