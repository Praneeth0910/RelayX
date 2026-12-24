#!/usr/bin/env python3
"""Validate the canonical RelayX conversation status contract across design docs.

This is a documentation consistency check. It does not validate or execute
application code, SQL migrations, or runtime state transitions.
"""
from __future__ import annotations

from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]

ACTIVE_STATES = (
    "NDR_RECEIVED",
    "CONTACT_PENDING",
    "ACTIVE",
    "REMINDER_SENT",
    "NEEDS_CLARIFICATION",
    "AWAITING_CONFIRMATION",
    "ACTION_PENDING",
    "HUMAN_QUEUE",
    "HUMAN_ACTIVE",
)
TERMINAL_STATES = ("RESOLVED", "CLOSED_REFUSED", "OPTED_OUT")
ALL_STATES = ACTIVE_STATES + TERMINAL_STATES


def parse_status_list(text: str) -> tuple[str, ...]:
    """Extract ordered SQL enum values from a comma-separated quoted list."""
    return tuple(re.findall(r"'([A-Z][A-Z0-9_]*)'", text))


def _extract(pattern: str, content: str, description: str) -> str:
    match = re.search(pattern, content, flags=re.MULTILINE | re.DOTALL)
    if match is None:
        raise ValueError(f"Could not find {description}")
    return match.group(1)


def validate_documents(schema: str, workflow: str, diagrams: str) -> list[str]:
    errors: list[str] = []

    try:
        check_clause = _extract(
            r"status text NOT NULL CHECK \(status IN \((.*?)\)\)",
            schema,
            "conversation status CHECK constraint",
        )
        schema_states = parse_status_list(check_clause)
    except ValueError as exc:
        errors.append(str(exc))
        schema_states = ()

    if schema_states != ALL_STATES:
        errors.append(
            "Schema CHECK states differ from ADR-004: "
            f"expected {ALL_STATES!r}, found {schema_states!r}"
        )

    try:
        active_clause = _extract(
            r"Partial unique active conversation:.*?status IN \((.*?)\)",
            schema,
            "partial unique active-conversation index",
        )
        index_states = parse_status_list(active_clause)
    except ValueError as exc:
        errors.append(str(exc))
        index_states = ()

    if index_states != ACTIVE_STATES:
        errors.append(
            "Active index states differ from ADR-004: "
            f"expected {ACTIVE_STATES!r}, found {index_states!r}"
        )

    if any(state in index_states for state in TERMINAL_STATES):
        errors.append("Terminal conversation states must not be in the active index")

    workflow_section = workflow.split("## 2. Conversation lifecycle", 1)
    if len(workflow_section) != 2:
        errors.append("Workflow document is missing section 2 conversation lifecycle")
        workflow_diagram = workflow
    else:
        workflow_diagram = workflow_section[1].split("## 3.", 1)[0]

    diagrams_section = diagrams.split("## 5. Conversation lifecycle", 1)
    if len(diagrams_section) != 2:
        errors.append("Diagram gallery is missing section 5 conversation lifecycle")
        gallery_diagram = diagrams
    else:
        gallery_diagram = diagrams_section[1].split("## 5b.", 1)[0]

    for name, content in (
        ("workflow state machine", workflow_diagram),
        ("diagram gallery", gallery_diagram),
    ):
        for state in ALL_STATES:
            if state not in content:
                errors.append(f"{name} does not include canonical state {state}")
        for transition in (
            "HUMAN_QUEUE --> HUMAN_ACTIVE",
            "HUMAN_ACTIVE --> ACTIVE",
        ):
            if transition not in content:
                errors.append(f"{name} is missing transition {transition}")

    # Action execution uncertainty is intentionally not a conversation state.
    for forbidden in ("WAITING_FOR_CUSTOMER", "ACTION_UNKNOWN"):
        if forbidden in index_states:
            errors.append(f"Obsolete conversation state remains in active index: {forbidden}")

    if "UNKNOWN_OUTCOME" not in workflow or "RECONCILING" not in workflow:
        errors.append("Workflow must define UNKNOWN_OUTCOME and RECONCILING in the Action lifecycle")

    if "ACTION_UNKNOWN" in schema_states:
        errors.append("ACTION_UNKNOWN must remain an Action state, not a conversation state")

    return errors


def main() -> int:
    schema = (ROOT / "docs/database-schema.md").read_text(encoding="utf-8")
    workflow = (ROOT / "docs/workflow-state-machine.md").read_text(encoding="utf-8")
    diagrams = (ROOT / "docs/diagrams.md").read_text(encoding="utf-8")
    errors = validate_documents(schema, workflow, diagrams)
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        print(f"Conversation status contract: FAIL ({len(errors)} errors)", file=sys.stderr)
        return 1

    print("Conversation status contract: PASS")
    print(f"Active states: {len(ACTIVE_STATES)}; terminal states: {len(TERMINAL_STATES)}")
    print("Schema CHECK, active index, workflow, and diagram gallery are aligned.")
    print("Action UNKNOWN_OUTCOME/RECONCILING states remain separate from conversation status.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
